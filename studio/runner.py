"""One local step per transaction. A retry always compares the immutable checkpoint."""

from django.db import transaction
from django.core.exceptions import PermissionDenied
from django.http import Http404
from .core import access, audit, db, uid, Conflict, require
from .records import Records
from .workflow import workflow
import logging


def enqueue_step(s, id, version):
    db(
        "INSERT INTO workflow_queue(t,b,id,version,actor) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
        s.t,
        s.b,
        id,
        version,
        s.user,
    )


def schedule_run(s, d):
    from .planning import active_row

    s.allow("jobs")
    s.allow("edit")
    row = s.get("workflow", d["id"])
    if row["version"] != d["base"]:
        raise Conflict()
    x = row["data"]
    active_row(s, x["brief"], x["row"])
    require(x["mode"] == "automated" and x["state"] == "running")
    enqueue_step(s, row["id"], row["version"])
    return dict(id=row["id"], version=row["version"], state="queued")


@transaction.atomic
def run_one():
    jobs = db("SELECT * FROM take_workflow()")
    if not jobs:
        return False
    j = jobs[0]
    t, b, user = j["t"], j["b"], j["actor"]
    db("SELECT pg_advisory_xact_lock(hashtext(%s))", t)
    try:
        with transaction.atomic():
            s = Records(t, b, user, *access(t, b, user))
            from .commerce import gate

            gate(s, "generate")
            result = workflow(s, dict(op="advance", id=j["id"], base=j["version"]))
            audit(t, b, user, "workflow/step", j["id"], result["state"], uid())
            if result["state"] == "running":
                enqueue_step(s, j["id"], result["version"])
    except (Conflict, PermissionDenied, Http404, ValueError) as exc:
        # Stale, canceled and revoked work must never regain authority on retry.
        logging.warning(
            "Workflow stopped at checkpoint %s v%s (%s)",
            j["id"],
            j["version"],
            type(exc).__name__,
        )
    return True
