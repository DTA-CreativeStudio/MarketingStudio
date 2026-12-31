"""Durable local maintenance. Each tick rechecks the grant under its tenant lock."""

import json
import os
import http.client
import logging
from django.db import transaction, IntegrityError
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.http import Http404
from .core import db, one, access, check, require, audit, uid, scope
from .records import Records
from .commerce import lifecycle, contract
from .governance import withdraw, govern
from .platform import enabled


def destinations():
    # Subscribers choose aliases only. Host, path and ports are deployment policy.
    ports = json.loads(os.getenv("STUDIO_LOOPBACK_SINKS", "{}"))
    require(
        isinstance(ports, dict)
        and all(
            isinstance(k, str) and type(v) is int and 1024 <= v < 65536
            for k, v in ports.items()
        )
    )
    return ports


def subscribe(s, d):
    check(enabled(s) and not s.private)
    key = one(
        "SELECT id,data FROM capability WHERE b=%s AND id=%s AND actor=%s AND kind='service' AND NOT revoked AND expires>now()",
        s.b,
        d["id"],
        s.user,
    )
    topics = d["topics"]
    require(
        isinstance(topics, list)
        and set(topics) <= set(key["data"]["scopes"]) & {"campaigns", "renders"}
    )
    check(
        not topics
        or (
            d["destination"] in destinations()
            and len(os.getenv("STUDIO_SINK_SECRET", "")) >= 32
        )
    )
    return s.save(
        "subscriptionBinding",
        dict(
            credential=key["id"],
            topics=topics,
            destination=d["destination"] if topics else None,
        ),
    )


def binding(s, credential, topic):
    row = next(
        (
            r
            for r in s.items("subscriptionBinding")
            if r["data"]["credential"] == credential
        ),
        None,
    )
    if row and topic in row["data"]["topics"]:
        return row["id"]


def notify(s, event, replay=False):
    from .developer import deliver

    row = one("SELECT * FROM relay WHERE b=%s AND id=%s FOR UPDATE", s.b, event)
    current = binding(s, row["credential"], row["kind"])
    check(current and row["data"].get("binding") == current)
    alias = s.get("subscriptionBinding", current)["data"]["destination"]

    def sink(message):
        # The signature key is independent of Django session signing.
        secret = os.getenv("STUDIO_SINK_SECRET", "")
        port = destinations().get(alias)
        if not port or len(secret) < 32:
            raise ConnectionError()
        payload = signing.loads(
            message, salt="studio.callback." + row["credential"], max_age=60
        )
        signer = signing.TimestampSigner(
            key=secret, salt="studio.event.v1", fallback_keys=[]
        )
        body = signer.sign_object(payload)
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            conn.request(
                "POST",
                "/studio/events",
                body,
                {"Content-Type": "text/plain", "Idempotency-Key": event},
            )
            if not 200 <= conn.getresponse().status < 300:
                raise ConnectionError()
        except http.client.HTTPException:
            raise ConnectionError() from None
        finally:
            conn.close()

    result = deliver(s, event, sink, replay)
    return (
        one(
            """UPDATE relay SET due=CASE WHEN state='retry' AND attempt<5 THEN now()+interval '1 second'*power(2,attempt) END,
        state=CASE WHEN state='retry' AND attempt>=5 THEN 'dead' ELSE state END WHERE id=%s RETURNING state,attempt""",
            event,
        )
        if result
        else {}
    )


def tick():
    from django.conf import settings
    from .storage import drain_previews

    if settings.ENV.get("PREVIEW_STORE") == "s3":
        for row in db("SELECT * FROM purge_scopes()"):
            drain_previews(row["t"], row["b"])
    with transaction.atomic():
        pending = db(
            "SELECT * FROM pending_maintenance() WHERE kind='callback' OR %s ORDER BY id LIMIT 32",
            os.getenv("STUDIO_RETENTION_SWEEP") == "enabled",
        )
    for r in pending:
        t, b, actor, event = r["t"], r["b"], r["actor"], r["id"]
        try:
            with transaction.atomic():
                db("SELECT pg_advisory_xact_lock(hashtext(%s))", t)
                s = Records(t, b, actor, *access(t, b, actor))
                check(s.role == "owner" and not s.limited)
                if r["kind"] == "callback":
                    check(
                        lifecycle(s) in ("active", "grace")
                        and not contract(s)["expired"]
                    )
                    if db(
                        "SELECT 1 FROM relay WHERE id=%s AND due<=now() FOR UPDATE",
                        event,
                    ):
                        notify(s, event)
                else:
                    if os.getenv("STUDIO_RETENTION_SWEEP") != "enabled":
                        continue
                    # Recheck the latest policy after acquiring the lock. A hold
                    # acquired between candidate discovery and execution wins.
                    if not db(
                        """SELECT 1 FROM asset a WHERE b=%s AND id=%s AND created+
                        (SELECT (data->>'days')::int FROM journal WHERE b=a.b AND kind='retain' AND ref=a.id::text ORDER BY seq DESC LIMIT 1)*interval '1 day'<=now()
                        AND NOT coalesce((SELECT (data->>'active')::boolean FROM journal WHERE b=a.b AND kind='hold' AND ref=a.id::text ORDER BY seq DESC LIMIT 1),false) FOR UPDATE""",
                        b,
                        event,
                    ):
                        continue
                    withdraw(s, event)
                    action = "retention/deleted"
                    try:
                        with transaction.atomic():
                            govern(s, dict(op="delete", asset=event))
                            # Force deferred foreign keys before leaving the savepoint.
                            db("SET CONSTRAINTS ALL IMMEDIATE")
                    except IntegrityError:
                        action = "retention/blocked"
                    audit(t, b, actor, action, event, "retention", uid())
        except (PermissionDenied, Http404, ValueError):
            if r["kind"] == "callback":
                with transaction.atomic():
                    scope(t, b)
                    db(
                        "UPDATE relay SET due=NULL,state='paused' WHERE id=%s AND due<=now()",
                        event,
                    )
            logging.warning("Maintenance scope denied")


def monitor():
    """Record changes in alert state in the local tenant inbox, without content."""
    from .platform import health

    with transaction.atomic():
        scopes = db("SELECT * FROM monitoring_scopes()")
    for row in scopes:
        t, b, actor = row.values()
        try:
            with transaction.atomic():
                if not one(
                    "SELECT pg_try_advisory_xact_lock(hashtext(%s)) acquired", t
                )["acquired"]:
                    continue
                s = Records(t, b, actor, *access(t, b, actor))
                prev = db(
                    "SELECT data FROM production WHERE b=%s AND kind='serviceAlert' ORDER BY created DESC LIMIT 1",
                    b,
                )
                old = (
                    {x["reason"] for x in prev[0]["data"]["active"]} if prev else set()
                )
                active = health(s)["alerts"]
                new = {x["reason"] for x in active}
                if old != new:
                    s.save(
                        "serviceAlert", dict(active=active, recovered=sorted(old - new))
                    )
        except (PermissionDenied, Http404):
            continue
