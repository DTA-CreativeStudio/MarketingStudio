"""Federated access is opt-in and bound to preverified identities, never email alone."""

import os
import time
import secrets
import jwt
from django.contrib import auth
from django.core.exceptions import PermissionDenied
from .commerce import append, events, contract
from .core import db, one, require, check, digest, uid
from .platform import enabled, issue


def federation(req, d):
    if "id_token" not in d:
        req.session["challenge"] = secrets.token_urlsafe()
        return dict(nonce=req.session["challenge"])
    nonce = req.session.pop("challenge", None)
    check(
        nonce
        and all(
            os.getenv(k) for k in ("OIDC_ISSUER", "OIDC_AUDIENCE", "OIDC_PUBLIC_KEY")
        )
    )
    try:
        claims = jwt.decode(
            d["id_token"],
            os.environ["OIDC_PUBLIC_KEY"].replace("\\n", "\n"),
            algorithms=["RS256"],
            audience=os.environ["OIDC_AUDIENCE"],
            issuer=os.environ["OIDC_ISSUER"],
            options={
                "require": ["sub", "exp", "iat", "nonce", "amr"],
                "strict_aud": True,
            },
        )
    except (jwt.PyJWTError, ValueError, TypeError):
        raise PermissionDenied() from None
    check(
        claims["nonce"] == nonce
        and isinstance(claims["amr"], list)
        and "mfa" in claims["amr"]
        and time.time() - claims["iat"] < 300
    )
    db(
        "SELECT set_config('studio.subject',%s,true)",
        digest([claims["iss"], claims["sub"]]),
    )
    row = one(
        "SELECT t,actor FROM directory_entry WHERE subject=%s AND NOT disabled",
        digest([claims["iss"], claims["sub"]]),
    )
    user = auth.get_user_model().objects.filter(pk=row["actor"], is_active=True).first()
    check(
        user
        and not user.is_staff
        and claims.get("email_verified") is True
        and user.email
        and user.email.casefold() == claims.get("email", "").casefold()
    )
    auth.login(req, user)
    req.session.pop("scope", None)
    req.session["federated"] = [row["t"], claims["iat"], claims["exp"]]
    return dict(user=user.username)


def policy(s):
    entries = events(s, "governance")
    return entries[0]["data"] if entries else dict(region="local", mfa=False)


def enforce(s, session):
    p = policy(s)
    if p["mfa"]:
        t, start, end = session.get("federated", [None, 0, 0])
        check(t == s.t and time.time() < min(end, start + p["seconds"]))


def govern(s, d):
    op = d["op"]
    if op == "audit":
        return dict(
            events=db(
                "SELECT actor,action,created,trace FROM audit WHERE b=%s ORDER BY created",
                s.b,
            )
        )
    if op in ("identity", "policy", "deprovision", "directoryKey"):
        check(contract(s).get("enterprise") and os.getenv("OIDC_ISSUER"))
        if op == "directoryKey":
            check(os.getenv("STUDIO_SCIM") == "1")
            return issue(
                s,
                "directory",
                s.user,
                dict(
                    scopes=["deactivate", "manage"]
                    if d.get("manage") is True
                    else ["deactivate"]
                ),
            )
        if op == "identity":
            domain = os.getenv("VERIFIED_DOMAIN")
            # Domain ownership is verified out of band by the deployment operator.
            check(domain and d["subject"].strip())
            check(
                one(
                    "SELECT verified_member(%s,%s) AS valid", d["actor"], domain.lower()
                )["valid"]
            )
            return one(
                "INSERT INTO directory_entry VALUES(%s,%s,%s) RETURNING actor",
                s.t,
                d["actor"],
                digest([os.environ["OIDC_ISSUER"], d["subject"]]),
            )
        if op == "deprovision":
            from .api import expire

            db(
                "UPDATE directory_entry SET disabled=true WHERE t=%s AND actor=%s",
                s.t,
                d["actor"],
            )
            expire(d["actor"], s.t)
            return one(
                """UPDATE membership SET role='revoked',version=version+1 WHERE t=%s AND actor=%s AND role!='owner' RETURNING actor""",
                s.t,
                d["actor"],
            )
        require(
            type(d["mfa"]) is bool
            and 300 <= d["seconds"] <= 3600
            and d["region"] in ("local", "eu", "us")
        )
        if d["mfa"]:
            one(
                "SELECT actor FROM directory_entry WHERE t=%s AND actor=%s", s.t, s.user
            )
        return append(
            s,
            "governance",
            uid(),
            dict(mfa=d["mfa"], seconds=d["seconds"], region=d["region"]),
        )
    if op in ("hold", "retain", "delete"):
        asset = one(
            "SELECT id,created FROM asset WHERE t=%s AND b=%s AND id=%s FOR UPDATE",
            s.t,
            s.b,
            d["asset"],
        )
        ref = asset["id"]
        if op == "hold":
            require(type(d["active"]) is bool)
            return append(s, "hold", ref, dict(active=d["active"]))
        if op == "retain":
            require(type(d["days"]) is int and 1 <= d["days"] <= 3650)
            return append(s, "retain", ref, dict(days=d["days"]))

        def last(kind):
            return next(
                (
                    r["data"]
                    for r in events(s, kind)
                    if r["b"] == s.b and r["ref"] == ref
                ),
                {},
            )

        check(not last("hold").get("active") and last("retain"))
        return one(
            """DELETE FROM asset WHERE t=%s AND b=%s AND id=%s AND created+%s*interval '1 day'<=now()
          AND rights->>'consent'='false' RETURNING id""",
            s.t,
            s.b,
            ref,
            last("retain")["days"],
        )
    if op == "issue":
        check(enabled(s) and not s.private)
        scopes = d["scopes"]
        require(
            isinstance(scopes, list)
            and scopes
            and set(scopes) <= set("campaigns assets renders approvals metrics".split())
        )
        return issue(s, "service", s.user, dict(scopes=scopes))
    from .hybrid import manage

    return manage(s, d)


