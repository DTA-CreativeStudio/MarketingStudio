"""Uncompressed, signed local transfers. Paths are identifiers, never filesystem input."""

import base64
import io
from PIL import Image
import re
from datetime import date
from urllib.parse import urlsplit
from django.core import signing
from django.db import transaction
from .core import original, require, check, pack, digest, version, Conflict, db
from .assets import start, upload
from .records import today


def visible(s, data, active=True):
    return (
        not data.get("deleted")
        and (data["visibility"] != "restricted" or "policy" in s.actions)
        and (not active or data["from"] <= today() <= data["until"])
    )


def source(d):
    fields = (
        "title",
        "text",
        "visibility",
        "publisher",
        "url",
        "date",
        "from",
        "until",
        "metadata",
        "quoteLimit",
        "snapshot",
    )
    x = {k: d[k] for k in fields if k in d}
    require(x["visibility"] in ("team", "restricted", "portable"))
    require(all(isinstance(x[k], str) and x[k].strip() for k in ("title", "text")))
    for k, default in (("from", today()), ("until", "9999-12-31"), ("date", today())):
        x[k] = date.fromisoformat(x.get(k, default)).isoformat()
    require(x["from"] <= x["until"] and x["date"] <= today())
    require(
        isinstance(x.get("metadata", {}), dict)
        and type(x.get("quoteLimit", 0)) is int
        and 0 <= x.get("quoteLimit", 0) <= 2000
    )
    require(type(x.get("snapshot", False)) is bool)
    concepts = x.get("metadata", {}).get("concepts", [])
    require(
        isinstance(concepts, list)
        and len(concepts) <= 100
        and all(isinstance(c, str) and 0 < len(c.strip()) <= 100 for c in concepts)
    )
    if concepts:
        x["metadata"]["concepts"] = sorted({c.strip().casefold() for c in concepts})
    if x.get("url"):
        u = urlsplit(x["url"])
        require(
            u.scheme == "https"
            and u.hostname
            and u.username is None
            and not u.query
            and not u.fragment,
            "Use a public HTTPS citation",
        )
    return x


def export(s, d):
    check(d.get("permission") is True and not s.private)
    files = []

    def add(kind, id, data):
        # Inspect structured fields, not random base64 bytes.
        manifest = {k: v for k, v in data.items() if k != "content"}
        require(len(files) < 100, "Archive limit exceeded")
        require(
            not re.search(
                r"password|secret|credential|api[_ -]?key|bearer |private key|access.token|auth.token|refresh.token|authorization|gh[pousr]_[a-zA-Z0-9]{22,}|AKIA[A-Z0-9]{16}|sk-[\w-]{15,}",
                pack(manifest),
                re.I,
            ),
            "Remove sensitive fields",
        )
        files.append(dict(path=kind + "/" + id, hash=digest(data), data=data))
        require(len(pack(files)) < 6000000, "Archive limit exceeded")

    ids = set(d.get("assets", []))
    for kind in ("source", "prompt"):
        for r in s.items(kind):
            x = r["data"]
            if x.get("visibility") == "portable" and (
                kind != "source" or visible(s, x)
            ):
                add(
                    kind,
                    r["id"],
                    source(x)
                    if kind == "source"
                    else {k: v for k, v in x.items() if k in PROMPT_FIELDS},
                )
    for id in d.get("policies", []):
        p = s.policy(id)
        require(set(p["logos"].values()) <= ids, "Include all logo assets")
        add("policy", id, dict(streams=p["streams"], logos=p["logos"]))
    for id in sorted(ids):
        a = original(s.t, s.b, id)
        check(
            not a["rights"].get("restricted")
            and a["rights"].get("portable", True) is True
        )
        require(len(a["bytes"]) <= 4500000, "Archive limit exceeded")
        rights = {
            k: a["rights"][k]
            for k in ("owner", "license", "territory", "expiry", "consent")
        }
        add(
            "asset",
            id,
            dict(
                name=a["name"],
                rights=rights,
                content=base64.b64encode(a["bytes"]).decode(),
            ),
        )
    bundle = dict(schemaVersion="1.0", files=files)
    require(len(files) <= 100 and len(pack(bundle)) < 6000000, "Archive limit exceeded")
    return bundle | dict(signature=bundle_signer().signature(digest(bundle)))


PROMPT_FIELDS = "title fragment variables channels constraints schema negative examples visibility task requires".split()


def bundle_signer():
    import os

    key = os.getenv("STUDIO_TRANSFER_SECRET")
    if key:
        require(len(key) >= 32)
        return signing.Signer(key=key, salt="studio.portable.v1", fallback_keys=[])
    return signing.Signer(salt="bundle")


def transfer(s, d):
    check(not s.private)
    bundle = d["bundle"]
    h = digest(dict(schemaVersion=bundle["schemaVersion"], files=bundle["files"]))
    require(
        bundle["schemaVersion"] == "1.0"
        and len(bundle["files"]) <= 100
        and len(pack(bundle)) < 6000000
    )
    try:
        bundle_signer().unsign(h + ":" + bundle["signature"])
    except signing.BadSignature:
        raise ValueError("Invalid archive signature")
    confirm = d.get("confirm")
    # A content hash alone cannot prove that this actor previewed the import.
    preview = signing.Signer(salt="studio.import.preview").signature(
        pack([s.t, s.b, s.user, h])
    )
    require(
        not confirm or confirm == preview,
        "Preview the archive in the destination workspace",
    )
    pixels = 0
    # Exercise the actual upload decoder and constraints even on preview.
    with transaction.atomic():
        db("SELECT pg_advisory_xact_lock(hashtext(%s))", s.b)
        mapping = {}
        conflicts = []
        for item in sorted(bundle["files"], key=lambda x: x["path"]):
            path, x = item["path"], item["data"]
            require(
                re.fullmatch(r"(asset|policy|source|prompt)/[a-f0-9-]{36}", path)
                and digest(x) == item["hash"]
            )
            kind, id = path.split("/")
            require(id not in mapping)
            if kind == "asset":
                if db("SELECT id FROM asset WHERE b=%s AND name=%s", s.b, x["name"]):
                    conflicts.append(path)
                raw = base64.b64decode(x["content"], validate=True)
                with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG"]) as im:
                    pixels += im.width * im.height
                    require(pixels <= 48000000, "Expanded archive exceeds pixel budget")
                new = upload(
                    s.t,
                    s.b,
                    start(s.t, s.b, x, s.user)["id"],
                    raw,
                    s.user,
                )
            elif kind == "policy":
                new = version(
                    s.t,
                    s.b,
                    dict(
                        streams=x["streams"],
                        logos={k: mapping[v] for k, v in x["logos"].items()},
                        provisional=True,
                        importId=h,
                    ),
                )
                if new["state"] != "draft":
                    raise Conflict()
            else:
                if any(r["data"]["title"] == x["title"] for r in s.items(kind)):
                    conflicts.append(path)
                new = s.save(
                    kind, source(x) if kind == "source" else x | dict(state="draft")
                )
            mapping[id] = new["id"]
        if not confirm:
            transaction.set_rollback(True)
        elif conflicts and d.get("conflict") != "copy":
            raise Conflict()
    return dict(
        digest=preview,
        archiveHash=h,
        conflicts=conflicts,
        mapping=mapping if confirm else {},
        count=len(mapping),
    )
