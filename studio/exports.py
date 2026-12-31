"""Brand-scoped draft revisions, bounded retries and short-lived proofs."""

import io
import logging
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
from django.db import transaction, connections
from django.core import signing
from django.http import HttpResponse
from .core import (
    access,
    scope,
    identify,
    db,
    one,
    check,
    require,
    digest,
    sha,
    audit,
    uid,
    Conflict,
)
from .records import Records
from .entitlements import reserve, authorize, settle
from django.core.exceptions import PermissionDenied
from django.http import Http404
from .rendering import inspect, render, FORMATS
from .preflight import report, diff
from .interchange import bundle, restore, check_transfer
from .fidelity import verify
from .model_bridge import enabled, critique
from .motion import provenance
import os


def save(s, d, id=None, base=None, target=None):
    s.allow("edit")
    assets = inspect(s, d)
    config = s.policy(s.active).get("config", {})
    qa = report(d, config)
    qa["rights"] = "checked at save"
    qa["fidelity"] = dict(
        color="sRGB",
        font="Studio (Pillow)",
        assets=len(assets),
        warnings=[
            "PDF pages are rasterized",
            "SVG text may substitute fonts. Rotated bitmaps remain raster",
            "Office themes and pagination need visual review",
        ],
    )
    changes = []
    attempts = 0
    if id:
        old = s.get("draft", id)
        if old["version"] != base:
            raise Conflict()
        prior = old["data"]
        require(prior["source"]["kind"] == d["kind"])
        changes = list(diff(prior["source"], d))
        attempts = prior["attempts"]
        if target is not None:
            require(
                attempts < 3
                and changes
                and all(x["path"][: len(target)] == target for x in changes)
                and target,
                "Retry exhausted or outside selected field",
            )
            attempts += 1
        if d["kind"] == "scene":
            layers = {
                a["id"]: (p["id"], index, a)
                for p in d["scene"]["pages"]
                for index, a in enumerate(p["layers"])
            }
            for p in prior["source"]["scene"]["pages"]:
                for index, a in enumerate(p["layers"]):
                    if a["locked"]:
                        require(
                            layers.get(a["id"]) == (p["id"], index, a), "Locked layer"
                        )
        if d["kind"] == "art" and prior["source"].get("protect"):
            require(
                d.get("protect") == prior["source"]["protect"] and base < 12,
                "Protected region or lineage limit",
            )
    elif d["kind"] == "art":
        require(not d.get("mask"), "Save a base before masking")
    lineage = dict(
        provider=d.get("provider", "fixture") if d["kind"] == "art" else "local",
        promptVersion=1,
        usage=0,
        parent=base,
        policy=s.active,
        hashes={k: sha(v) for k, v in assets.items()},
    )
    if d["kind"] == "art":
        if d.get("provider") == "local":
            lineage["model"] = os.environ["STUDIO_IMAGE_MODEL"]
        if s.private:
            require(
                d.get("style", "").casefold() in ("photography", "documentary"),
                "Select documentary or photographic direction",
            )
        lineage["direction"] = digest(
            [
                v
                for v in config.get("decisions", [])
                if v.get("topic", "").casefold() in ("photography", "aesthetic")
            ]
        )
        require((base or 0) < 12, "Start another art series")
    if d["kind"] == "video":
        lineage["storyboard"] = provenance(d)
        for task, choice in (
            ("speech", d.get("voice")),
            ("presenter", d["presenter"].get("adapter")),
        ):
            if choice == "local":
                require(enabled(task) and not s.private, "Local adapter unavailable")
                lineage[task] = os.environ["STUDIO_" + task.upper() + "_MODEL"]
    data = dict(
        source=d,
        qa=qa,
        lineage=lineage,
        attempts=attempts,
        changes=changes[:60],
        digest=digest([d, lineage]),
    )
    return s.save("draft", data, id, base)


def sources(s, row):
    data = row["data"]
    require(
        data["lineage"]["policy"] == s.active, "Brand changed. Save a fresh version."
    )

    def validate_source(item):
        for task in ("speech", "presenter"):
            if task in item["lineage"]:
                require(
                    item["lineage"][task]
                    == os.getenv("STUDIO_" + task.upper() + "_MODEL"),
                    "Adapter changed. Save a fresh version.",
                )
        if item["source"].get("provider") == "local":
            require(
                item["lineage"].get("model") == os.getenv("STUDIO_IMAGE_MODEL"),
                "Model changed. Save a new draft.",
            )
        return item["source"]

    yield validate_source(data)
    if data["source"]["kind"] == "art":
        while data["source"].get("mask") or data["source"].get("protect"):
            v = data["lineage"]["parent"]
            if not v:
                break
            data = s.get("draft", row["id"], v)["data"]
            yield validate_source(data)


