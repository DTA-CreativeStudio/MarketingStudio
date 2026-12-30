"""Local signed campaign interchange. Never extract archive paths to disk."""

import base64
import io
import json
import re
import zipfile
from urllib.parse import unquote
from django.core import signing
from .core import check, require, sha, pack, original, uid
from .formats import archive, rgb_source, png
from .assets import start, upload


# Only public editing fields belong to an archive. Omit extension metadata,
# private context, provider settings and consent decisions.
PUBLIC = set(
    """kind title width height share quality compression alpha page acceptLowDetail tier tiles keyframes at scale start end subtitles tracks muted trimEnd
subject style composition lighting space exclusions reference permission crop mask protect
scene schemaVersion image logo background text footer pages layers id type role box locked group
rotation clip constraints horizontal vertical asset hash size color font runs points override
slides hint theme seams template nodes edges legend units axis illustrative value label x y from
to in out version presenter name appearance voice language disclose flagship reveal outro
gain duck shots script caption seconds trim transition ease zoom diagram fps mp4 webm narration bed overlays broll captions
heading items table notes citation header blocks tracking unsubscribe sizes body url alt cta""".split()
)


def portable(value):
    if isinstance(value, list):
        return [portable(v) for v in value]
    if isinstance(value, dict):
        return {k: portable(v) for k, v in value.items() if k in PUBLIC}
    if isinstance(value, str):
        require(
            not re.search(
                r"(?i)(bearer\s|(?:password|secret|api[_-]?key|token|signature|credential)\s*[=:]|sk-[\w-]{16}|-----BEGIN|https?://[^/\s]+@)",
                unquote(unquote(value)),
            ),
            "Remove credentials from public fields",
        )
    return value


def transferable(rights):
    return (
        not rights.get("restricted")
        and rights.get("portable", rights["license"] == "Synthetic") is True
    )


def check_transfer(s, raw):
    # Recheck every included licence at the point of download.
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        manifest = json.loads(z.read("manifest.json"))
    for key, record in manifest["rights"].items():
        current = original(s.t, s.b, key)["rights"]
        check(
            transferable(current)
            and all(current.get(k) == v for k, v in record.items())
        )


def bundle(s, rows, render):
    s.allow("policy")
    check(not s.private)
    files = {}
    rights = {}
    missing = []
    for i, (draft, assets, history) in enumerate(rows):
        d = draft["source"]
        require(
            all(
                item.get("share") is True and item.get("provider") != "local"
                for item in history
            ),
            "Clear each masked ancestor. Model originals require separate licensing.",
        )
        require(
            d.get("share") is True, "Confirm public content and transfer permission"
        )
        require(
            d["kind"] != "video" or d["presenter"]["kind"] == "fictional",
            "Presenter must be relicensed",
        )
        blocked = False
        for key in assets:
            a = original(s.t, s.b, key)
            r = a["rights"]
            if not transferable(r):
                missing.append(key)
                blocked = True
                continue
            # Strip EXIF, comments and location data, retaining rendered pixels.
            files["assets/" + key] = png(rgb_source(a["bytes"]))
            require(
                sum(map(len, files.values())) < 5800000,
                "Split campaign to fit import limit",
            )
            rights[key] = {
                k: r[k] for k in ("owner", "license", "territory", "expiry", "consent")
            }
            for v in rights[key].values():
                require(isinstance(v, (str, bool)))
                portable(v)
        path = f"{i:03}"
        clean = portable(d)
        if d["kind"] == "art" and len(history) > 1:
            clean["history"] = [portable(v) for v in reversed(history[1:])]
        files["source/" + path + ".json"] = pack(clean).encode()
        files["layout/" + path + ".json"] = pack(
            dict(
                layers=[
                    [(a["id"], a["box"]) for a in page["layers"]]
                    for page in clean.get("scene", {}).get("pages", [])
                ],
                origin=draft["digest"],
                provider=draft["lineage"]["provider"],
                promptVersion=draft["lineage"]["promptVersion"],
            )
        ).encode()
        if d.get("audio"):
            missing.append(path + " audio")
        if not blocked and d["kind"] in ("scene", "diagram") and not d.get("claim"):
            files["figma/" + path + ".svg"] = render(d, "svg")
            files["preview/" + path + ".png"] = render(d, "png")
    files["tokens.json"] = pack(
        [
            dict(
                theme=x["source"].get("theme"),
                font="Studio",
                width=x["source"].get("width"),
                height=x["source"].get("height"),
            )
            for x, _, _ in rows
        ]
    ).encode()
    manifest = dict(
        schema="1.2",
        rights=rights,
        missing=missing,
        origins=[x["digest"] for x, _, _ in rows],
        hashes={k: sha(v) for k, v in files.items()},
    )
    files["manifest.json"] = pack(manifest).encode()
    files["signature"] = signing.Signer(salt="formats-v1").signature(pack(manifest))
    data = archive(files)
    require(len(data) < 5_800_000, "Split campaign to fit import limit")
    return data


