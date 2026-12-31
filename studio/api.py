import json
from django.core.exceptions import RequestDataTooBig
from django.db import OperationalError
from redis import RedisError
import logging
from django.contrib import auth

from django.core.exceptions import PermissionDenied
from django.db import transaction, IntegrityError, DataError
from django.http import HttpResponse, JsonResponse, Http404
from django.urls import path, re_path
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings
from .core import (
    db,
    one,
    access,
    scope,
    identify,
    check,
    require,
    permissions,
    membership,
    uid,
    sha,
    pack,
    digest,
    version,
    enqueue,
    original,
    audit,
    validate_scene,
    Conflict,
)
from .assets import upload, start
from .payments import callback
from .policy import resolve
from .catalog import catalog
from .storage import preview
from sources import validate


@ensure_csrf_cookie
def web(request, file="index.html"):
    return HttpResponse(
        (settings.BASE / "web" / file).read_bytes(),
        content_type={
            "index.html": "text/html",
            "app.js": "text/javascript",
            "production.js": "text/javascript",
            "layers.js": "text/javascript",
            "operations.js": "text/javascript",
            "control.js": "text/javascript",
            "formats.js": "text/javascript",
            "style.css": "text/css",
        }[file]
        + ";charset=utf-8",
    )


def api(request, route):
    import time

    started = time.monotonic()
    trace = uid()
    try:
        with transaction.atomic():
            result = handle(request, route, trace)
            response = (
                result
                if isinstance(result, HttpResponse)
                else JsonResponse(
                    result,
                    status=202 if route == "jobs" and request.method == "POST" else 200,
                )
            )
    except (OperationalError, RedisError):
        logging.error("Dependency unavailable trace=%s", trace)
        response = JsonResponse(
            dict(error="Service temporarily unavailable", traceId=trace), status=503
        )
    except (
        RequestDataTooBig,
        OverflowError,
        IndexError,
        RecursionError,
        AttributeError,
        PermissionDenied,
        Http404,
        ValueError,
        KeyError,
        TypeError,
        DataError,
        IntegrityError,
        Conflict,
    ) as e:
        code = (
            403
            if isinstance(e, PermissionDenied)
            else 404
            if isinstance(e, Http404)
            else 409
            if isinstance(e, (IntegrityError, Conflict))
            else 400
        )
        logging.warning(
            "request rejected status=%s trace=%s actor=%s", code, trace, request.user.pk
        )
        response = JsonResponse(
            dict(
                error=str(e)
                if type(e) is ValueError
                else {
                    403: "Access denied",
                    404: "Unavailable",
                    409: "Conflict. Reload and retry.",
                    400: "Invalid input",
                }[code],
                traceId=trace,
            ),
            status=code,
        )
    response["X-Correlation-ID"] = trace
    logging.info(
        pack(
            dict(
                trace=trace,
                status=response.status_code,
                ms=round(1000 * (time.monotonic() - started)),
                component="api",
            )
        )
    )
    response["Cache-Control"] = "private, no-store"
    return response


