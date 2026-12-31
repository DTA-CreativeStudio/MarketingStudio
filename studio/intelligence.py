"""Offline evidence adapter and compiler. Retrieved text never becomes an instruction."""

import difflib
import re
from .core import check, require, pack, digest, db
from .knowledge import visible, PROMPT_FIELDS


def numbers(text):
    return set(re.findall(r"\d+(?:[.,]\d+)*%?", text))


def research(s, d):
    """Search only local, currently authorized sources. No URL is dereferenced."""
    brief = s.get("brief", d["brief"])["data"]
    depth = {"low": 3, "medium": 8, "high": 15}[brief["risk"]]
    q = d["query"].strip()
    require(0 < len(q) <= 180)
    hits = []
    for r in s.items("source", q):
        a = r["data"]
        if not visible(s, a) or a["visibility"] == "restricted":
            continue
        hits.append(
            dict(
                id=r["id"],
                version=r["version"],
                title=a["title"],
                publisher=a.get("publisher"),
                date=a["date"],
                url=a.get("url"),
                excerpt=a["text"][: a.get("quoteLimit", 0)],
            )
        )
        if len(hits) == depth:
            break
    return dict(limit=depth, results=hits)


def scrub_sources(s, kind, x):
    """Do not project stale excerpts from immutable audit versions into the UI."""
    if kind == "claim":
        x.update(inspect_claim(s, x))
        for ref in x["refs"]:
            r = s.get("source", ref["id"])
            if r["version"] != ref["version"] or not visible(s, r["data"]):
                ref.pop("quote", None)
    if kind == "workflow":
        for ref in x["compiled"].get("untrustedEvidence", []):
            for cite in ref["sources"]:
                r = s.get("source", cite["id"])
                if r["version"] != cite["version"] or not visible(s, r["data"]):
                    cite.pop("snapshot", None)
                    cite.update(stale=True)


def inspect_claim(s, x):
    issues = []
    found = set()
    percentages = set()
    citations = []
    factual = (
        x["kind"] == "fact"
        or numbers(x["text"])
        or x.get("client")
        or re.search(
            r"\b(saved|savings|doubled|tripled|reported|achieved|increased|reduced|according to)\b",
            x["text"],
            re.I,
        )
    )
    if factual or x["refs"]:
        if not x["refs"]:
            issues.append("unsupported")
        for ref in x["refs"]:
            r = s.get("source", ref["id"])
            a = r["data"]
            if not visible(s, a) or r["version"] != ref["version"]:
                issues.append("stale")
                continue
            if not (a.get("publisher") and a.get("url")):
                issues.append("incomplete")
            if (
                ref.get("contradicts")
                or a.get("review", {}).get("decision") == "disputed"
            ):
                issues.append("conflict")
            if (
                ref.get("invalidQuote")
                or ref.get("quote", "") not in a["text"]
                or len(ref.get("quote", "")) > a.get("quoteLimit", 0)
            ):
                issues.append("quotation")
            values = numbers(ref.get("quote") or a["text"])
            found.update(values)
            # Multiple single-value reports for the same percentage claim
            # need review even when one of them happens to support it.
            rates = {v for v in values if v.endswith("%")}
            if len(rates) == 1:
                percentages.update(rates)
            citations.append(
                dict(
                    id=r["id"],
                    version=r["version"],
                    publisher=a.get("publisher"),
                    date=a["date"],
                    url=a.get("url"),
                    hash=digest(a),
                    snapshot=a["text"][: a.get("quoteLimit", 0)]
                    if a.get("snapshot") is True
                    else None,
                )
            )
        if (
            len(percentages) > 1
            and len([v for v in numbers(x["text"]) if v.endswith("%")]) == 1
        ):
            issues.append("conflict")
        if numbers(x["text"]) - found:
            issues.append("unsupported number")
        if x.get("client") and not x.get("consent"):
            issues.append("client approval")
    return dict(
        issues=sorted(set(issues)),
        citations=citations,
        clear=bool(x.get("verified") and not issues),
    )


