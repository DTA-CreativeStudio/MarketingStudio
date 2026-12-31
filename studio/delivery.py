"""Immutable publication revisions and a transactional, local-only transport."""

from datetime import datetime, UTC
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from django.db import transaction
from django.http import Http404
from django.core.exceptions import PermissionDenied
from .core import db, one, check, require, digest, validate_scene, access, sha
from .records import Records


def instant(value):
    dt = datetime.fromisoformat(value)
    require(dt.tzinfo, "Include an offset")
    return dt.astimezone(UTC)


def schedule_time(value, zone):
    try:
        z = ZoneInfo(zone)
    except ZoneInfoNotFoundError:
        raise ValueError("Unknown zone")
    dt = datetime.fromisoformat(value)
    wall = dt.replace(tzinfo=None)
    candidates = {wall.replace(tzinfo=z, fold=f).astimezone(UTC) for f in (0, 1)}
    valid = [
        x
        for x in candidates
        if x.astimezone(z).replace(tzinfo=None) == wall
        and (not dt.tzinfo or x == dt.astimezone(UTC))
    ]
    require(len(valid) == 1, "Ambiguous or nonexistent time. Supply a valid offset.")
    return valid[0].isoformat()


def artifact(s, job):
    from .exports import sources
    from .rendering import inspect

    shared = db("SELECT * FROM submitted_proof(%s)", job)
    if shared:
        e = shared[0]
        row = s.get("draft", e["source"])
        x = row["data"]
        require(row["version"] == e["version"], "Draft superseded")
        require(
            x["qa"]["deterministic"] == "clear" and sha(e["artifact"]) == e["checksum"],
            "Proof needs preflight",
        )
        for item in sources(s, row):
            inspect(s, item)
        return dict(
            revision=row["id"],
            version=row["version"],
            author=row["actor"],
            content=x["digest"],
            policy=s.active,
            rights=x["lineage"]["hashes"],
            proof=e["checksum"],
            theme=x["source"].get("theme"),
            format=e["fmt"],
        ), e["artifact"]
    r = one(
        """SELECT r.*,p.head,j.kind,a.hash,a.bytes FROM job j JOIN revision r ON r.id=j.r AND r.b=j.b AND r.t=j.t
    JOIN project p ON p.id=r.p AND p.b=j.b AND p.t=j.t JOIN result a ON a.j=j.id AND a.b=j.b AND a.t=j.t
    WHERE j.id=%s AND j.b=%s AND j.state='succeeded' AND j.kind='render' FOR SHARE OF p""",
        job,
        s.b,
    )
    require(r["head"] == r["id"], "Content superseded")
    require(r["policy"] == s.active, "Brand policy changed")
    try:
        rights = validate_scene(s.t, s.b, r["scene"])
    except PermissionDenied:
        raise ValueError("License expired or consent revoked")
    require(sha(r["bytes"]) == r["hash"], "Proof hash mismatch")
    return dict(
        revision=r["id"],
        project=r["p"],
        author=r["author"],
        content=r["digest"],
        policy=s.active,
        rights=rights,
        proof=r["hash"],
        theme=r["scene"].get("background"),
        format="png",
    ), r["bytes"]


def reviewer(s, actor, author):
    m = one(
        "SELECT role,limited,until_at,version FROM membership WHERE t=%s AND actor=%s FOR SHARE",
        s.t,
        actor,
    )
    require(
        m["role"] in ("owner", "admin", "reviewer")
        and m["limited"] in (None, s.b)
        and (not m["until_at"] or m["until_at"] > datetime.now(UTC)),
        "Reviewer authority expired or revoked",
    )
    require(
        not s.dual
        or actor != author
        or (s.private and m["role"] == "owner" and not m["limited"]),
        "Author cannot approve",
    )
    return m["version"]


