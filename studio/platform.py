"""Staff diagnostics have no membership mutation or customer-content response path."""

import secrets
from .core import one, db, check, require, audit, scope, pack, sha
from .commerce import balance, contract, events, lifecycle
from types import SimpleNamespace


def diagnostic(b, job):
    return one(
        """SELECT j.kind,j.state,j.attempt,j.created,o.trace FROM job j
        JOIN outbox o ON (o.t,o.b,o.j,o.generation)=(j.t,j.b,j.id,j.generation)
        WHERE j.b=%s AND j.id=%s""",
        b,
        job,
    )


def health(s):
    jobs = one(
        """SELECT count(*) FILTER(WHERE state='queued') AS backlog,
        coalesce(max(extract(epoch from now()-created)) FILTER(WHERE state='queued'),0)::int AS lag,
        count(*) FILTER(WHERE state IN ('dead','failed')) AS failures,
        count(*) FILTER(WHERE state='running') AS running FROM job WHERE b=%s""",
        s.b,
    )
    jobs["latency"] = one(
        """SELECT percentile_cont(.95) WITHIN GROUP (ORDER BY extract(epoch FROM u.created-j.created)) AS p95
        FROM usage_entry u JOIN job j ON (j.t,j.b,j.id)=(u.t,u.b,u.j) WHERE j.b=%s""",
        s.b,
    )["p95"]
    jobs["uncertain"] = one(
        """SELECT count(*) AS n FROM (SELECT DISTINCT ON(id) data FROM production
        WHERE b=%s AND kind='publication' ORDER BY id,version DESC) x WHERE data->>'state'='unknown'""",
        s.b,
    )["n"]
    # Callback refs deduplicate notifications. The invoice lives in data.
    invoices = {r["ref"]: r["data"] for r in reversed(events(s, "invoice"))}
    callbacks = {r["data"].get("invoice") for r in events(s, "callback")}
    jobs["billing"] = sum(
        x["state"] in ("pending", "unknown", "resolution pending")
        and ref not in callbacks
        or x.get("providerAmount", x.get("amount")) != x.get("amount")
        for ref, x in invoices.items()
    )
    jobs["providerUnavailable"] = one(
        """SELECT count(*) n FROM (SELECT DISTINCT ON(data->>'component') data
        FROM production WHERE b=%s AND kind='serviceIncident' ORDER BY data->>'component',created DESC) x
        WHERE data->>'component'='provider' AND data->>'status'!='resolved'""",
        s.b,
    )["n"]
    jobs["providers"] = db(
        """SELECT data->>'model' AS model,sum((data->>'cost')::bigint) AS cost,
        count(*) FILTER(WHERE data->>'event'='review') AS uncertain FROM journal WHERE t=%s AND kind='usage' GROUP BY 1""",
        s.t,
    )
    # Only report ordinal counts to staff. Model aliases can contain private labels.
    for provider in jobs["providers"]:
        del provider["model"]
    jobs["categories"] = db(
        "SELECT error_code,count(*) AS n FROM job WHERE b=%s AND error_code IS NOT NULL GROUP BY error_code",
        s.b,
    )
    jobs["alerts"] = alerts(jobs)
    jobs["incidents"] = db(
        "SELECT data,created FROM production WHERE b=%s AND kind='serviceIncident' ORDER BY created DESC LIMIT 5",
        s.b,
    )
    jobs["feedback"] = db(
        "SELECT data->>'category' category,count(*) n FROM production WHERE b=%s AND kind='feedback' GROUP BY 1",
        s.b,
    )
    return dict(
        **jobs, balance=balance(s), plan=contract(s)["version"], status=lifecycle(s)
    )


def alerts(metrics):
    return [
        dict(destination="local-operations", severity=severity, reason=k)
        for k, limit, severity in [
            ("lag", 60, 2),
            ("uncertain", 0, 1),
            ("billing", 0, 2),
            ("failures", 0, 2),
            ("providerUnavailable", 0, 2),
        ]
        if metrics.get(k, 0) > limit
    ]


