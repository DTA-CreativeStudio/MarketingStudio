from base64 import b64encode
from . import commerce, delivery, outcomes
from .core import check, require, db
from .channels import channels
from .payments import totals


def handle_operations(s, d, post, q):
    state = commerce.lifecycle(s)
    if not post:
        from .entitlements import catalog, export_data

        result = dict(state=state, plan=commerce.contract(s), catalog=catalog(s))
        if "billing" in s.actions and not s.limited:
            usage = [
                r["data"] | dict(created=r["created"])
                for r in commerce.events(s, "usage")
                if r["b"] == s.b
            ]
            result.update(
                subscriptions=[
                    r for r in commerce.events(s, "subscription") if r["b"] == s.b
                ],
                exceptions=[
                    r
                    for r in commerce.events(s, "exception")
                    if r["b"] == s.b
                    and not any(
                        a["ref"] == str(r["seq"])
                        for a in commerce.events(s, "resolution")
                    )
                ],
                finance=totals(s),
                balance=commerce.balance(s),
                usage=usage,
                invoices=[r for r in commerce.events(s, "invoice") if r["b"] == s.b],
                usageCSV=outcomes.export(
                    usage,
                    "created project job model currency event maximum held price cost margin".split(),
                ),
            )
        if s.private and s.role == "owner":
            result["pilots"] = [
                r for r in s.items("rehearsal") if r["data"]["owner"] == s.user
            ]
        if s.role == "owner" and not s.private:
            result["guide"] = (
                s.items("brandGuide") if state in ("active", "grace") else []
            )
            result["transitions"] = {
                "active": ["suspended", "export requested"],
                "suspended": ["active", "export requested"],
                "restricted": ["export requested"],
                "grace": ["export requested"],
                "export requested": ["active"],
            }.get(state, [])
        if state not in ("active", "grace"):
            if s.role == "owner" and state == "export requested":
                result["export"] = export_data(s)
            return result
        if s.role in ("owner", "admin", "analyst", "strategist"):
            stats = outcomes.summary(s, q)
            result.update(
                metrics=stats,
                csv=outcomes.export(
                    [dict(period=k, **stats[k]) for k in ("current", "previous")],
                    ["period", *stats["current"]],
                ),
                experiments=s.items("experiment"),
                suggestions=[
                    r for r in s.items("suggestion") if outcomes.valid(s, r["data"])
                ],
                instruction=outcomes.active(s),
                sources=[
                    dict(id=r["id"], source=r["data"]["source"])
                    for r in s.items("metric")
                ],
            )
        if s.role not in ("guest", "billing", "support"):
            if "edit" in s.actions:
                result["flows"] = s.items("reviewFlow")
                result["exports"] = db(
                    "SELECT id,fmt FROM draft_export WHERE b=%s AND actor=%s AND state='succeeded' AND fmt IN ('png','jpeg','mp4') ORDER BY created DESC LIMIT 50",
                    s.b,
                    s.user,
                )
            result["receipts"] = s.items("deliveryReceipt")
            result["history"] = db(
                "SELECT id,version,actor,created,data->>'state' AS state FROM production WHERE b=%s AND kind='publication' ORDER BY created DESC LIMIT 100",
                s.b,
            )
            result.update(
                publications=s.items("publication"),
                posts=s.items("post"),
                accounts=[
                    r
                    | dict(
                        data={
                            k: v
                            for k, v in r["data"].items()
                            if k not in ("reference", "fixture")
                        }
                    )
                    for r in s.items("grant")
                ],
                channels={k: vars(v) for k, v in channels.items()},
            )
            if q.get("bundle"):
                r = s.get("publication", q["bundle"])
                x = r["data"]
                require(
                    x["state"]
                    in ("approved", "queued", "unknown", "confirmed", "in review")
                )
                body = delivery.proof(s, x)
                result["preview"] = b64encode(body).decode()
                if (
                    not s.private
                    and s.role in ("owner", "publisher")
                    and x["state"] == "unknown"
                    and x.get("manual")
                ):
                    from zipfile import ZipFile
                    from io import BytesIO
                    from .core import pack

                    out = BytesIO()
                    with ZipFile(out, "w") as archive:
                        archive.writestr("proof." + x["binding"]["format"], body)
                        archive.writestr("caption.txt", x["caption"])
                        archive.writestr(
                            "manifest.json",
                            pack(
                                dict(
                                    publication=r["id"],
                                    account=x["account"],
                                    channel=x["channel"],
                                    settings=x["settings"],
                                    sha256=x["binding"]["proof"],
                                    scheduled=x["at"],
                                    zone=x["zone"],
                                    approval=x["seal"],
                                )
                            ),
                        )
                    result["package"] = b64encode(out.getvalue()).decode()
                result["target"] = x
        return result
    op = d["op"]
    if op in ("openPilot", "reviewStage", "signPilot", "simulatePilot"):
        from .rehearsal import review

        return review(s, d)
    if op in (
        "metrics",
        "platformMetrics",
        "crmEvent",
        "webConversion",
        "forget",
        "experiment",
        "suggest",
        "approveSuggestion",
        "stage",
        "promote",
        "rollback",
    ):
        check(
            s.role
            in (
                ("owner", "admin", "analyst", "strategist")
                if op
                in (
                    "metrics",
                    "platformMetrics",
                    "crmEvent",
                    "webConversion",
                    "experiment",
                    "suggest",
                )
                else ("owner", "admin")
            )
        )
        return outcomes.run(s, d)
    if op in (
        "reviewFlow",
        "review",
        "comment",
        "decide",
        "delegate",
        "schedule",
        "cancel",
        "reconcile",
        "revoke",
        "connect",
        "disconnect",
        "refresh",
    ):
        check(s.role not in ("guest", "billing", "support"))
        if op == "schedule":
            commerce.gate(s, "publish")
        return delivery.action(s, d)
    check(not s.limited and (s.role in ("owner", "billing") or "manage" in s.actions))
    return commerce.manage(s, d)