def resolve(s, job):
    s.allow("edit")
    s.allow("jobs")
    check(not s.private)
    row = s.get("draft", job["source"], job["version"])
    chain = list(sources(s, row))
    for d in chain:
        inspect(s, d)
    if job["fmt"] == "native":
        s.allow("policy")
        for ref in row["data"]["source"].get("include", []):
            item = s.get("draft", ref["id"], ref["version"])
            require(item["data"]["qa"]["deterministic"] == "clear")
            for d in sources(s, item):
                inspect(s, d)
    return row, chain


def handle(s, post, d, id, query):
    check("edit" in s.actions or "review" in s.actions)
    if not post:
        if id:
            job = one(
                "SELECT * FROM draft_export WHERE b=%s AND id=%s AND state='succeeded'",
                s.b,
                id,
            )
            try:
                check(
                    signing.loads(query["ticket"], salt="draft", max_age=300)
                    == [s.t, s.b, s.user, id, job["checksum"]]
                )
            except signing.BadSignature:
                check(False)
            resolve(s, job)
            check(sha(job["artifact"]) == job["checksum"])
            fmt = job["fmt"]
            if fmt == "native":
                check_transfer(s, job["artifact"])
            ext = {
                "native": "zip",
                "poster": "png",
                "proxy": "mp4",
                "swipe": "png",
            }.get(fmt, fmt)
            response = HttpResponse(
                job["artifact"], content_type="application/octet-stream"
            )
            response["Content-Disposition"] = (
                f'attachment; filename="draft-{job["version"]}.{ext}"'
            )
            response["Content-Security-Policy"] = "sandbox; default-src 'none'"
            return response
        jobs = db(
            "SELECT id,source,version,fmt,state,progress,error,checksum FROM draft_export WHERE b=%s ORDER BY created DESC LIMIT 50",
            s.b,
        )
        reports = {
            r["data"]["job"]: r["data"]
            for r in s.items("proofReport")
            if r["actor"] == s.user or "review" in s.actions
        }
        for j in jobs:
            if j["state"] == "succeeded":
                j["report"] = reports.get(j["id"])
                j["ticket"] = signing.dumps(
                    [s.t, s.b, s.user, j["id"], j["checksum"]], salt="draft"
                )
        return dict(
            reports=list(reports.values()),
            drafts=s.items("draft"),
            reviews=s.items("adjudication"),
            jobs=jobs,
            formats=FORMATS,
            localImages=enabled("image") and not s.private,
            localVoice=enabled("speech") and not s.private,
            localPresenter=enabled("presenter") and not s.private,
            private=s.private,
        )
    op = d["op"]
    if op == "adjudicate":
        s.allow("review")
        r = s.get("draft", d["id"])
        check(s.user != r["actor"])
        for src in sources(s, r):
            inspect(s, src)
        proof = None
        if d.get("job"):
            proof = next(
                (
                    x["data"]
                    for x in s.items("proofReport")
                    if x["data"]["job"] == d["job"]
                    and x["data"]["source"] == r["id"]
                    and x["data"]["version"] == r["version"]
                ),
                None,
            )
            require(proof, "Proof is stale")
        if d["decision"] == "reviewed":
            require(
                proof and r["data"]["qa"]["deterministic"] == "clear",
                "Select a checked proof",
            )
        require(
            r["version"] == d["base"]
            and d["decision"] in ("disputed", "revise", "reviewed")
            and d["note"].strip()
        )
        return s.save(
            "adjudication",
            dict(
                source=r["id"],
                version=r["version"],
                digest=r["data"]["digest"],
                artifact=proof["checksum"] if proof else None,
                job=d.get("job"),
                decision=d["decision"],
                note=d["note"][:800],
            ),
        )
    s.allow("edit")
    if op == "import":
        return restore(
            s,
            d["archive"],
            lambda src, prev: (
                save(s, src, prev["id"], prev["version"]) if prev else save(s, src)
            ),
        )
    if op == "save":
        return save(s, d["source"], d.get("id"), d.get("base"), d.get("target"))
    s.allow("jobs")
    if op == "cancel":
        canceled = one(
            "UPDATE draft_export SET state='canceled' WHERE b=%s AND id=%s AND state IN ('queued','running') RETURNING id",
            s.b,
            d["id"],
        )
        settle(s, "export/" + canceled["id"], canceled=True)
        return canceled
    require(op == "queue" and type(d["base"]) is int)
    fmt = d["fmt"]
    job = dict(source=d["id"], version=d["base"], fmt=fmt)
    row, chain = resolve(s, job)
    require(fmt in FORMATS[chain[0]["kind"]].split() + ["native"])
    require(row["data"]["qa"]["deterministic"] == "clear", "Resolve preflight defects")
    # Simultaneous clicks from two tabs share one outstanding render, even
    # when they carry different transport idempotency keys.
    db("SELECT pg_advisory_xact_lock(hashtext(%s))", digest([s.b, s.user, job]))
    pending = db(
        "SELECT id FROM draft_export WHERE b=%s AND source=%s AND version=%s AND fmt=%s AND state IN ('queued','running') LIMIT 1",
        s.b,
        d["id"],
        d["base"],
        fmt,
    )
    if pending:
        return pending[0]
    export = one(
        "INSERT INTO draft_export(t,b,source,version,actor,fmt) VALUES(%s,%s,%s,%s,%s,%s) RETURNING id",
        s.t,
        s.b,
        d["id"],
        d["base"],
        s.user,
        fmt,
    )
    reserve(s, "export/" + export["id"], "render", fmt)
    return export