def directory(s, key, req, path, d, trace):
    """SCIM Users. Reactivation can only restore an externally managed guest."""
    from django.core.validators import validate_email
    from django.core.exceptions import ValidationError
    from .commerce import seats
    from .core import audit

    check(
        os.getenv("STUDIO_SCIM") == "1"
        and contract(s).get("enterprise")
        and os.getenv("OIDC_ISSUER")
    )
    root = "scim/v2/Users"
    check(path == root or path.startswith(root + "/"))
    manage = "manage" in key["data"]["scopes"]

    def resource(row):
        return dict(
            schemas=["urn:ietf:params:scim:schemas:core:2.0:User"],
            id=str(row["actor"]),
            active=not row["disabled"] and row["role"] != "revoked",
        )

    query = """SELECT e.actor,e.disabled,e.managed,m.role FROM directory_entry e JOIN membership m USING(t,actor) WHERE e.t=%s"""
    if req.method == "GET":
        check(manage)
        if path != root:
            return resource(
                one(query + " AND e.actor=%s", s.t, int(path.split("/")[-1]))
            )
        start = int(req.GET.get("startIndex", 1))
        size = int(req.GET.get("count", 50))
        require(start >= 1 and 0 <= size <= 100)
        rows = db(query + " ORDER BY e.actor LIMIT %s OFFSET %s", s.t, size, start - 1)
        return dict(
            schemas=["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
            Resources=list(map(resource, rows)),
            startIndex=start,
            itemsPerPage=len(rows),
            totalResults=one("SELECT count(*) n FROM directory_entry WHERE t=%s", s.t)[
                "n"
            ],
        )
    if req.method == "POST":
        check(manage and path == root)
        email = d["userName"].strip().lower()
        try:
            validate_email(email)
        except ValidationError:
            raise ValueError("Invalid address")
        check(email.split("@")[-1] == os.getenv("VERIFIED_DOMAIN", "").lower())
        require(
            len(email) <= 150
            and d["externalId"].strip()
            and d.get("active", True) is True
        )
        seats(s)
        actor = one(
            "SELECT directory_create(%s,%s) actor",
            email,
            digest([os.environ["OIDC_ISSUER"], d["externalId"]]),
        )["actor"]
        check(actor)
        action = "create"
    else:
        check(path != root and req.method in ("PATCH", "DELETE"))
        actor = int(path.split("/")[-1])
        current = one(query + " AND e.actor=%s FOR UPDATE OF e", s.t, actor)
        active = False
        if req.method == "PATCH":
            active = d["Operations"][0]["value"]
            require(
                type(active) is bool
                and d["Operations"] == [dict(op="replace", path="active", value=active)]
            )
        if active:
            check(manage and current["managed"])
            if current["disabled"]:
                check(current["role"] == "revoked")
                seats(s)
                db(
                    "UPDATE membership SET role='guest',version=version+1 WHERE t=%s AND actor=%s",
                    s.t,
                    actor,
                )
                db(
                    "UPDATE directory_entry SET disabled=false WHERE t=%s AND actor=%s",
                    s.t,
                    actor,
                )
            action = "reactivate"
        else:
            if not current["disabled"] or current["role"] != "revoked":
                govern(s, dict(op="deprovision", actor=actor))
            action = "deactivate"
    audit(s.t, s.b, s.user, "directory/" + action, actor, "directory", trace)
    return resource(one(query + " AND e.actor=%s", s.t, actor))


def withdraw(s, asset):
    """Fence pending transfers and invalidate linked measurements in the same commit."""
    from django.db import transaction
    from django.conf import settings
    from .storage import drain_previews

    rows = db(
        """WITH RECURSIVE tree(id) AS (
      SELECT id FROM asset WHERE b=%s AND id=%s UNION
      SELECT a.id FROM asset a JOIN tree x ON a.parent=x.id WHERE a.b=%s)
      UPDATE asset a SET rights=jsonb_set(rights,'{consent}','false'),version=version+1
      FROM tree WHERE a.b=%s AND a.id=tree.id RETURNING a.t,a.b,a.id,a.hash""",
        s.b,
        asset,
        s.b,
        s.b,
    )
    if not rows:
        from django.http import Http404

        raise Http404()
    ids = [x["id"] for x in rows]
    db(
        """UPDATE relay SET state='revoked',updated=now() WHERE b=%s AND kind IN ('preview','render') AND data->>'asset'=ANY(%s)""",
        s.b,
        ids,
    )
    for r in s.items("metric"):
        if r["data"].get("asset") in ids:
            s.save(
                "metric",
                dict(deleted=True, key=r["data"]["key"]),
                r["id"],
                r["version"],
            )
    if settings.ENV.get("PREVIEW_STORE") == "s3":
        for row in rows:
            if not row["hash"]:
                continue
            # Preserve the cache key even if the last blob reference is deleted.
            db(
                """INSERT INTO preview_purge(t,b,hash,preview_hash)
                SELECT t,%s,hash,preview_hash FROM blob WHERE t=%s AND hash=%s
                ON CONFLICT DO NOTHING""",
                s.b,
                s.t,
                row["hash"],
            )
        transaction.on_commit(lambda: drain_previews(s.t, s.b), robust=True)
    return dict(id=asset)