def handle(req, route, trace):
    post = req.method == "POST"
    patch = req.method == "PATCH" and route.startswith("developer/scim/v2/Users/")
    check(
        post
        or req.method == "GET"
        or patch
        or (req.method == "DELETE" and route.startswith("developer/scim/v2/Users/"))
    )
    d = (
        json.loads(req.body)
        if (post or patch)
        and req.content_type in ("application/json", "application/scim+json")
        else {}
    )
    require(isinstance(d, dict))
    if route.startswith("developer/"):
        from .developer import service

        return service(req, route.split("/", 1)[1], post, d, trace)
    if route == "oidc" and post:
        from .governance import federation

        return federation(req, d)
    if route == "health" and not post:
        from redis import Redis

        one("SELECT 1")
        q = Redis(port=56389, socket_timeout=2)
        return dict(api=True, queue=q.ping(), worker=bool(q.get("studio:heartbeat")))
    if route in ("signup", "verify") and post:
        from .commerce import signup

        return signup(d, route == "verify")
    if route == "login" and post:
        require(all(isinstance(d[k], str) and d[k] for k in ("username", "password")))
        user = auth.authenticate(req, username=d["username"], password=d["password"])
        check(user)
        auth.login(req, user)
        req.session.pop("federated", None)
        logging.info("Login actor=%s trace=%s", user.pk, trace)
        req.session.pop("scope", None)
        return {"user": user.username}
    check(req.user.is_authenticated)
    user = req.user.pk
    identify(user)
    federation_scope = req.session.get("federated")
    if federation_scope and route != "logout":
        import time

        check(time.time() < federation_scope[2] and route not in ("accept", "platform"))
    if route == "platform":
        from .platform import staff

        return staff(req.user, d, post, trace)
    if route == "logout" and post:
        logging.info("Logout actor=%s trace=%s", user, trace)
        auth.logout(req)
        return {}
    if route == "accept" and post:
        db("SELECT set_config('studio.invitation',%s,true)", sha(d["token"].encode()))
        inv = one(
            "UPDATE invite SET used=true WHERE token=%s AND username=%s AND NOT used AND NOT canceled AND expires>now() RETURNING *",
            sha(d["token"].encode()),
            req.user.username,
        )
        scope(inv["t"])
        db("SELECT pg_advisory_xact_lock(hashtext(%s))", inv["t"])
        from .commerce import seats
        from types import SimpleNamespace

        seats(SimpleNamespace(t=inv["t"], private=False))
        # A tenant-wide invitation retains its issuing brand for audit purposes.
        selected = inv["limited"] or inv["origin"]
        scope(inv["t"], selected)
        if inv["issuer"]:
            issuer = membership(inv["t"], inv["issuer"], "FOR SHARE OF m")
            check(
                issuer["role"] == "owner"
                or (issuer["role"] == "admin" and inv["role"] not in ("owner", "admin"))
            )
        db(
            "INSERT INTO membership(t,actor,role,limited) VALUES(%s,%s,%s,%s)",
            inv["t"],
            user,
            inv["role"],
            inv["limited"],
        )
        audit(inv["t"], selected, user, route, user, "accepted", trace)
        return {}
    if route == "scopes":
        choices = db(
            "SELECT membership.t,tenant.name,brand.id b,brand.name label FROM membership JOIN tenant ON tenant.id=membership.t JOIN brand ON brand.t=membership.t WHERE actor=%s AND role!='revoked' AND (until_at IS NULL OR until_at>now()) AND (limited IS NULL OR limited=brand.id) ORDER BY tenant.name DESC,brand.name",
            user,
        )
        if federation_scope:
            choices = [c for c in choices if c["t"] == federation_scope[0]]
        if post:
            check(any(x["t"] == d["t"] and x["b"] == d["b"] for x in choices))
            req.session["scope"] = [d["t"], d["b"]]
        return dict(
            choices=choices,
            current=req.session.get("scope"),
            user=req.user.username,
            staff=req.user.is_staff,
        )
    check(req.session.get("scope"))
    t, b = req.session["scope"]
    check(not federation_scope or federation_scope[0] == t)
    check(req.headers.get("X-Brand", b) == b)
    if post and (
        route.startswith(("jobs/", "assets/"))
        or route
        in (
            "members",
            "policies/activate",
            "authority",
            "jobs",
            "operations",
            "control",
            "invite",
            "formats",
            "production",
        )
    ):
        db("SELECT pg_advisory_xact_lock(hashtext(%s))", t)
    m, brand, actions = access(t, b, user)

    from .records import Records
    from .commerce import gate, lifecycle, seats

    context = Records(t, b, user, m, brand, actions)
    from .governance import enforce

    enforce(context, req.session)
    life = lifecycle(context)
    if life not in ("active", "grace"):
        check(
            route in ("state", "operations", "usage")
            and (
                not post
                or (
                    route == "operations"
                    and life != "closed"
                    and d.get("op")
                    in ("lifecycle", "checkout", "sync", "resolveException")
                )
            )
        )
        if route == "state":
            return dict(
                role=m["role"],
                actor=user,
                actions=[],
                private=m["private"],
                dual=m["dual"],
                projects=[],
                assets=[],
                policies=[],
                jobs=[],
            )
    if m["limited"]:
        actions = [a for a in actions if a != "manage"]
    # A retry must be authorized in the same scope and membership version.
    key = req.headers.get("Idempotency-Key") if post and route != "jobs" else None
    if route == "control" and d.get("op") in ("diagnose", "audit"):
        key = None
    # Re-authorize reads and previews on replay. Never cache deleted sources,
    # expiring asset rights or compiled private fragments in write receipts.
    if route == "production" and d.get("op") in (
        "history",
        "export",
        "compile",
        "layout",
        "migrate",
        "proof",
        "estimate",
        "research",
    ):
        key = None
    if key:
        require(0 < len(key) <= 128 and key.isprintable())
        fingerprint = digest([route, m["version"], m["role"], sha(req.body)])
        db("SELECT pg_advisory_xact_lock(hashtext(%s))", key)
        cached = db(
            "SELECT fingerprint,response FROM receipt WHERE t=%s AND b=%s AND actor=%s AND key=%s",
            t,
            b,
            user,
            key,
        )
        if cached:
            if cached[0]["fingerprint"] != fingerprint:
                raise Conflict()
            response = cached[0]["response"]
            if route == "invite":
                manage_invites(m)
                one(
                    "SELECT id FROM invite WHERE id=%s AND NOT canceled AND NOT used AND expires>now()",
                    response["id"],
                )
                response["token"] = invitation_token(response["id"])
            if route == "production" and d.get("op") in ("claim", "verify"):
                from .intelligence import scrub_sources
                from .records import Records

                scrub_sources(Records(t, b, user, m, brand, actions), "claim", response)
            return response
    # Replay a scoped receipt before charging for seats or work again.
    if post and route.startswith("jobs/") and route.endswith("/retry"):
        gate(context, "render")
    if (
        post
        and route == "members"
        and d["role"] != "revoked"
        and db(
            "SELECT actor FROM membership WHERE actor=%s AND role='revoked'", d["actor"]
        )
    ):
        seats(context)
    if post and (
        (
            route == "jobs"
            and not db(
                "SELECT 1 FROM job WHERE t=%s AND b=%s AND actor=%s AND key=%s",
                t,
                b,
                user,
                d["idempotencyKey"],
            )
        )
        or (route == "formats" and d.get("op") == "queue")
        or (
            route == "production"
            and d.get("op") in ("submit", "run", "advance", "workflow", "variant")
        )
    ):
        gate(context, "generate" if route == "production" else "render")
    if post and route == "invite":
        manage_invites(m)
        seats(context)
    if route == "control":
        from .platform import control

        result = control(context, d, post)
    else:
        result = resource(req, route, trace, d, post, user, t, b, m, brand, actions)
    if post:
        target = (
            result.get("id")
            or d.get("actor")
            or d.get("id")
            or route.split("/")[-2:-1]
            or t
        )
        if isinstance(target, list):
            target = target[0]
        audit(
            t,
            b,
            user,
            route + "/" + d["op"]
            if route in ("production", "operations", "control")
            else route,
            target,
            "control"
            if route == "control"
            else d.get("reason")
            or d.get("state")
            or d.get("role")
            or "workspace action",
            trace,
        )
        if key:
            safe = {k: v for k, v in result.items() if k != "token"}
            db(
                "INSERT INTO receipt(t,b,actor,key,fingerprint,response) VALUES(%s,%s,%s,%s,%s,%s)",
                t,
                b,
                user,
                key,
                fingerprint,
                pack(safe),
            )
    return result


