from .core import check, require
from .knowledge import source, visible, export, transfer
from .planning import schedule, brief, DEFAULTS
from .intelligence import prompts, claim, scrub_sources, research
from .routing import request, PROVIDERS
from .workflow import workflow, copy_op, CAPS
from .scene import templates, presets


def handle_production(s, route, post, d, query):
    check("edit" in s.actions or "review" in s.actions)
    if route == "knowledge/imports":
        s.allow("policy")
        require(post)
        return transfer(s, d)
    if not post:
        result = dict(
            sources=[
                r
                for r in s.items(
                    "source", query.get("q", ""), query.get("related") == "1"
                )
                if visible(s, r["data"], query.get("all") != "1")
            ],
            providers=PROVIDERS,
            channels=CAPS,
            rules=DEFAULTS,
            user=s.user,
        )
        for kind in (
            "schedule",
            "brief",
            "claim",
            "prompt",
            "request",
            "workflow",
            "copy",
            "template",
        ):
            rows = s.items(kind)
            for r in rows:
                scrub_sources(s, kind, r["data"])
            if kind == "copy":
                from .workflow import channel_evidence

                for r in rows:
                    w = s.get("workflow", r["data"]["workflow"])["data"]
                    for channel in r["data"]["channels"].values():
                        try:
                            channel_evidence(s, w, channel)
                        except ValueError:
                            channel.update(verified=False, review="Stale evidence")
                            channel.pop("signedDigest", None)
            if kind == "request":
                rows = [r for r in rows if r["actor"] == s.user]
                for r in rows:
                    r["data"].pop("accepted", None)
            result[kind] = rows
        # Read the workflow checkpoint alongside each brief rather than
        # rewriting every batch item when one task advances.
        for brief_row in result["brief"]:
            for item in brief_row["data"]["items"]:
                item["workflows"] = [
                    dict(id=w["id"], state=w["data"]["state"], usage=w["data"]["usage"])
                    for w in result["workflow"]
                    if w["data"]["brief"] == brief_row["id"]
                    and w["data"]["row"] == item["row"]
                ]
        result["usage"] = {
            mode: sum(
                r["data"].get("usage", 0)
                for r in result["request"]
                if r["data"].get("modality") == mode
            )
            for mode in PROVIDERS["studio"]["capabilities"]
        }
        result["presets"] = presets(s.policy(query.get("policy") or s.active))
        return result
    op = d["op"]
    if op == "proof":
        from .scene import proof
        import base64

        s.allow("edit")
        return dict(
            png=base64.b64encode(proof(s.t, s.b, d["scene"], d["page"])).decode()
        )
    if op in ("layout", "migrate", "template", "approveTemplate"):
        return templates(s, d)
    if op == "history":
        from .core import db

        require(
            d["kind"] in ("prompt", "copy", "claim", "template", "workflow", "source")
        )
        rows = db(
            "SELECT version,actor,data,created FROM production WHERE b=%s AND kind=%s AND id=%s ORDER BY version DESC",
            s.b,
            d["kind"],
            d["id"],
        )
        if d["kind"] == "source":
            check(rows and visible(s, rows[0]["data"], False))
        for r in rows:
            scrub_sources(s, d["kind"], r["data"])
        return dict(items=rows)
    if op in ("plan", "move", "cancelSlot", "approveSlot"):
        return schedule(s, d)
    if op in ("brief", "process", "correct", "cancelItems"):
        return brief(s, d)
    if op == "research":
        return research(s, d)
    if op in ("claim", "verify"):
        return claim(s, d)
    if op in (
        "prompt",
        "approvePrompt",
        "branch",
        "pin",
        "revert",
        "modules",
        "compile",
    ):
        return prompts(s, d)
    if op in ("estimate", "submit", "poll", "cancelRequest"):
        return request(s, d)
    if op == "run":
        from .runner import schedule_run

        return schedule_run(s, d)
    if op in ("workflow", "advance", "choose", "variant", "reject", "stop"):
        return workflow(s, d)
    if op in ("drafts", "editCopy", "caption", "signoff"):
        return copy_op(s, d)
    if op == "export":
        s.allow("policy")
        return export(s, d)
    if op == "sourceReview":
        s.allow("review")
        r = s.get("source", d["id"])
        check(visible(s, r["data"], False) and r["actor"] != s.user)
        require(d["decision"] in ("accepted", "disputed") and d["note"].strip())
        return s.save(
            "source",
            r["data"]
            | dict(review=dict(decision=d["decision"], note=d["note"], actor=s.user)),
            d["id"],
            d["base"],
        )
    if op in ("source", "delete"):
        s.allow("edit")
        if d.get("id"):
            old = s.get("source", d["id"])["data"]
            check(visible(s, old, False))
            require(
                old["visibility"] == d.get("visibility", old["visibility"]),
                "Create a separate source to change visibility",
            )
        if op == "delete":
            require(d.get("id"))
            if old["visibility"] != "team":
                s.allow("policy")
            return s.save("source", dict(deleted=True), d["id"], d["base"])
        if d["visibility"] != "team":
            s.allow("policy")
        return s.save("source", source(d), d.get("id"), d.get("base"))
    raise ValueError("Unknown operation")