def staff(user, d, post, trace):
    check(user.is_staff)
    if not post:
        retries = db(
            "SELECT retry,expires FROM signup WHERE retry IS NOT NULL AND expires>now()"
        )
        rows = db("SELECT * FROM public_scopes()")
        for r in rows:
            scope(r["t"], r["b"])
            r["health"] = health(SimpleNamespace(**r, private=False))
            r["plans"] = db(
                """SELECT p.id,p.data->>'product' product,p.data->>'from' starts,p.data->>'to' ends
              FROM production p WHERE p.b=%s AND p.kind='planRequest' AND NOT EXISTS
                (SELECT 1 FROM audit a WHERE a.b=p.b AND a.action='platform/plan' AND a.target=p.id::text)""",
                r["b"],
            )
            r["cases"] = db(
                "SELECT id,data->>'purpose' purpose,expires FROM capability WHERE b=%s AND actor=%s AND kind='case' AND NOT revoked",
                r["b"],
                user.pk,
            )
        return dict(tenants=rows, retries=retries)
    if d["op"] == "retryProvision":
        pending = one(
            "SELECT token FROM signup WHERE retry=%s AND expires>now() FOR UPDATE",
            d["id"],
        )
        tenant = one("SELECT activate_company(%s) id", pending["token"])["id"]
        check(tenant)
        b = one("SELECT b FROM public_scopes() WHERE t=%s", tenant)["b"]
        scope(tenant, b)
        audit(tenant, b, user.pk, "platform/retry", d["id"], "verified signup", trace)
        return dict(verified=True)
    if d["op"] == "plan":
        from .commerce import manage
        from .records import Records

        r = one("SELECT * FROM public_scopes() WHERE b=%s", d["brand"])
        db("SELECT pg_advisory_xact_lock(hashtext(%s))", r["t"])
        scope(r["t"], r["b"])
        s = Records(
            r["t"],
            r["b"],
            user.pk,
            dict(private=False, role="platform"),
            dict(active=None),
            [],
        )
        request = s.get("planRequest", d["id"])
        check(request["actor"] != user.pk and lifecycle(s) in ("active", "grace"))
        one(
            "SELECT actor FROM membership WHERE t=%s AND actor=%s AND role='owner' AND (until_at IS NULL OR until_at>now()) FOR SHARE",
            s.t,
            request["actor"],
        )
        check(
            not db(
                "SELECT 1 FROM audit WHERE b=%s AND action='platform/plan' AND target=%s",
                s.b,
                request["id"],
            )
        )
        check(request["data"]["prior"] == contract(s)["version"])
        result = manage(s, request["data"] | dict(op="plan"))
        audit(s.t, s.b, user.pk, "platform/plan", request["id"], "owner request", trace)
        return result
    if d["op"] == "incident":
        from .core import uid

        row = one("SELECT t,b FROM public_scopes() WHERE b=%s", d["brand"])
        scope(row["t"], row["b"])
        require(
            d["component"] in ("worker", "provider", "billing", "publication")
            and d["status"] in ("investigating", "recovering", "resolved")
        )
        incident = uid()
        db(
            "INSERT INTO production(t,b,kind,id,version,actor,data) VALUES(%s,%s,'serviceIncident',%s,1,%s,%s)",
            row["t"],
            row["b"],
            incident,
            user.pk,
            pack(dict(component=d["component"], status=d["status"])),
        )
        audit(
            row["t"],
            row["b"],
            user.pk,
            "support/incident",
            incident,
            d["status"],
            trace,
        )
        return dict(id=incident)
    check(d["op"] == "diagnose")
    rows = db(
        """SELECT c.* FROM capability c JOIN public_scopes() x USING(t,b) WHERE c.id=%s AND c.actor=%s
        AND c.kind='case' AND NOT c.revoked AND c.expires>clock_timestamp()""",
        d["id"],
        user.pk,
    )
    check(rows)
    r = rows[0]
    scope(r["t"], r["b"])
    one(
        "SELECT id FROM capability WHERE id=%s AND NOT revoked AND expires>clock_timestamp() FOR SHARE",
        r["id"],
    )
    audit(
        r["t"],
        r["b"],
        user.pk,
        "support/diagnose",
        r["id"],
        r["data"]["purpose"],
        trace,
    )
    return diagnostic(r["b"], r["data"]["job"])


def enabled(s):
    flags = s.items("developerFlag")
    return not flags or flags[0]["data"]["enabled"]


def issue(s, kind, actor, data):
    token = None if kind == "case" else secrets.token_urlsafe(32)
    row = one(
        """INSERT INTO capability(t,b,actor,kind,data,secret,expires)
        VALUES(%s,%s,%s,%s,%s,%s,CASE WHEN %s THEN now()+interval '1 day' END) RETURNING id,expires""",
        s.t,
        s.b,
        actor,
        kind,
        pack(data),
        sha(token.encode()) if token else None,
        bool(token),
    )
    if token:
        row["token"] = token
    return row


