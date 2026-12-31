"""Human checkpoints. Each advance persists one step and its usage together."""

from .core import check, require, uid, Conflict, digest, db
from .intelligence import compile_prompt, inspect_claim, numbers
from .routing import select_provider, PROVIDERS, simulate, normalized
from .planning import CHANNELS, active_row
import re

ROLES = [
    "strategist",
    "researcher",
    "copywriter",
    "art director",
    "producer",
    "reviewer",
]
IDEAS = [
    ("Relay", "Pass a request between teams without dropping context."),
    ("Traffic light", "Show where a decision waits for permission."),
    ("Assembly line", "Follow a handoff from intake to delivery."),
    ("Map", "Trace a request through competing routes."),
    ("Queue", "Make the longest wait visible."),
]
CAPS = {
    c: dict(version=1, limit=n)
    for c, n in zip(CHANNELS, (3000, 2200, 280, 63206, 5000))
}


def evidence(s, x):
    for ref in x.get("compiled", {}).get("untrustedEvidence", []):
        r = s.get("claim", ref["id"])
        require(
            r["version"] == ref["version"] and inspect_claim(s, r["data"])["clear"],
            "Evidence changed",
        )


def workflow(s, d):
    op = d["op"]
    s.allow("edit")
    require(
        not set(d) & {"publish", "maxSpend", "usage", "attempts", "tasks", "approved"}
        and (op == "workflow" or "budget" not in d),
        "Workflow controls are server owned",
    )
    db("SELECT pg_advisory_xact_lock(hashtext(%s))", s.b)
    if op == "workflow":
        b = s.get("brief", d["brief"])
        data, row = active_row(s, d["brief"], d["row"])
        manual = data["mode"] == "manual"
        require(type(d["budget"]) is int and d["budget"] >= 0)
        compiled = {}
        if not manual:
            s.allow("jobs")
            request = d["prompt"]
            p = s.get("prompt", request["id"], request["base"])
            require(
                p["data"]["state"] in ("approved", "pinned"), "Approve the prompt first"
            )
            require(
                d["budget"] >= len(ROLES), "Budget below the minimum for this graph"
            )
            for claim_id in request.get("claims", []):
                require(
                    s.get("claim", claim_id)["data"]["brief"] == b["id"],
                    "Claims must belong to the brief",
                )
            compiled = compile_prompt(s, request)
            require(
                "questions" not in compiled
                and "text" in compiled["capabilities"]
                and compiled["inputs"]["budget"] == d["budget"]
                and compiled["inputs"]["audience"] == row["fields"]["audience"]
                and compiled["inputs"]["channel"] == row["fields"]["channel"],
                "Resolve conflicting prompt inputs",
            )
        tasks = [
            dict(
                role=role,
                depends=ROLES[n - 1 : n] if n else [],
                capability="text",
                schema={"type": "string"},
                limit=2,
                attempts=0,
                timeout=30,
                maxSpend=0 if manual else 1,
                state="pending",
            )
            for n, role in enumerate(ROLES)
        ]
        x = dict(
            brief=b["id"],
            row=row["row"],
            fields=row["fields"],
            briefVersion=b["version"],
            controls={
                k: data.get(k) for k in ("constraints", "rights", "success", "limit")
            },
            publish=False,
            compiled=compiled,
            mode=data["mode"],
            risk=data["risk"],
            budget=d["budget"],
            usage=0,
            tasks=tasks,
            concepts=[],
            state="handoff" if manual else "running",
        )
        return s.save("workflow", x)
    x = s.get("workflow", d["id"])["data"]
    active_row(s, x["brief"], x["row"])
    if s.get("workflow", d["id"])["version"] != d["base"]:
        raise Conflict()
    require(x["state"] not in ("canceled", "rejected"))
    if op == "variant":
        require(x.get("selected") and d["angle"].strip())
        x.update(
            parent=[d["id"], d["base"]], angle=d["angle"], usage=0, state="running"
        )
        for step in x["tasks"][2:]:
            step.update(state="pending", attempts=0)
            for key in ("cost", "provider", "contextHash", "result", "error"):
                step.pop(key, None)
        return s.save("workflow", x)
    require(x["state"] != "draft")
    if op in ("stop", "reject"):
        require(op == "stop" or x["state"] == "selection")
        x["state"] = "canceled" if op == "stop" else "rejected"
        for step in x["tasks"]:
            if step["state"] == "pending":
                step["state"] = "canceled"
    elif op == "choose":
        require(x["state"] == "selection")
        selected = next((a for a in x["concepts"] if a["id"] == d["concept"]), None)
        require(selected)
        x.update(selected=selected, state="running")
    else:
        require(x["state"] in ("running", "handoff"))
        evidence(s, x)
        step = next(a for a in x["tasks"] if a["state"] == "pending")
        require(
            set(step["depends"])
            <= {a["role"] for a in x["tasks"] if a["state"] == "done"}
        )
        from time import monotonic

        started = monotonic()
        require(step["attempts"] < step["limit"], "Attempt limit reached")
        f = x["fields"]
        if x["mode"] == "manual":
            require(d["result"].strip())
            result = d["result"]
        else:
            s.allow("jobs")
            p = select_provider(
                s,
                dict(
                    modality="text",
                    budget=min(step["maxSpend"], x["budget"] - x["usage"]),
                ),
            )[0]
            step["cost"] = PROVIDERS[p]["cost"]
            step.update(provider=p)
            theme = x.get("selected", {}).get("metaphor", "")
            result = [
                "Focus on " + f["audience"] + ": " + f["objective"],
                "Checked citations: " + str(len(x["compiled"]["untrustedEvidence"])),
                theme + " — " + f["objective"],
                "Illustrate " + theme + " with a clear focal point.",
                "Prepare " + f["channel"] + " draft.",
                "Human review required.",
            ][ROLES.index(step["role"])]
            # The local adapter consumes the approved, immutable task context.
            context = dict(
                fragment=x["compiled"]["fragment"],
                role=step["role"],
                inputs=x["compiled"]["inputs"],
                controls=x.get("controls"),
                parents=[
                    a["result"] for a in x["tasks"] if a["role"] in step["depends"]
                ],
                selected=x.get("selected"),
                angle=x.get("angle"),
            )
            step["contextHash"] = digest(context)
            from .entitlements import reserve, settle

            ref = f"workflow/{d['id']}/{d['base']}"
            reserve(s, ref, "generate", p, estimate=step["cost"])
            try:
                raw = simulate(
                    step["capability"], result + " | " + context["fragment"][:120]
                )
                result = normalized(step["capability"], raw)["text"]
                if monotonic() - started > step["timeout"]:
                    raise TimeoutError()
            except (TimeoutError, ValueError, OSError):
                settle(s, ref, ambiguous=True)
                step["attempts"] += 1
                step["error"] = "Adapter failed or exceeded timeout"
                if step["attempts"] >= step["limit"]:
                    step["state"] = "failed"
                    x["state"] = "failed"
                return s.save("workflow", x, d["id"], d["base"]) | dict(
                    state=x["state"], usage=x["usage"]
                )
            settle(s, ref, cost=step["cost"])
            step.pop("error", None)
            x["usage"] += step["cost"]
        require(isinstance(result, str) and result.strip())
        step.update(result=result, state="done", attempts=step["attempts"] + 1)
        if step["role"] == "researcher":
            count = (
                1
                if x["mode"] == "manual"
                else min(
                    5,
                    2 + int(x["risk"] == "high") + int(x["budget"] >= 10),
                    max(1, x["budget"] // 3),
                )
            )
            x["concepts"] = [
                dict(
                    id=uid(),
                    metaphor=name,
                    originality=idea,
                    relevance=f["audience"] + " · " + f["objective"],
                    feasibility="Single illustration" if n < 2 else "Multi-panel",
                    evidence=len(x["compiled"].get("untrustedEvidence", [])),
                )
                for n, (name, idea) in enumerate(IDEAS[:count])
            ]
            x["state"] = "selection"
        elif step["role"] == "reviewer":
            x["state"] = "draft"
    return s.save("workflow", x, d["id"], d["base"]) | dict(
        state=x["state"], usage=x["usage"]
    )


def drafts(s, x):
    evidence(s, x)
    name = x["selected"]["metaphor"]
    goal = x.get("angle") or x["fields"]["objective"]
    audience = x["fields"]["audience"]
    problem = x["selected"]["originality"]
    hooks = [
        "Where does your workflow stall?",
        "Swipe through a stalled handoff.",
        "A workflow bottleneck can hide in plain sight.",
        "What slows your team down?",
        "Watch a request move from intake to approval.",
    ]
    bodies = [
        "Trace the decision owner before adding another tool.",
        "Follow the handoff, flag the wait, then name the owner.",
        "Map the wait. Assign the decision.",
        "Ask a teammate where the work stops and what they need.",
        "In this walkthrough, locate the queue and test a simpler route.",
    ]
    ctas = [
        "Share your approach.",
        "Save this checklist.",
        "What would you change?",
        "Tell us about your process.",
        "Subscribe for more walkthroughs.",
    ]
    policy = s.policy(x["compiled"].get("policy") or s.active)
    voice = [
        a["answer"]
        for a in policy.get("config", {}).get("decisions", [])
        if a["id"] in (14, 16)
    ]
    if "bottleneck" not in goal.casefold() and "handoff" not in goal.casefold():
        hooks = [
            f"What would {goal} change for {audience}?",
            f"Picture {goal}.",
            f"{goal} in focus.",
            f"How would your team approach {goal}?",
            f"A walkthrough of {goal}.",
        ]
        bodies = [
            f"Start with the outcome for {audience}. {problem}",
            f"Swipe through the {name.lower()} example. {problem}",
            problem,
            f"Use the {name.lower()} as a starting point. What happens next?",
            f"Follow the {name.lower()} from the first decision to the outcome. {problem}",
        ]
    if voice:
        bodies[0] += " Identify the business outcome and decide how to measure it."
        bodies[4] += " Compare the process against a measurable business objective."
    links = [
        r["url"]
        for a in x["compiled"].get("untrustedEvidence", [])
        for r in a["sources"]
    ]
    return {
        c: dict(
            hook=hooks[i],
            body=bodies[i],
            cta=ctas[i],
            caption=name + " · " + goal,
            disclosures="Illustration",
            order=1,
            alt=name + " illustrating " + goal,
            claims=[
                dict(id=a["id"], version=a["version"])
                for a in x["compiled"].get("untrustedEvidence", [])
            ],
            links=links,
            executive="",
            protected=[],
            verified=False,
            capability=CAPS[c],
            voice=voice,
        )
        for i, c in enumerate(CHANNELS)
    }


def channel_evidence(s, w, x):
    refs = []
    for pin in x.get("claims", w["compiled"].get("untrustedEvidence", [])):
        r = s.get("claim", pin["id"])
        decision = inspect_claim(s, r["data"])
        require(
            r["version"] == pin["version"]
            and decision["clear"]
            and r["data"]["brief"] == w["brief"],
            "Remap changed evidence",
        )
        refs.append(dict(text=r["data"]["text"], sources=decision["citations"]))
    return refs


def copy_op(s, d):
    op = d["op"]
    if op == "drafts":
        s.allow("edit")
        w = s.get("workflow", d["workflow"])["data"]
        active_row(s, w["brief"], w["row"])
        require(w["state"] == "draft")
        goal = w.get("angle") or w["fields"]["objective"]
        for claim in channel_evidence(s, w, {}):
            if claim["sources"]:
                goal = goal.replace(claim["text"], "")
        require(
            not numbers(goal)
            and not re.search(r"\b(saved|savings|doubled|tripled)\b", goal, re.I),
            "Verify the exact outcome before drafting",
        )
        return s.save(
            "copy", dict(workflow=d["workflow"], channels=drafts(s, w), author=s.user)
        )
    data = s.get("copy", d["id"])["data"]
    x = data["channels"][d["channel"]]
    w = s.get("workflow", data["workflow"])["data"]
    if op == "signoff":
        s.allow("review")
        check(s.user != x.get("editor", data["author"]))
        require(
            not x["executive"] or d.get("permission", "").strip(),
            "Executive permission required",
        )
        require(
            isinstance(d.get("protected", []), list)
            and all(
                isinstance(phrase, str) and phrase.strip()
                for phrase in d.get("protected", [])
            )
        )
        x.update(
            verified=True,
            reviewer=s.user,
            permission=d.get("permission", ""),
            protected=d.get("protected", x["protected"]),
        )
    else:
        s.allow("edit")
        changes = (
            d["changes"]
            if op == "editCopy"
            else dict(
                caption=(
                    "Rethink the handoff"
                    if not x.get("generation", 0) % 2
                    else "Explore the next step"
                )
                + " · "
                + w["selected"]["metaphor"]
                + " · "
                + d["channel"]
            )
        )
        require(
            set(changes)
            <= set(
                "hook body cta caption disclosures order alt links executive claims".split()
            )
        )
        require(
            all(
                isinstance(v, str)
                for k, v in changes.items()
                if k not in ("order", "links", "claims")
            )
        )
        if op == "caption":
            x["generation"] = x.get("generation", 0) + 1
        if "claims" in changes:
            require(
                isinstance(changes["claims"], list)
                and len(changes["claims"]) <= 20
                and all(set(pin) == {"id", "version"} for pin in changes["claims"])
            )
        x.update(changes, verified=False, editor=s.user, permission="")
        x.pop("reviewer", None)
    require(type(x["order"]) is int and x["order"] > 0)
    text = " ".join(
        x[k] for k in "hook body cta caption disclosures alt executive".split()
    )
    require(
        len(text) <= x["capability"]["limit"]
        and all(p in text for p in x["protected"]),
        "Length or protected phrase violation",
    )
    require(
        not re.search(r"\b(optimise|colour|organisation|centre|analyse)\b", text, re.I),
        "Use American English",
    )
    refs = channel_evidence(s, w, x)
    require(isinstance(x["links"], list))
    if op == "signoff":
        require(all(x[k].strip() for k in ("hook", "body", "cta", "caption", "alt")))
        require(
            all(a["url"] in x["links"] for r in refs for a in r["sources"]),
            "Include source links",
        )
        x["signedDigest"] = digest(
            {
                k: x[k]
                for k in (
                    "hook",
                    "body",
                    "cta",
                    "caption",
                    "order",
                    "disclosures",
                    "links",
                    "executive",
                    "alt",
                    "protected",
                    "permission",
                )
            }
        )
    else:
        x.pop("signedDigest", None)
    require(set(x["links"]) <= {a["url"] for r in refs for a in r["sources"]})
    for r in refs:
        if r["sources"]:
            text = re.sub(r"(?<!\w)" + re.escape(r["text"]) + r"(?!\w)", "", text)
    require(
        not numbers(text)
        and not re.search(
            r"\b(sav(?:ed|ings)|doubled|tripled|reduced|increased|grew|achieved|outperformed|guaranteed)\b",
            text,
            re.I,
        ),
        "Verify the exact claim first",
    )
    return s.save("copy", data, d["id"], d["base"])