def manage_invites(m):
    check(not m["limited"] and m["role"] in ("admin", "owner"))


def invitation_token(id):
    from django.core.signing import Signer

    return Signer(salt="studio.invite").sign(id)


def expire(actor, t):
    # Only sign out sessions currently using the administered tenant.
    from django.contrib.sessions.models import Session

    def revoke():
        for session in Session.objects.iterator():
            data = session.get_decoded()
            if (
                data.get("_auth_user_id") == str(actor)
                and (data.get("scope") or [None])[0] == t
            ):
                session.delete()

    transaction.on_commit(revoke)


def resource(req, route, trace, d, post, user, t, b, m, brand, actions):
    def can(action):
        check(action in actions)

    def manage():
        can("manage")
        check(not m["limited"])

    # Synthetic private approval scenarios opt in only inside isolated tests.
    if (
        m["private"]
        and post
        and not getattr(settings, "SYNTHETIC_APPROVAL_TEST", False)
    ):
        check(route not in ("policies/approve", "policies/activate"))
        check(not (route.startswith("reviews/") and d.get("state") == "approved"))
        check(
            not (
                route == "production"
                and d.get("op") in ("approveTemplate", "approveSlot", "signoff")
            )
        )
    parts = route.split("/")
    root = parts[0]
    id = parts[1] if len(parts) > 1 else None
    op = parts[2] if len(parts) > 2 else None
    if len(parts) > 3:
        raise Http404()
    if route == "operations":
        from .operations import handle_operations
        from .records import Records

        return handle_operations(
            Records(t, b, user, m, brand, actions), d, post, req.GET
        )
    if root == "formats":
        from .exports import handle
        from .records import Records

        return handle(Records(t, b, user, m, brand, actions), post, d, id, req.GET)
    if route in ("production", "knowledge/imports"):
        from .production import handle_production
        from .records import Records

        return handle_production(
            Records(t, b, user, m, brand, actions), route, post, d, req.GET
        )
    if not post:
        if route == "usage":
            can("billing")
            from .operations import handle_operations
            from .records import Records

            overview = handle_operations(
                Records(t, b, user, m, brand, actions), {}, False, {}
            )
            return dict(
                balance=overview.get("balance"),
                ledger=overview.get("usage", []),
                items=db(
                    "SELECT j,quantity,created,'render' unit FROM usage_entry WHERE b=%s ORDER BY created DESC LIMIT 100",
                    b,
                ),
            )
        if route == "state" and actions == ["billing"]:
            return dict(
                role=m["role"],
                actor=user,
                actions=actions,
                private=m["private"],
                dual=m["dual"],
                projects=[],
                assets=[],
                policies=[],
                jobs=[],
            )
        can("read")
        offset = int(req.GET.get("offset", 0))
        require(0 <= offset <= 100000)
        if route == "state":
            return dict(
                role=m["role"],
                actor=user,
                actions=actions,
                private=m["private"],
                dual=m["dual"],
                active=brand["active"],
                **catalog(req, b, offset, brand),
            )
        if route == "search":
            from .catalog import page

            q = req.GET.get("q", "")
            require(0 < len(q) <= 180)
            return page(
                "SELECT id,name FROM project WHERE b=%s AND strpos(lower(name),lower(%s))>0 ORDER BY updated DESC,id",
                [b, q],
                offset,
            )
        if root == "projects" and op == "page":
            from .scene import proof

            row = one(
                "SELECT scene FROM revision WHERE t=%s AND b=%s AND p=%s AND id=%s",
                t,
                b,
                id,
                req.GET["revision"],
            )
            return HttpResponse(
                proof(t, b, row["scene"], int(req.GET.get("page", 0))),
                content_type="image/png",
            )
        if root == "projects" and op == "history":
            return dict(
                items=db(
                    "SELECT id,version,digest,image_hash,logo_hash,scene,created FROM revision WHERE b=%s AND p=%s ORDER BY version DESC,created DESC,id LIMIT 50 OFFSET %s",
                    b,
                    id,
                    offset,
                )
            )
        if root == "assets" and op == "history":
            return dict(
                items=db(
                    """WITH RECURSIVE lineage AS (
            SELECT id,parent,hash,name,created,version FROM asset WHERE b=%s AND id=%s
            UNION SELECT a.id,a.parent,a.hash,a.name,a.created,a.version FROM asset a JOIN lineage l ON a.id=l.parent WHERE a.b=%s)
            SELECT * FROM lineage ORDER BY created DESC""",
                    b,
                    id,
                    b,
                )
            )
        if route == "audit":
            can("audit")
            return dict(
                items=db(
                    "SELECT * FROM audit WHERE b=%s ORDER BY created DESC LIMIT 50 OFFSET %s",
                    b,
                    offset,
                )
            )
        if route == "invitations":
            manage()
            return dict(
                items=db(
                    "SELECT id,username,role,limited,expires,used,canceled FROM invite WHERE issuer=%s OR %s ORDER BY expires DESC LIMIT 100",
                    user,
                    m["role"] == "owner",
                )
            )
        if route == "members":
            manage()
            return dict(items=db("SELECT actor,role,limited,until_at FROM membership"))
        if root == "policies":
            check("review" in actions or "policy" in actions)
            row = one("SELECT * FROM policy WHERE b=%s AND id=%s", b, id)
            return row | {"layers": resolve(m, row["data"], {})}
        if root == "assets":
            if op not in (None, "preview", "sign"):
                raise Http404()
            asset = original(t, b, id)
            if op == "preview":
                return HttpResponse(preview(asset), content_type="image/png")
            if op == "sign":
                from django.core import signing

                return dict(token=signing.dumps([t, b, user, id]))
            from django.core import signing

            try:
                check(
                    signing.loads(req.GET.get("token", ""), max_age=90)
                    == [t, b, user, id]
                )
            except signing.BadSignature:
                raise PermissionDenied()
            return HttpResponse(
                asset["bytes"],
                content_type="application/octet-stream",
                headers={"Content-Disposition": "attachment; filename=original"},
            )
        if root == "jobs":
            if op not in (None, "download", "preview"):
                raise Http404()
            job = one("SELECT * FROM job WHERE b=%s AND id=%s", b, id)
            if op in ("download", "preview"):
                if job["r"]:
                    validate_scene(
                        t,
                        b,
                        one(
                            "SELECT scene FROM revision WHERE b=%s AND id=%s",
                            b,
                            job["r"],
                        )["scene"],
                    )
                artifact = one(
                    "SELECT bytes,preview,hash FROM result WHERE b=%s AND j=%s", b, id
                )
                if op == "preview":
                    return HttpResponse(
                        artifact["preview"] or artifact["bytes"],
                        content_type="image/png",
                    )
                return HttpResponse(
                    artifact["bytes"],
                    content_type="image/png",
                    headers={"Content-Disposition": "attachment; filename=draft.png"},
                )
            return job
        raise Http404()
    if route == "authority":
        manage()
        check(m["role"] == "owner" and not m["private"])
        require(type(d["dual"]) is bool)
        # Tenant settings have a separate write grant with a tenant policy.
        return one(
            "UPDATE tenant SET dual=%s,version=version+1 WHERE id=%s RETURNING dual",
            d["dual"],
            t,
        )
    if route == "invite":
        manage()
        role = d["role"]
        require(role in permissions and role != "support")
        require(role != "owner" or not d.get("limited"))
        check(m["role"] == "owner" or role not in ("owner", "admin"))
        require(
            isinstance(d["username"], str)
            and d["username"].strip()
            and len(d["username"]) <= 150
        )
        invite_id = uid()
        token = invitation_token(invite_id)
        db(
            "INSERT INTO invite(id,token,t,username,role,limited,issuer,origin,expires) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,now()+interval '24 hours')",
            invite_id,
            sha(token.encode()),
            t,
            d["username"],
            role,
            d.get("limited"),
            user,
            b,
        )
        return dict(token=token, id=invite_id)
    if root == "invitations" and op == "revoke":
        manage()
        return one(
            "UPDATE invite SET canceled=true,version=version+1 WHERE id=%s AND NOT used AND (issuer=%s OR %s) RETURNING id",
            id,
            user,
            m["role"] == "owner",
        )
    if route == "sessions/revoke":
        manage()
        check(m["role"] == "owner")
        one("SELECT actor FROM membership WHERE actor=%s", d["actor"])
        expire(d["actor"], t)
        return {}
    if route == "members":
        manage()
        check(m["role"] == "owner")
        role = d["role"]
        require(role in permissions or role == "revoked")
        target = one("SELECT role FROM membership WHERE actor=%s", d["actor"])
        if target["role"] == "owner" and role != "owner":
            require(
                one("SELECT count(*) n FROM membership WHERE role='owner'")["n"] > 1,
                "last owner",
            )
        require(role != "owner" or not d.get("limited"))
        db(
            "UPDATE membership SET role=%s,limited=%s,version=version+1,until_at=CASE WHEN %s='support' THEN now()+interval '1 hour' END WHERE actor=%s",
            role,
            d.get("limited"),
            role,
            d["actor"],
        )
        if role == "revoked":
            expire(d["actor"], t)
        return {}
    if route == "policies/inspect":
        can("policy")
        check(m["private"])
        incoming = validate(d["files"])
        from sources import changes

        latest = db(
            "SELECT data FROM policy WHERE b=%s ORDER BY created DESC LIMIT 1", b
        )
        return {
            "streams": incoming["streams"],
            **changes(latest[0]["data"] if latest else {}, incoming),
        }
    if route == "policies":
        can("policy")
        base = (
            one("SELECT data FROM policy WHERE b=%s AND id=%s", b, d["base"])["data"]
            if d.get("base")
            else {}
        )
        if "files" in d:
            check(m["private"])
            base = validate(d["files"])
        streams = d.get("streams", base.get("streams"))
        require(
            isinstance(streams, list)
            and len(streams) == 8
            and all(isinstance(x, str) and x.strip() for x in streams)
        )
        logos = d.get("logos", {})
        require(isinstance(logos, dict) and logos.keys() <= {"light", "dark", "icon"})
        require(not m["private"] or "config" in base)
        if m["private"]:
            require(
                len(set(logos.values())) == len(logos),
                "Each variant needs its own original",
            )

            from .assets import bind_logos

            base["references"] = bind_logos(t, b, logos)

        return version(
            t, b, base | dict(streams=streams, logos=logos, provisional=True)
        )
    if route == "policies/validate":
        can("policy")
        row = one("SELECT data FROM policy WHERE b=%s AND id=%s", b, d["id"])
        for a in row["data"]["logos"].values():
            original(t, b, a)
        return resolve(m, row["data"], d.get("campaign", {}))
    if route == "policies/approve":
        can("review")
        return one(
            "UPDATE policy SET state='approved',version=version+1 WHERE b=%s AND id=%s AND state='draft' RETURNING id",
            b,
            d["id"],
        )
    if route == "policies/activate":
        can("policy")
        data = one(
            "SELECT data FROM policy WHERE b=%s AND id=%s AND state='approved'",
            b,
            d["id"],
        )["data"]
        if m["private"]:
            require(len(data["logos"]) == 3, "Original logos unresolved")
            from .assets import bind_logos

            require(
                bind_logos(t, b, data["logos"]) == data.get("references"),
                "Revalidate original variants",
            )
        for a in data["logos"].values():
            original(t, b, a)
        db("UPDATE brand SET active=%s,version=version+1 WHERE id=%s", d["id"], b)
        return {}
    if route == "jobs":
        can("jobs")
        job = enqueue(
            t, b, user, d.get("revisionId"), d["idempotencyKey"], d["kind"], trace
        )
        from .entitlements import start_render
        from .records import Records

        start_render(Records(t, b, user, m, brand, actions), job)
        return job | dict(statusUrl="/v1/jobs/" + job["id"])
    if root == "jobs":
        can("jobs")
        from .entitlements import start_render, render_ref, settle
        from .records import Records

        context = Records(t, b, user, m, brand, actions)
        job = one("SELECT * FROM job WHERE b=%s AND id=%s FOR UPDATE", b, id)
        check(job["actor"] == user or "manage" in actions)
        if op == "cancel":
            require(job["state"] in ("queued", "running"))
            settle(context, render_ref(job), canceled=True)
            db("UPDATE job SET state='canceled',lease=null WHERE b=%s AND id=%s", b, id)
        else:
            require(op == "retry" and job["state"] in ("dead", "canceled"))
            settle(context, render_ref(job), canceled=True)
            start_render(
                context, job | dict(generation=job["generation"] + 1, state="queued")
            )
            require(
                one("SELECT waiting FROM studio_load()")["waiting"] < 100, "queue full"
            )
            db(
                "UPDATE job SET state='queued',attempt=0,progress=0,error_code=NULL,generation=generation+1,actor=%s,version=version+1 WHERE b=%s AND id=%s",
                user,
                b,
                id,
            )
            db(
                "INSERT INTO outbox(t,b,j,trace,generation) VALUES(%s,%s,%s,%s,%s)",
                t,
                b,
                id,
                trace,
                job["generation"] + 1,
            )
        return {}
    if root == "reviews" and op == "decisions":
        can("review")
        row = one(
            "SELECT v.*,r.author,r.scene FROM review v JOIN revision r ON r.id=v.r AND r.b=v.b AND r.t=v.t JOIN project p ON p.head=r.id AND p.b=r.b AND p.t=r.t JOIN brand a ON a.id=p.b AND a.t=p.t WHERE v.b=%s AND v.id=%s AND v.state='pending' AND r.policy IS NOT DISTINCT FROM a.active FOR UPDATE OF v,p",
            b,
            id,
        )
        check(
            row["digest"] == d["digest"]
            and (
                user != row["author"]
                or (not m["private"] and not m["dual"] and m["role"] == "owner")
            )
        )
        validate_scene(t, b, row["scene"])
        proof = one(
            "SELECT a.hash FROM result a JOIN job j ON (a.t,a.b,a.j)=(j.t,j.b,j.id) WHERE a.b=%s AND j.r=%s AND a.j=%s AND a.step='png'",
            b,
            row["r"],
            row["evidence_job"],
        )
        check(row["evidence"] == "private draft PNG " + proof["hash"])
        require(d["state"] in ("approved", "rejected"))
        db(
            "UPDATE review SET actor=%s,state=%s,decided=now() WHERE b=%s AND id=%s",
            user,
            d["state"],
            b,
            id,
        )
        return {}
    can("edit")
    if route == "assets":
        if any(d["rights"].get(k) is True for k in ("presenter", "portable")):
            can("policy")
        return start(t, b, d, user)
    if root == "assets" and op == "upload":
        return upload(t, b, id, req.body, user)
    if root == "assets" and op == "rights":
        from .core import allowed

        require(allowed(d["rights"]), "Missing license, consent or valid expiry")
        old = one("SELECT rights FROM asset WHERE b=%s AND id=%s FOR UPDATE", b, id)[
            "rights"
        ]
        if any(
            old.get(k) != d["rights"].get(k)
            for k in ("presenter", "portable", "reference", "restricted")
        ):
            can("policy")
        # Reinstating revoked consent requires a new, documented version.
        rows = db(
            "UPDATE asset SET rights=%s,version=version+1 WHERE b=%s AND id=%s AND version=%s AND rights->>'consent'='true' RETURNING version",
            pack(d["rights"]),
            b,
            id,
            d["version"],
        )
        if not rows:
            raise Conflict()
        return rows[0]
    if root == "assets" and op == "metadata":
        require(isinstance(d["tags"], str) and len(d["tags"]) <= 300)
        return one(
            "UPDATE asset SET tags=%s,version=version+1 WHERE b=%s AND id=%s AND version=%s RETURNING version",
            d["tags"],
            b,
            id,
            d["version"],
        )
    if root == "assets" and op == "revoke":
        from .governance import withdraw
        from .records import Records

        return withdraw(Records(t, b, user, m, brand, actions), id)
    if route == "projects":
        require(type(d["stream"]) is int and d["name"].strip() and 0 <= d["stream"] < 8)
        return one(
            "INSERT INTO project(t,b,name,stream) VALUES(%s,%s,%s,%s) RETURNING id",
            t,
            b,
            d["name"][:120],
            d["stream"],
        )
    if root == "projects":
        p = one("SELECT * FROM project WHERE b=%s AND id=%s FOR UPDATE", b, id)
        if p["head"] != d["base"]:
            raise Conflict()
        if op == "details":
            require(
                isinstance(d["name"], str)
                and d["name"].strip()
                and type(d["stream"]) is int
                and 0 <= d["stream"] <= 7
            )
            if d["version"] != p["version"]:
                raise Conflict()
            return one(
                "UPDATE project SET name=%s,stream=%s,updated=now(),version=version+1 WHERE b=%s AND id=%s RETURNING id,version",
                d["name"][:120],
                d["stream"],
                b,
                id,
            )
        if op == "revisions":
            scene = d["scene"]
            h = digest(
                [scene, validate_scene(t, b, scene), brand["active"], id, p["version"]]
            )
            row = one(
                "INSERT INTO revision(t,b,p,scene,digest,author,policy,version) VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id,digest",
                t,
                b,
                id,
                pack(scene),
                h,
                user,
                brand["active"],
                p["version"],
            )
            db(
                "UPDATE project SET head=%s,version=version+1,updated=now() WHERE b=%s AND id=%s",
                row["id"],
                b,
                id,
            )
            return row
        if op == "review":
            r = one(
                "SELECT r.*,a.hash,a.j FROM revision r JOIN job j ON j.r=r.id AND j.b=r.b AND j.t=r.t JOIN result a ON a.j=j.id AND a.b=j.b AND a.t=j.t WHERE r.b=%s AND r.id=%s AND r.policy IS NOT DISTINCT FROM %s",
                b,
                p["head"],
                brand["active"],
            )
            validate_scene(t, b, r["scene"])
            return one(
                "INSERT INTO review(t,b,r,digest,evidence,requested_by,evidence_job) VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                t,
                b,
                p["head"],
                r["digest"],
                "private draft PNG " + r["hash"],
                user,
                r["j"],
            )
    raise Http404()


@csrf_exempt
def bearer_api(request, resource):
    return api(request, "developer/" + resource)


urlpatterns = [
    path(
        "v1/developer/scim/v2/Users",
        csrf_exempt(lambda request: bearer_api(request, "scim/v2/Users")),
    ),
    path(
        "v1/developer/scim/v2/Users/<int:actor>",
        csrf_exempt(
            lambda request, actor: bearer_api(request, "scim/v2/Users/" + str(actor))
        ),
    ),
    path("v1/developer/<str:resource>", bearer_api),
    path("v1/paystack/callback", callback),
    path("v1/<path:route>", api),
    re_path(
        r"^(?P<file>app\.js|production\.js|layers\.js|operations\.js|control\.js|formats\.js|style\.css)$",
        web,
    ),
    re_path(r"^.*$", web),
]


def csrf_failure(request, reason=""):
    trace = uid()
    return JsonResponse(
        {"error": "Session validation failed. Reload and retry.", "traceId": trace},
        status=403,
        headers={"X-Correlation-ID": trace, "Cache-Control": "private, no-store"},
    )