def proof(s, x):
    binding, body = artifact(s, x["job"])
    sealed = {
        k: x[k]
        for k in (
            "channel",
            "account",
            "caption",
            "job",
            "due",
            "binding",
            "steps",
            "dual",
            "brand",
            "flow",
            "after",
            "sequence",
            "evidence",
            "settings",
            "purpose",
        )
        if k in x
    }
    require(
        digest(sealed) == x["seal"] and all(v["seal"] == x["seal"] for v in x["votes"]),
        "Approval evidence changed. Request a new review.",
    )
    from .intelligence import inspect_claim

    for ref in x.get("evidence", []):
        claim = s.get("claim", ref["id"])
        require(
            claim["version"] == ref["version"]
            and inspect_claim(s, claim["data"])["clear"],
            "Claim evidence changed or expired",
        )
    if "version" in binding:
        judgment = next(
            (
                j["data"]
                for j in s.items("adjudication")
                if j["data"].get("source") == binding["revision"]
                and j["data"].get("version") == binding["version"]
            ),
            None,
        )
        require(
            not judgment or judgment["decision"] == "reviewed",
            "Proof disputed or revision requested",
        )
    require(
        binding == x["binding"]
        and s.dual == x["dual"]
        and x["brand"] == s.brand_version,
        "Brand or review rules changed",
    )
    for vote in x["votes"]:
        if vote["actor"] != vote["seat"]:
            reviewer(s, vote["seat"], binding["author"])
            require(instant(vote["until"]) > datetime.now(UTC), "Delegation expired")
        require(
            vote["version"] == reviewer(s, vote["actor"], binding["author"]),
            "Reviewer membership changed",
        )
    return body


def write(s, row, x):
    if x["state"] == "confirmed" and not x.get("receiptId"):
        x["receiptId"] = s.save(
            "deliveryReceipt",
            dict(
                publication=row["id"],
                proof=x["binding"]["proof"],
                destination=x["account"],
                channel=x["channel"],
                sequence=x.get("sequence"),
                receipt=x["receipt"],
                simulated=True,
            ),
        )["id"]
    return s.save("publication", x, row["id"], row["version"]) | dict(state=x["state"])