def control(s, d, post):
    from .maintenance import subscribe, destinations, notify

    if post and d["op"] == "feedback":
        s.allow("read")
        require(d["category"] in ("confusing", "slow", "broken", "helpful"))
        return s.save("feedback", dict(category=d["category"]))
    check(s.role == "owner" and not s.limited)
    if not post:
        import os
        from .governance import policy

        return dict(
            health=health(s),
            enterprise=bool(contract(s).get("enterprise")),
            directory=os.getenv("STUDIO_SCIM") == "1",
            policy=policy(s),
            notifications=db(
                "SELECT created,data FROM production WHERE b=%s AND kind='serviceAlert' ORDER BY created DESC LIMIT 25",
                s.b,
            ),
            destinations=list(destinations()),
            traces=db(
                """SELECT r.data->>'campaign' AS campaign,o.trace,j.id AS job,j.state,f.hash AS artifact
              FROM relay r JOIN job j ON (j.t,j.b,j.id)=(r.t,r.b,(r.data->'result'->>'id')::uuid)
              JOIN outbox o ON (o.t,o.b,o.j,o.generation)=(j.t,j.b,j.id,j.generation)
              LEFT JOIN result f ON (f.t,f.b,f.j,f.step)=(j.t,j.b,j.id,'png')
              WHERE r.kind='renders' AND r.b=%s ORDER BY j.created DESC LIMIT 50""",
                s.b,
            ),
            enabled=enabled(s),
            credentials=db(
                "SELECT id,actor,kind,data,expires,revoked FROM capability WHERE b=%s",
                s.b,
            ),
            history=db(
                "SELECT actor,action,target,created,trace FROM audit WHERE b=%s AND action LIKE 'support/%%' ORDER BY created DESC",
                s.b,
            ),
            transfers=db(
                "SELECT id,kind,state,updated,data FROM relay WHERE b=%s ORDER BY updated DESC LIMIT 50",
                s.b,
            ),
        )
    op = d["op"]
    if op == "subscribe":
        return subscribe(s, d)
    if op == "requestPlan":
        from .commerce import manage

        terms = {k: d[k] for k in ("product", "catalogVersion", "from", "to")}
        manage(s, terms | dict(op="previewPlan"))
        return s.save("planRequest", terms | dict(prior=contract(s)["version"]))
    if op == "replay":
        if one("SELECT data FROM relay WHERE b=%s AND id=%s", s.b, d["id"])["data"].get(
            "binding"
        ):
            return notify(s, d["id"], True)
        from .developer import deliver
        from django.core import signing

        def local_sink(message):
            key = one(
                "SELECT credential FROM relay WHERE b=%s AND id=%s", s.b, d["id"]
            )["credential"]
            event = signing.loads(message, salt="studio.callback." + key, max_age=60)
            s.save("testCallback", event)

        return deliver(s, d["id"], local_sink, True)
    if op == "diagnose":
        return diagnostic(s.b, d["job"])
    if op == "case":
        check(not s.private)
        require(d["purpose"] in ("failure", "delay", "retry"))
        diagnostic(s.b, d["job"])
        one(
            "SELECT id FROM auth_user WHERE id=%s AND is_staff AND is_active AND id<>%s",
            d["staff"],
            s.user,
        )
        return issue(s, "case", d["staff"], dict(job=d["job"], purpose=d["purpose"]))
    if op == "approve":
        return one(
            """UPDATE capability SET expires=now()+interval '15 minutes'
          WHERE id=%s AND b=%s AND kind='case' AND expires IS NULL AND NOT revoked RETURNING id,expires""",
            d["id"],
            s.b,
        )
    if op == "revoke":
        return one(
            "UPDATE capability SET revoked=true WHERE b=%s AND id=%s RETURNING id",
            s.b,
            d["id"],
        )
    if op in ("flag", "rollback"):
        flags = s.items("developerFlag")
        previous = enabled(s)
        value = d.get("enabled") if op == "flag" else flags[0]["data"]["previous"]
        require(type(value) is bool)
        return s.save("developerFlag", dict(enabled=value, previous=previous))
    from .governance import govern

    return govern(s, d)
