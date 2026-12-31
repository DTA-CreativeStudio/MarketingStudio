"""Bearer-only endpoints. The issuer supplies the maximum rights, never approval authority."""

from django.http import JsonResponse
from django.conf import settings
from django.core import signing
from .core import one, db, check, require, sha, access, audit, digest, enqueue, Conflict
from .commerce import lifecycle, contract, gate
from .entitlements import start_render
from .platform import enabled
from .records import Records
from .hybrid import work, queue
from .governance import policy


def service(req, path, post, d, trace):
    auth = req.headers.get("Authorization", "")
    check(auth.startswith("Bearer ") and len(auth) < 128)
    db("SELECT set_config('studio.credential',%s,true)", sha(auth[7:].encode()))
    keys = db(
        "SELECT * FROM capability WHERE secret=%s AND NOT revoked AND expires>now()",
        sha(auth[7:].encode()),
    )
    check(keys)
    key = keys[0]
    t, b, user = key["t"], key["b"], key["actor"]
    db("SELECT pg_advisory_xact_lock(hashtext(%s))", t)
    m, brand, actions = access(t, b, user)
    s = Records(t, b, user, m, brand, actions)
    check(
        s.role == "owner"
        and not s.limited
        and lifecycle(s) in ("active", "grace")
        and not contract(s)["expired"]
    )
    check(
        db(
            "SELECT id FROM capability WHERE id=%s AND NOT revoked AND expires>clock_timestamp() FOR SHARE",
            key["id"],
        )
    )
    one("SELECT id FROM auth_user WHERE id=%s AND is_active", user)
    if key["kind"] == "directory":
        from .governance import directory

        return directory(s, key, req, path, d, trace)
    if key["kind"] == "worker":
        check(path == "worker" and post)
        result = work(s, key, d)
        audit(t, b, user, "worker/" + d["op"], key["id"], "connector", trace)
        return result
    check(
        key["kind"] == "service"
        and enabled(s)
        and not s.private
        and policy(s)["region"] == "local"
    )
    check(path in key["data"]["scopes"])
    count = one(
        """INSERT INTO api_window VALUES(%s,date_trunc('minute',now()),1)
         ON CONFLICT(t) DO UPDATE SET minute=excluded.minute,used=CASE WHEN api_window.minute=excluded.minute THEN api_window.used+1 ELSE 1 END RETURNING used""",
        t,
    )["used"]
    if count > getattr(settings, "API_PER_MINUTE", 60):
        return JsonResponse(
            dict(error="Tenant limit reached"),
            status=429,
            headers={"Retry-After": "60"},
        )
    if post:
        check(path in ("campaigns", "renders"))
        token = req.headers["Idempotency-Key"]
        require(0 < len(token) <= 128)
        ref = digest([key["id"], path, token])
        prior = db(
            "SELECT data FROM relay WHERE credential=%s AND data->>'ref'=%s",
            key["id"],
            ref,
        )
        if prior:
            if prior[0]["data"]["digest"] != digest(d):
                raise Conflict()
            result = prior[0]["data"]["result"]
        else:
            if path == "campaigns":
                require(
                    isinstance(d["name"], str) and 0 < len(d["name"].strip()) <= 120
                )
                result = one(
                    "INSERT INTO campaign(t,b,name) VALUES(%s,%s,%s) RETURNING id,version",
                    t,
                    b,
                    d["name"],
                )
            else:
                gate(s, "render")
                job = enqueue(t, b, user, d["revisionId"], ref, "render", trace)
                check(job["actor"] == user)
                start_render(s, job)
                result = dict(id=job["id"])
            from .maintenance import binding

            subscription = binding(s, key["id"], path)
            campaign = d.get("campaignId") if path == "renders" else result["id"]
            if campaign:
                one("SELECT id FROM campaign WHERE b=%s AND id=%s", b, campaign)
            receipt = queue(
                s,
                key["id"],
                path,
                dict(
                    ref=ref,
                    digest=digest(d),
                    result=result,
                    trace=trace,
                    binding=subscription,
                    campaign=campaign,
                ),
            )
            if subscription:
                db("UPDATE relay SET due=now() WHERE id=%s", receipt["id"])
            audit(t, b, user, "service/" + path, key["id"], "service", trace)
    else:
        offset = int(req.GET.get("offset", 0))
        require(0 <= offset <= 100000)
        if path == "metrics":
            from .outcomes import summary

            result = dict(current=summary(s, req.GET)["current"])
        else:
            query = {
                "campaigns": "SELECT id,name,version FROM campaign WHERE b=%s",
                "assets": "SELECT id,hash FROM asset WHERE b=%s AND state='ready' AND rights->>'consent'='true' AND (rights->>'expiry')::date>=current_date AND coalesce(rights->>'restricted','false')='false'",
                "renders": "SELECT id,state,progress FROM job WHERE b=%s AND kind='render'",
                "approvals": "SELECT id,r,state FROM review WHERE b=%s",
            }[path]
            args = [b]
            if req.GET.get("id"):
                query += " AND id=%s"
                args.append(req.GET["id"])
            rows = db(query + " ORDER BY id LIMIT 26 OFFSET %s", *args, offset)
            result = dict(
                items=rows[:25], nextOffset=offset + 25 if len(rows) > 25 else None
            )
    response = JsonResponse(result)
    if req.headers.get("Studio-Version") == "preview":
        response["Warning"] = '299 Studio "Preview deprecated. Use v1"'
    return response


def deliver(s, event, sink, replay=False):
    """Sign a minimal envelope. Only a deployment-supplied test sink can receive it."""
    row = one(
        """SELECT r.* FROM relay r JOIN capability c ON c.id=r.credential
      WHERE r.b=%s AND r.id=%s AND c.kind='service' AND NOT c.revoked AND c.expires>now() FOR UPDATE OF r""",
        s.b,
        event,
    )
    check(enabled(s))
    if row["state"] == "sent" and not replay:
        return dict(state="sent")
    payload = dict(id=row["id"], kind=row["kind"], resource=row["data"]["result"]["id"])
    try:
        sink(signing.dumps(payload, salt="studio.callback." + row["credential"]))
        state = "sent"
    except OSError:
        state = "retry"
    return one(
        "UPDATE relay SET state=%s,attempt=attempt+1,updated=now() WHERE id=%s RETURNING state",
        state,
        event,
    )