def action(s, d):
    from .channels import channels, account, lookup

    op = d["op"]
    now = datetime.now(UTC)
    if op in ("connect", "refresh", "disconnect"):
        check(s.role == "owner" and not s.private)
        return account(s, d)
    if op == "reviewFlow":
        s.allow("manage")
        require(d["name"].strip() and isinstance(d["steps"], list) and d["steps"])
        for step in d["steps"]:
            require(step.get("channel") in (None, *channels) and step["reviewers"])
            for actor in step["reviewers"]:
                reviewer(s, actor, None)
        return s.save(
            "reviewFlow",
            dict(title=d["name"], steps=d["steps"]),
            d.get("id"),
            d.get("base"),
        )
    if op == "review":
        s.allow("edit")
        binding, _ = artifact(s, d["job"])
        require(
            d["channel"] in channels
            and d["account"].strip()
            and d["caption"].strip()
            and instant(d["due"]) > now
        )
        steps = []
        template = None
        if d.get("flow"):
            flow = s.get("reviewFlow", d["flow"])
            require(
                flow["version"] == d["flowVersion"],
                "Workflow changed. Reload assignments.",
            )
            template = dict(id=flow["id"], version=flow["version"])
            d["steps"] = flow["data"]["steps"]
        for step in d["steps"]:
            if step.get("channel", d["channel"]) != d["channel"]:
                continue
            group = step["reviewers"]
            require(isinstance(group, list) and group and len(group) == len(set(group)))
            for actor in group:
                reviewer(s, actor, binding["author"])
            steps.append(group)
        require(steps, "No applicable review step")
        require(
            isinstance(d["account"], str)
            and len(d["account"]) <= 256
            and len(d["caption"]) <= 10000
        )
        x = {k: d[k] for k in ("channel", "account", "caption", "job", "due")}
        x["job"] = str(UUID(x["job"]))
        if s.private:
            check(s.role == "owner" and not s.limited)
            require(steps == [[s.user]], "Private rehearsal needs final owner review")
        parent = d.get("after") or None
        sequence = 1
        if parent:
            prior = s.get("publication", parent)
            parent = prior["id"]
            previous = prior["data"]
            require(
                previous["channel"] == x["channel"]
                and previous["account"] == x["account"]
                and previous["state"]
                not in ("revoked", "rejected", "changes requested", "canceled"),
                "Select a valid previous post for this account",
            )
            sequence = (
                previous["sequence"] + 1
                if isinstance(previous.get("sequence"), int)
                else 2
            )
        evidence = []
        for id in d.get("claims", []):
            claim = s.get("claim", id)
            from .intelligence import inspect_claim

            require(inspect_claim(s, claim["data"])["clear"], "Resolve claim evidence")
            evidence.append(dict(id=claim["id"], version=claim["version"]))
        x.update(
            after=parent,
            sequence=sequence,
            evidence=evidence,
            settings=dict(format=binding["format"], theme=binding["theme"]),
            purpose="internal simulation" if s.private else "local delivery",
        )
        x.update(
            binding=binding,
            steps=steps,
            dual=s.dual,
            brand=s.brand_version,
            flow=template,
        )
        x.update(
            seal=digest(x), state="draft", votes=[], stage=0, delegates={}, comments=[]
        )
        row = s.save("publication", x)
        return write(s, row, x | dict(state="in review"))
    row = s.get("publication", d["id"])
    x = row["data"]
    state = x["state"]
    if op == "comment":
        s.allow("read")
        require(
            d["anchor"] in ("slide", "layer", "timecode")
            and str(d["position"]).strip()
            and d["text"].strip()
        )
        x["comments"].append(
            dict(
                actor=s.user,
                anchor=d["anchor"],
                position=d["position"],
                text=d["text"],
                at=now,
            )
        )
    elif op in ("delegate", "decide"):
        s.allow("review")
        if s.private:
            check(
                s.role == "owner"
                and not s.limited
                and op == "decide"
                and x["steps"] == [[s.user]]
            )
        require(state == "in review", "Review closed")
        group = x["steps"][x["stage"]]
        seat = d.get("for", s.user)
        require(
            seat in group
            and not any(
                v["seat"] == seat and v["stage"] == x["stage"] for v in x["votes"]
            ),
            "Not assigned or already decided",
        )
        proof(s, x)
        author = x["binding"]["author"]
        if op == "delegate":
            check(seat == s.user)
            reviewer(s, d["actor"], author)
            require(instant(d["until"]) > now and d["actor"] not in group)
            x["delegates"][str(seat)] = dict(actor=d["actor"], until=d["until"])
        else:
            if seat != s.user:
                delegation = x["delegates"].get(str(seat), {})
                require(
                    delegation.get("actor") == s.user
                    and instant(delegation["until"]) > now,
                    "Delegation expired",
                )
                reviewer(s, seat, author)
            decision = d["decision"]
            require(decision in ("approve", "reject", "changes"))
            if (
                s.private
                and decision == "approve"
                and x["stage"] == len(x["steps"]) - 1
            ):
                check(
                    s.role == "owner"
                    and seat == s.user
                    and x.get("purpose") == "internal simulation"
                )
            votes = [v for v in x["votes"] if v["stage"] == x["stage"]]
            require(all(v["actor"] != s.user for v in votes), "One vote per reviewer")
            x["votes"].append(
                dict(
                    actor=s.user,
                    seat=seat,
                    until=x["delegates"].get(str(seat), {}).get("until"),
                    version=reviewer(s, s.user, author),
                    decision=decision,
                    stage=x["stage"],
                    at=now,
                    seal=x["seal"],
                )
            )
            if decision != "approve":
                x["state"] = "rejected" if decision == "reject" else "changes requested"
            elif len(votes) + 1 == len(group):
                x["stage"] += 1
                x["delegates"] = {}
                if x["stage"] == len(x["steps"]):
                    x["state"] = "approved"
    elif op == "revoke":
        s.allow("review")
        require(state in ("approved", "queued", "in review", "failed"))
        x["state"] = "revoked"
    else:
        check(
            s.role in ("owner", "publisher")
            and (
                not s.private
                or (s.role == "owner" and x.get("purpose") == "internal simulation")
            )
        )
        if op == "cancel":
            require(state in ("queued", "failed", "approved"), "Already dispatched")
            x["state"] = "canceled"
        elif op == "reconcile":
            require(state == "unknown", "Only unknown outcomes need reconciliation")
            if x["manual"]:
                require(d["evidence"].strip(), "Handoff evidence required")
                x["receipt"] = d["evidence"]
            else:
                x["receipt"] = channels[x["channel"]].poll(s, row["id"])
                require(x["receipt"], "No provider receipt yet. Reconcile again.")
            if x.get("reservation"):
                from .commerce import meter
                from .entitlements import scope_hold

                hold = scope_hold(s, x["reservation"])
                if hold and hold["event"] == "review":
                    meter(
                        s,
                        dict(
                            op="capture",
                            job=x["reservation"],
                            price=hold["rate"],
                            cost=0,
                            reason="Receipt reconciled",
                        ),
                        internal=True,
                    )
            x["state"] = "confirmed"
        else:
            require(
                op == "schedule" and state in ("approved", "failed"),
                "Matching approval required",
            )
            require(
                all(
                    d.get(k, x[k]) == x[k]
                    for k in (
                        "account",
                        "caption",
                        "channel",
                        "job",
                        "binding",
                        "after",
                        "settings",
                        "purpose",
                        "evidence",
                    )
                ),
                "Destination or content changed",
            )
            body = proof(s, x)
            manual = d.get("manual", False)
            require(type(manual) is bool)
            if s.private:
                require(manual, "Private simulation is internal only")
            x.pop("error", None)
            if not manual:
                x.pop("grantId", None)
                channels[x["channel"]].validate(s, x, body)
                x["grantId"] = lookup(s, x)["data"]["identity"]
            x.update(
                at=schedule_time(d["at"], d["zone"]),
                zone=d["zone"],
                state="queued",
                sender=s.user,
                manual=manual,
                timeout=d.get("timeout", False),
                scheduledAt=now,
            )
    return write(s, row, x)