def progress(j, n):
    # Commit progress independently so the render transaction can be canceled.
    try:
        with transaction.atomic():
            identify(j["actor"])
            scope(j["t"], j["b"])
            return bool(
                db(
                    "UPDATE draft_export SET progress=%s WHERE id=%s AND state='running' AND attempt=%s RETURNING id",
                    n,
                    j["id"],
                    j["attempt"],
                )
            )
    finally:
        connections.close_all()


def produce(s, job, checkpoint, usage):
    row, chain = resolve(s, job)
    if job["fmt"] == "native":
        rows = [row] + [
            s.get("draft", x["id"], x["version"]) for x in chain[0].get("include", [])
        ]
        require(len(rows) <= 10)

        def material(r):
            history = list(sources(s, r))
            ids = {k for item in history for k in inspect(s, item)}
            return r["data"], sorted(ids), history

        return bundle(
            s,
            [material(r) for r in rows],
            lambda d, f: render(s, d, f, checkpoint),
        )
    previous = None
    for item in reversed(chain[1:]):
        checkpoint()
        previous = Image.open(
            io.BytesIO(render(s, item, "png", checkpoint, previous, usage))
        ).convert("RGB")
    return render(s, chain[0], job["fmt"], checkpoint, previous, usage)


def take_export():
    with transaction.atomic():
        rows = db("SELECT * FROM take_export()")
    if not rows:
        return False
    j = rows[0]
    if j["attempt"] > 3:
        return True
    t, b, user = j["t"], j["b"], j["actor"]
    count = 0

    def checkpoint():
        nonlocal count
        count += 1
        if count == 1 or count % 3 == 0:
            require(
                pool.submit(progress, j, min(94, 10 + count * 3)).result(), "Canceled"
            )

    try:
        with ThreadPoolExecutor(1) as pool, transaction.atomic():
            s = Records(t, b, user, *access(t, b, user))
            authorize(s, "export/" + j["id"], "render")
            job = one(
                "SELECT * FROM draft_export WHERE id=%s AND attempt=%s AND state='running'",
                j["id"],
                j["attempt"],
            )
            checkpoint()
            usage = []
            raw = produce(s, job, checkpoint, usage)
            verify(
                raw,
                job["fmt"],
                s.get("draft", job["source"], job["version"])["data"]["source"],
            )
            require(0 < len(raw) <= 32000000, "File too large")
            review = critique(raw, job["fmt"], [t, b, j["id"]])
            error = None
    except Exception as exc:
        logging.warning("Draft %s failed (%s)", j["id"], type(exc).__name__)
        error = (
            str(exc)[:140]
            if type(exc) is ValueError
            else "Check source permissions and output settings"
        )
        raw = None
    with transaction.atomic():
        identify(user)
        scope(t, b)
        db("SELECT pg_advisory_xact_lock(hashtext(%s))", t)
        context = Records(t, b, user, dict(private=False), dict(active=None), [])
        if raw:
            try:
                context = Records(t, b, user, *access(t, b, user))
                context.allow("jobs")
                authorize(context, "export/" + j["id"], "render")
            except (PermissionDenied, Http404, ValueError):
                error = "Entitlement changed during export"
                raw = None
        state = "succeeded" if raw else "failed"
        if db(
            "UPDATE draft_export SET state=%s,checksum=%s,artifact=%s,error=%s,progress=100 WHERE id=%s AND state='running' AND attempt=%s RETURNING id",
            state,
            sha(raw) if raw else None,
            raw,
            error,
            j["id"],
            j["attempt"],
        ):
            settle(
                context,
                "export/" + j["id"],
                cost=sum(m["units"] for m in usage) if raw else 0,
                canceled=not raw,
            )
            if raw:
                s.save(
                    "proofReport",
                    dict(
                        job=j["id"],
                        source=job["source"],
                        version=job["version"],
                        checksum=sha(raw),
                        format=job["fmt"],
                        verified=True,
                        model=review,
                        usage=usage,
                        human="required",
                        release=False,
                    ),
                )
            audit(t, b, user, "formats/render", j["id"], state, uid())
    return True
