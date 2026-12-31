"""Tenant-wide contracts and double-entry usage. Lock the tenant before mutations."""

import secrets
from datetime import datetime, UTC, timedelta
from django.contrib.auth.hashers import make_password
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.core import mail
from django.conf import settings
from .core import db, one, require, check, sha, pack, uid, scope
from .delivery import instant
from .entitlements import CURRENCIES, product


def signup(d, verify=False):
    if verify:
        from django.db import transaction, IntegrityError

        token = sha(d["token"].encode())
        try:
            with transaction.atomic():
                t = one("SELECT activate_company(%s) id", token)["id"]
        except IntegrityError:
            return one(
                "UPDATE signup SET retry=coalesce(retry,gen_random_uuid()) WHERE token=%s AND expires>now() RETURNING retry,false AS verified",
                token,
            )
        require(t, "Invalid or expired verification")
        return dict(verified=True)
    email = d["email"].strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        raise ValueError("Invalid email")
    require(
        len(email) <= 150
        and 12 <= len(d["password"]) <= 128
        and d["organization"].strip()
        and d["brand"].strip()
    )
    require(
        d["organization"].strip().casefold()
        not in {"private studio", "orbit", "blank"},
        "Reserved organization",
    )
    token = secrets.token_urlsafe(32)
    require(
        not db("SELECT id FROM auth_user WHERE username=%s", email),
        "Already registered",
    )
    db(
        """INSERT INTO signup(email,token,password,organization,brand,expires) VALUES(%s,%s,%s,%s,%s,now()+interval '1 hour')
    ON CONFLICT(email) DO UPDATE SET retry=NULL,token=excluded.token,password=excluded.password,organization=excluded.organization,brand=excluded.brand,expires=excluded.expires WHERE signup.expires<=now()""",
        email,
        sha(token.encode()),
        make_password(d["password"]),
        d["organization"],
        d["brand"],
    )
    if db("SELECT email FROM signup WHERE token=%s", sha(token.encode())):
        mail.send_mail(
            "Local verification",
            token,
            "studio@example.invalid",
            [email],
            connection=mail.get_connection(
                "django.core.mail.backends.locmem.EmailBackend"
                if settings.DATABASES["default"]["NAME"].startswith("test_")
                else "django.core.mail.backends.filebased.EmailBackend",
                file_path=settings.BASE / ".local" / "mail",
            ),
        )
    return dict(pending=True)


def events(s, kind):
    return db(
        "SELECT seq,ref,data,created,b FROM journal WHERE t=%s AND kind=%s ORDER BY seq DESC",
        s.t,
        kind,
    )


def append(s, kind, ref, data):
    return one(
        "INSERT INTO journal(t,b,actor,kind,ref,data) VALUES(%s,%s,%s,%s,%s,%s) RETURNING seq",
        s.t,
        s.b,
        s.user,
        kind,
        ref,
        pack(data),
    )


def lifecycle(s):
    rows = events(s, "lifecycle")
    if not rows:
        return "active"
    x = rows[0]["data"]
    return (
        "restricted"
        if x.get("until") and instant(x["until"]) <= datetime.now(UTC)
        else x["state"]
    )


def contract(s):
    now = datetime.now(UTC)
    for row in events(s, "plan"):
        x = row["data"]
        if instant(x["from"]) <= now:
            return x | dict(version=row["seq"], expired=instant(x["to"]) <= now)
    return product("internal" if s.private else "trial", 1) | dict(
        version=0, expired=False
    )


def balance(s):
    plan = contract(s)
    available = plan["credits"]
    held = spent = cost = 0
    for row in events(s, "usage"):
        x = row["data"]
        if x["version"] != plan["version"]:
            continue
        held += x["held"]
        spent += x["price"]
        cost += x["cost"]
        available += x["available"]
    return dict(
        available=available,
        held=held,
        spent=spent,
        cost=cost,
        margin=spent - cost,
        allowance=plan["credits"],
        currency=plan["currency"],
        alert=available <= plan["credits"] // 5,
    )


def gate(s, capability, held=False):
    from .governance import policy

    check(policy(s)["region"] == "local")
    plan = contract(s)
    check(
        lifecycle(s) in ("active", "grace")
        and not plan["expired"]
        and capability in plan["capabilities"]
    )
    if not held and not s.private and plan.get("prepaid"):
        check(balance(s)["available"] > 0)


def seats(s, extra=1):
    plan = contract(s)
    check(lifecycle(s) in ("active", "grace") and not plan["expired"])
    used = one(
        "SELECT (SELECT count(*) FROM membership WHERE role!='revoked')+(SELECT count(*) FROM invite WHERE NOT used AND NOT canceled AND expires>now()) n"
    )["n"]
    require(
        plan["seats"] is None or used + extra <= plan["seats"], "Seat limit reached"
    )