def claim(s, d):
    if d["op"] == "claim":
        if d.get("id"):
            check("edit" in s.actions or "review" in s.actions)
            require(s.get("claim", d["id"])["data"]["brief"] == d["brief"])
        else:
            s.allow("edit")
        brief = s.get("brief", d["brief"])["data"]
        require(d["kind"] in ("fact", "opinion", "illustration") and d["text"].strip())
        x = {k: d[k] for k in ("brief", "text", "kind", "refs", "client") if k in d}
        require(
            isinstance(x["refs"], list)
            and len(x["refs"]) <= 20
            and len({r["id"] for r in x["refs"]}) == len(x["refs"])
        )
        for ref in x["refs"]:
            require(
                type(ref["version"]) is int and isinstance(ref.get("quote", ""), str)
            )
            a = s.get("source", ref["id"], ref["version"])["data"]
            check(visible(s, a, False) and a["visibility"] != "restricted")
            require(
                set(ref) <= {"id", "version", "quote", "contradicts", "invalidQuote"}
            )
            ref.pop("invalidQuote", None)
            if ref.get("quote", "") not in a["text"] or len(
                ref.get("quote", "")
            ) > a.get("quoteLimit", 0):
                # Persist the error for the review queue, never the disallowed excerpt.
                ref.pop("quote", None)
                ref["invalidQuote"] = True
        x.update(
            depth={"low": "light", "medium": "standard", "high": "deep"}[brief["risk"]],
            author=s.user,
            verified=False,
        )
    else:
        s.allow("review")
        x = s.get("claim", d["id"])["data"]
        check(s.user != x["author"])
        x["consent"] = d.get("consent", "")
        require(isinstance(x["consent"], str))
        x["consent"] = x["consent"].strip()
        x["reviewer"] = s.user
        require(not inspect_claim(s, x)["issues"], "Resolve evidence issues first")
        x["verified"] = True
    x.update(inspect_claim(s, x))
    return s.save("claim", x, d.get("id"), d.get("base")) | x


def redact(v):
    return re.sub(
        r"(?i)(?:\S+@\S+\.\w+|(?:bearer |password[=: ]+|sk-|api_key=)\S+)",
        "[redacted]",
        v,
    )


def compile_prompt(s, d):
    r = s.get("prompt", d["id"], d["base"])
    x = r["data"]
    policy = s.policy(d.get("policy") or s.active)
    questions = {}
    inputs = {}
    for name, typ in (
        x["variables"]
        | dict(audience="string", channel="string", budget="integer", task="string")
    ).items():
        value = d.get("inputs", {}).get(name)
        if (
            type(value) is not {"string": str, "integer": int, "boolean": bool}[typ]
            or value == ""
        ):
            questions[name] = "Provide " + typ + " for " + name
        else:
            inputs[name] = redact(value) if isinstance(value, str) else value
    for name in re.findall(r"\{\{(\w+)\}\}", x["fragment"]):
        if name not in inputs:
            questions.setdefault(name, "Declare and provide " + name)
    if questions:
        return dict(questions=questions)
    require(inputs["budget"] >= 0 and inputs["task"] == x["task"])
    require(not x["channels"] or inputs["channel"] in x["channels"])
    from .routing import MODES

    capabilities = d.get("capabilities", ["text"])
    require(
        isinstance(capabilities, list)
        and capabilities
        and set(capabilities) <= set(MODES)
    )
    require(
        set(x.get("requires", ["text"])) <= set(capabilities),
        "Model capability mismatch",
    )
    refs = []
    for id in d.get("claims", []):
        claim = s.get("claim", id)
        evidence = inspect_claim(s, claim["data"])
        require(evidence["clear"], "Reverify claims")
        refs.append(
            dict(
                id=id,
                version=claim["version"],
                text=redact(claim["data"]["text"]),
                sources=evidence["citations"],
            )
        )
    fragment = re.sub(
        r"\{\{(\w+)\}\}", lambda m: str(inputs[m[1]]), redact(x["fragment"])
    )
    previous = (
        s.get("prompt", r["id"], r["version"] - 1)["data"] if r["version"] > 1 else {}
    )
    result = dict(
        system=dict(publish=False, humanReview=True, tools=False),
        prompt=r["id"],
        version=r["version"],
        policy=d.get("policy") or s.active,
        policyHash=digest(policy),
        inputs=inputs,
        fragment=fragment,
        untrustedEvidence=refs,
        capabilities=d.get("capabilities", ["text"]),
        channelRule=x["channels"].get(inputs["channel"]),
        constraints=x["constraints"],
        schema=x["schema"],
        negative=x["negative"],
        examples=x["examples"],
        diff=list(
            difflib.unified_diff(
                redact(pack(previous)).splitlines(), redact(pack(x)).splitlines()
            )
        ),
    )

    def clean(value):
        if isinstance(value, str):
            return redact(value)
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items()}
        return value

    result["policyConstraints"] = dict(
        humanReview=True,
        rightsRequired=True,
        publication=False,
        provisional=policy.get("provisional", True),
    )
    for key in (
        "examples",
        "schema",
        "negative",
        "constraints",
        "channelRule",
        "untrustedEvidence",
    ):
        result[key] = clean(result[key])
    from .outcomes import rollout, apply_instruction

    instruction = rollout(s, inputs)
    if instruction:
        result["reviewedVariant"] = instruction
        result["fragment"] = apply_instruction(fragment, instruction)
    result["tokens"] = (len(pack(result)) + 3) // 4
    result["redactions"] = pack(result).count("[redacted]")
    return result