@transaction.atomic
def tick():
    from .channels import channels

    rows = db("SELECT * FROM next_publication()")
    if not rows:
        return False
    t, b, id, user = rows[0].values()
    db("SELECT pg_advisory_xact_lock(hashtext(%s))", t)
    from .core import scope, identify

    identify(user)
    scope(t, b)
    s = Records(t, b, user, dict(private=False), dict(active=None), [])
    row = s.get("publication", id)
    x = row["data"]
    if x["state"] == "in review" and not x.get("reminder"):
        return write(s, row, x | dict(reminder="Review overdue"))
    if x["state"] != "queued" or instant(x["at"]) > datetime.now(UTC):
        return False
    try:
        s = Records(t, b, user, *access(t, b, user))
        check(
            s.role in ("publisher", "owner")
            and (
                not s.private
                or (
                    s.role == "owner"
                    and x["manual"]
                    and x.get("purpose") == "internal simulation"
                )
            )
            and user == x["sender"]
        )
        from .commerce import gate

        gate(s, "publish")
        if (
            x.get("after")
            and s.get("publication", x["after"])["data"]["state"] != "confirmed"
        ):
            return False
        body = proof(s, x)
        if not x["manual"]:
            channels[x["channel"]].validate(s, x, body)
        from .entitlements import reserve, settle

        ref = f"publish/{id}/{row['version']}"
        reserve(s, ref, "publish", x["channel"], x["binding"].get("project"))
        x["reservation"] = ref
    except (PermissionDenied, Http404, ValueError) as e:
        return write(
            s, row, x | dict(state="failed", error=str(e) or "Authorization revoked")
        )
    row = write(s, row, x | dict(state="sending"))
    if x["manual"]:
        settle(s, ref, ambiguous=True)
        return write(s, row, x | dict(state="unknown"))
    try:
        receipt = channels[x["channel"]].send(s, id, x, body)
    except (TimeoutError, ConnectionError):
        settle(s, ref, ambiguous=True)
        return write(
            s,
            row,
            x
            | dict(
                state="unknown", error="Transport outcome unknown. Reconcile first."
            ),
        )
    except ValueError as exc:
        settle(s, ref, canceled=True)
        return write(s, row, x | dict(state="failed", error=str(exc)))
    settle(s, ref, ambiguous=x["timeout"])
    return write(
        s,
        row,
        x
        | (
            dict(state="unknown")
            if x["timeout"]
            else dict(state="confirmed", receipt=receipt)
        ),
    )