def restore(s, encoded, save):
    s.allow("policy")
    check(not s.private)
    try:
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(encoded, validate=True))) as z:
            names = z.namelist()
            require(
                len(names) == len(set(names)) <= 128
                and sum(r.file_size for r in z.infolist()) <= 5800000
                and all(
                    r.compress_type == 0 and r.file_size == r.compress_size
                    for r in z.infolist()
                )
            )
            files = {name: z.read(name) for name in names}
        signature = files.pop("signature").decode()
        manifest = json.loads(files.pop("manifest.json"))
        signing.Signer(salt="formats-v1").unsign(pack(manifest) + ":" + signature)
        require(
            manifest["schema"] in ("1.0", "1.1", "1.2")
            and manifest["hashes"] == {k: sha(v) for k, v in files.items()},
            "Checksum mismatch",
        )
    except (zipfile.BadZipFile, signing.BadSignature, RuntimeError, EOFError, KeyError):
        raise ValueError("Invalid project archive")
    remap = {}
    hashes = {}
    for key, r in manifest["rights"].items():
        a = start(s.t, s.b, dict(name="Imported " + key, rights=r), s.user)
        asset = upload(s.t, s.b, a["id"], files["assets/" + key], s.user)
        remap[key] = asset["id"]
        hashes[asset["id"]] = asset["hash"]

    def update(v):
        if isinstance(v, list):
            return [update(x) for x in v]
        if isinstance(v, dict):
            return {k: update(x) for k, x in v.items()}
        return remap.get(v, v) if isinstance(v, str) else v

    result = []
    for name in sorted(files):
        if name.startswith("source/"):
            d = json.loads(files[name])
            if manifest["schema"] == "1.0":
                d["kind"] = d.pop("family")
            if any(
                k in pack(d) for k in manifest["missing"] if not k.endswith(" audio")
            ):
                continue
            d = update(d)
            d.pop("include", None)
            d["share"] = False
            if d["kind"] == "scene":
                d["scene"]["provenance"] = {"origin": "archive", "import": uid()}
                for page in d["scene"]["pages"]:
                    for layer in page["layers"]:
                        if layer["type"] == "asset":
                            layer["hash"] = hashes[layer["asset"]]
            if d["kind"] == "email":
                d["consent"] = False
            for child in [d, *d.get("pages", []), *d.get("shots", [])]:
                g = child.get("diagram", child)
                if g.get("template") == "chart" and not g.get("illustrative"):
                    g.update(illustrative=True, needsEvidence=True)
                    manifest["missing"].append(name + " claim")
            history = d.pop("history", [])
            saved = None
            for src in [*history, d]:
                src["share"] = False
                saved = save(src, saved)
            result.append(saved)
    return dict(imported=result, missing=manifest["missing"], review="required")