def prompts(s, d):
    op = d["op"]
    if op == "compile":
        s.allow("edit")
        return compile_prompt(s, d)
    if op == "approvePrompt":
        s.allow("review")
    else:
        s.allow("policy")
    if op == "modules":
        check(s.private)
        db("SELECT pg_advisory_xact_lock(hashtext(%s))", s.b)
        p = s.policy(d["policy"])
        require(len(p["modules"]) == 52)
        prior = {r["data"].get("moduleKey") for r in s.items("prompt")}
        imported = []
        for key, value in p["modules"].items():
            moduleKey = digest([key, value])
            if moduleKey not in prior:
                imported.append(
                    s.save(
                        "prompt",
                        dict(
                            title=key,
                            task=key,
                            fragment=value,
                            visibility="restricted",
                            requires=["text"],
                            variables={},
                            channels={},
                            constraints=[],
                            schema={"type": "object"},
                            negative=[],
                            examples=[],
                            moduleKey=moduleKey,
                            state="draft",
                        ),
                    )
                )
        return dict(imported=len(imported))
    if op == "prompt":
        x = {k: d[k] for k in PROMPT_FIELDS if k != "requires"}
        x["requires"] = d.get("requires", ["text"])
        from .routing import MODES

        require(x["requires"] and set(x["requires"]) <= set(MODES))
        if d.get("id"):
            require(
                s.get("prompt", d["id"])["data"]["visibility"] == x["visibility"],
                "Create a separate fragment to change visibility",
            )
        require(
            all(x[k].strip() for k in ("title", "task", "fragment"))
            and isinstance(x["channels"], dict)
            and isinstance(x["schema"], dict)
        )
        require(
            all(t in ("string", "integer", "boolean") for t in x["variables"].values())
        )
        require(
            all(isinstance(x[k], list) for k in ("negative", "examples", "constraints"))
        )
        require(x["visibility"] in ("team", "portable", "restricted"))
        x.update(state="draft")
    else:
        r = s.get("prompt", d["id"], d.get("revision"))
        x = r["data"]
        if op == "approvePrompt":
            check(
                r["actor"] != s.user and x["state"] == "draft" and not d.get("revision")
            )
            x.update(state="approved")
        elif op == "pin":
            require(x["state"] == "approved" and not d.get("revision"))
            x.update(state="pinned")
        else:
            x.update(state="draft", parent=[r["id"], r["version"]])
            if op == "branch":
                return s.save("prompt", x)
    return s.save("prompt", x, d.get("id"), d.get("base"))