def amount(n):
    require(type(n) is int and 0 <= n <= 10**12, "Use nonnegative minor units")
    return n


def meter(s, d, internal=False):
    op = d["op"]
    ref = d["job"]
    require(isinstance(ref, str) and 0 < len(ref) <= 128)
    require(
        internal
        or not ref.startswith(
            ("provider/", "workflow/", "render/", "export/", "publish/")
        )
        or (op in ("capture", "release") and d.get("reason"))
    )
    entries = [r for r in events(s, "usage") if r["ref"] == ref]
    if entries:
        check(entries[0]["b"] == s.b)
        last = entries[0]["data"]
        if (
            ref.startswith(("provider/", "workflow/", "render/", "export/", "publish/"))
            and not internal
        ):
            require(last["event"] == "review" or last["request"] == d)
        if last["event"] == "review" and last["request"] == d:
            return dict(seq=entries[0]["seq"], event="review")
        if last["event"] == op:
            require(last["request"] == d, "Conflicting replay")
            return dict(seq=entries[0]["seq"])
    if op == "reserve":
        capability = d.get("capability", "generate") if internal else "generate"
        gate(s, capability)
        require(not entries and d["model"].strip())
        if not internal or d["project"]:
            one("SELECT id FROM project WHERE b=%s AND id=%s", s.b, d["project"])
        plan = contract(s)
        n = amount(d["maximum"])
        require(
            n > 0
            and (
                s.private
                or (internal and not plan["prepaid"] and not d.get("rate"))
                or n <= balance(s)["available"]
            ),
            "Insufficient credits",
        )
        blocked = (
            0
            if s.private or (internal and not plan["prepaid"] and not d.get("rate"))
            else n
        )
        x = dict(
            project=d["project"],
            job=ref,
            model=d["model"],
            currency=plan["currency"],
            version=plan["version"],
            maximum=n,
            blocked=blocked,
            capability=capability,
            rate=d.get("rate", 0),
            expires=(datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        )
        available, held, price, cost = -blocked, blocked, 0, 0
    else:
        require(entries, "Reservation required")
        x = entries[-1]["data"]
        n = x["maximum"]
        blocked = x.get("blocked", n)
        if (
            op == "capture"
            and last["event"] == "reserve"
            and instant(x["expires"]) <= datetime.now(UTC)
        ):
            op = "review"
        require(
            last["event"] in ("reserve", "review")
            or (op == "adjust" and last["event"] == "capture"),
            "Already reconciled",
        )
        if op == "adjust":
            credit = amount(d["credit"])
            require(credit <= last["price"] and d["reason"].strip())
            available, held, price, cost = credit, 0, -credit, 0
        elif op == "release":
            require(last["event"] == "reserve" or d.get("reason"))
            available, held, price, cost = blocked, -blocked, 0, 0
        else:
            require(op in ("capture", "review"))
            cost = amount(d.get("cost", 0))
            price = amount(d.get("price", 0))
            if (
                op == "review"
                or price > blocked
                or (cost > n and not (last["event"] == "review" and d.get("reason")))
            ):
                require(last["event"] == "reserve", "Review required")
                op = "review"
                available = held = price = cost = 0
            else:
                require("cost" in d and "price" in d)
                available, held = blocked - price, -blocked
    require(available + held + price == 0)
    return append(
        s,
        "usage",
        ref,
        x
        | dict(
            event=op,
            request=d,
            available=available,
            held=held,
            price=price,
            cost=cost,
            margin=price - cost,
        ),
    ) | dict(event=op)


def manage(s, d):
    op = d["op"]
    if op in ("reserve", "release", "capture", "adjust", "reviewCharge"):
        s.allow("billing")
        require(
            set(d)
            <= set("op project job model maximum cost price reason credit".split())
        )
        return meter(s, d if op != "reviewCharge" else d | dict(op="review"))
    check(
        (s.role == "owner" or (s.role == "platform" and op == "plan")) and not s.private
    )
    if op == "setupBrand":
        from .onboarding import configure

        return configure(s, d)
    if op == "brand":
        require(d["name"].strip())
        b = uid()
        scope(s.t, b)
        db("INSERT INTO brand(t,id,name) VALUES(%s,%s,%s)", s.t, b, d["name"])
        if d.get("sample"):
            from .onboarding import sample

            sample(s.t, b, s.user)
        scope(s.t, s.b)
        return dict(id=b)
    if op == "transfer":
        require(s.user != d["actor"])
        one(
            "UPDATE membership SET role='owner',version=version+1 WHERE actor=%s AND role NOT IN ('revoked','support','guest') AND limited IS NULL AND until_at IS NULL RETURNING actor",
            d["actor"],
        )
        db(
            "UPDATE membership SET role='admin',version=version+1 WHERE actor=%s",
            s.user,
        )
        return dict(owner=d["actor"])
    if op == "lifecycle":
        state = d["state"]
        require(
            state
            in (
                "active",
                "suspended",
                "restricted",
                "grace",
                "export requested",
                "closed",
            )
            and lifecycle(s) != "closed"
        )
        # Only an explicit suspension can be undone by its owner. Billing
        # restrictions and trial expiry must survive requests for an export.
        prior = lifecycle(s)
        transitions = {
            "active": {"suspended", "export requested", "closed"},
            "grace": {"export requested", "closed"},
            "suspended": {"active", "export requested", "closed"},
            "restricted": {"export requested", "closed"},
            "export requested": {"closed", "active"},
        }
        require(state in transitions.get(prior, set()), "Invalid workspace transition")
        if state == "active":
            # Resuming a suspension/export restores the most recent commercial
            # state, including its original deadline and payment restrictions.
            previous = next(
                (
                    r["data"]
                    for r in events(s, "lifecycle")
                    if r["data"]["state"] in ("active", "grace", "restricted")
                ),
                dict(state="active"),
            )
            billing = events(s, "deferredAccess")
            if billing and billing[0]["seq"] > max(
                (
                    r["seq"]
                    for r in events(s, "lifecycle")
                    if r["data"]["state"] in ("active", "grace", "restricted")
                ),
                default=0,
            ):
                previous = billing[0]["data"]
            return append(s, "lifecycle", "resume", previous)
        return append(s, "lifecycle", state, dict(state=state))
    if op in ("plan", "previewPlan"):
        base = {}
        if d.get("product"):
            require(d["product"] in ("team", "enterprise"))
            base = product(d["product"], d["catalogVersion"])
            d = d | base
        x = {
            k: d[k]
            for k in (
                "name",
                "from",
                "to",
                "capabilities",
                "currency",
                "seats",
                "credits",
                "prepaid",
                "subscription",
                "enterprise",
            )
        }
        require(
            x["currency"] in CURRENCIES
            and x["name"].strip()
            and type(x["enterprise"]) is bool
            and type(x["prepaid"]) is bool
            and isinstance(x["capabilities"], list)
            and amount(x["seats"])
            and set(x["capabilities"]) <= set(["generate", "render", "publish"])
        )
        amount(x["credits"])
        for field in ("limits", "rates"):
            values = d.get(field, {})
            require(isinstance(values, dict) and set(values) <= set(x["capabilities"]))
            for v in values.values():
                amount(v)
            x[field] = values
        x.update(
            product=base.get("product", "custom"),
            catalogVersion=base.get("catalogVersion", 1),
        )
        start, end = instant(x["from"]), instant(x["to"])
        require(start < end and end > datetime.now(UTC))
        fee = amount(x["subscription"])
        remaining = min(end - start, end - datetime.now(UTC))
        x.update(
            illustrative=True,
            decimals=CURRENCIES[x["currency"]],
            proration=(fee * (remaining // timedelta(seconds=1)))
            // max(1, (end - start) // timedelta(seconds=1)),
        )
        if op == "previewPlan":
            return x
        require(
            not events(s, "plan")
            or start >= instant(events(s, "plan")[0]["data"]["from"]),
            "Earlier term would mask a scheduled contract",
        )
        if instant(x["from"]) <= datetime.now(UTC):
            # Release obsolete local work, but retain accepted unknown usage
            # for reconciliation against the old contract.
            for row in s.items("request"):
                request = row["data"]
                if request.get("reservation") and request["state"] == "queued":
                    from .entitlements import scope_hold

                    hold = scope_hold(s, request["reservation"])
                    if hold and hold["event"] == "reserve":
                        meter(
                            s,
                            dict(
                                op="release",
                                job=request["reservation"],
                                reason="Contract replaced",
                            ),
                            internal=True,
                        )
                        s.save(
                            "request",
                            request | dict(state="canceled", error="Contract replaced"),
                            row["id"],
                            row["version"],
                        )
        return append(s, "plan", uid(), x)
    from .payments import finance

    return finance(s, d)


def expire_one():
    """Abandoned local holds release, uncertain provider outcomes stay held."""
    from django.db import transaction
    from .core import identify
    from .records import Records

    with transaction.atomic():
        rows = db("SELECT * FROM expired_hold()")
        if not rows:
            return False
        t, b, actor, job = rows[0].values()
        db("SELECT pg_advisory_xact_lock(hashtext(%s))", t)
        identify(actor)
        scope(t, b)
        s = Records(t, b, actor, dict(private=False), dict(active=None), [])
        last = next(r for r in events(s, "usage") if r["ref"] == job)
        if last["data"]["event"] != "reserve":
            return False
        uncertain = job.startswith("provider/") and any(
            r["data"].get("reservation") == job and r["data"]["state"] == "unknown"
            for r in s.items("request")
        )
        return meter(
            s,
            dict(
                op="review" if uncertain else "release", job=job, reason="Hold expired"
            ),
            internal=True,
        )
