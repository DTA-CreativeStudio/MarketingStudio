"""Last-touch by timestamp within the selected cohort. No contact fields."""

import csv
import io

from .core import require, check, digest, db
import re
from datetime import datetime, UTC
from .delivery import instant


dimensions = ("campaign", "channel", "variant", "utm")
measures = (
    "qualified",
    "consultation",
    "conversion",
    "engagement",
    "retained",
    "views",
    "exposures",
)


def export(rows, fields):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(fields)
    for r in rows:
        writer.writerow(
            [
                "unknown"
                if r.get(k) is None
                else "'" + r[k]
                if isinstance(r[k], str)
                and r[k].lstrip().startswith(("=", "+", "-", "@"))
                else r[k]
                for k in fields
            ]
        )
    return out.getvalue()


def summary(s, q):
    rows = [r["data"] for r in s.items("metric")]

    def period(start, end):
        totals = dict.fromkeys(measures)
        seen = set()
        missing = 0
        for r in sorted(rows, key=lambda r: (r["at"], r["key"]), reverse=True):
            if not start <= r["at"] < end:
                continue
            k = r["measure"]
            if r["outcome"]:
                key = (k, r["outcome"])
                if key in seen:
                    continue
                seen.add(key)
            if any(q.get(a) and q[a] != r[a] for a in dimensions):
                continue
            if not r["utm"]:
                missing += 1
            totals[k] = (totals[k] or 0) + r["count"]
        for name, num, den in [
            ("engagementRate", "engagement", "exposures"),
            ("retention", "retained", "views"),
        ]:
            totals[name] = (
                totals[num] / totals[den]
                if totals[den] and totals[num] is not None
                else None
            )
        return totals | dict(untracked=missing)

    start = instant(q.get("from", "2000-01-01T00:00:00Z"))
    end = instant(q.get("to", "2100-01-01T00:00:00Z"))
    require(start < end)
    return dict(
        current=period(start.isoformat(), end.isoformat()),
        previous=period((start - (end - start)).isoformat(), start.isoformat()),
        definitions={
            "qualified": "Unique qualified leads",
            "consultation": "Unique consultation requests",
            "conversion": "Unique completed outcomes",
            "engagementRate": "Actions divided by exposures",
            "retention": "Retained views divided by views",
            "untracked": "Records without UTM information",
        },
        model="Last recorded touch in period before filtering. Untracked outcomes cannot establish causality.",
    )


def ingest(s, d):
    rows = list(csv.DictReader(io.StringIO(d["csv"]))) if "csv" in d else d["events"]
    require(0 < len(rows) <= 1000)
    # Retain the digest of deleted events to prevent a later replay from
    # restoring evidence after withdrawal.
    keys = {
        r["key"]
        for r in db(
            "SELECT data->>'key' AS key FROM production WHERE b=%s AND kind='metric' AND version=1",
            s.b,
        )
    }
    added = 0
    for r in rows:
        require(r["source"].strip() and r["event"].strip() and r["measure"] in measures)
        key = digest([r["source"], r["event"]])
        if key in keys:
            continue
        if r.get("asset"):
            from .core import original

            original(s.t, s.b, r["asset"])
        keys.add(key)
        require(
            all(
                isinstance(r.get(k, ""), str) and len(r.get(k, "")) <= 180
                for k in (*dimensions, "event", "source")
            )
        )
        require(
            "@" not in r["source"] and all("@" not in r.get(k, "") for k in dimensions),
            "Use campaign codes, not contact information",
        )
        count = int(r.get("count", 1))
        require(0 <= count <= 10**12 and str(count) == str(r.get("count", 1)))
        outcome = None
        if r["measure"] in measures[:3]:
            require(count == 1 and r["outcome"].strip())
            outcome = digest([s.b, r["outcome"]])
        s.save(
            "metric",
            dict(
                key=key,
                asset=r.get("asset"),
                measure=r["measure"],
                source=r["source"],
                definition=r["measure"],
                origin=d.get("origin", "csv" if "csv" in d else "manual"),
                count=count,
                outcome=outcome,
                at=instant(r["at"]).isoformat(),
                local=r["at"],
                **{k: r.get(k, "") for k in dimensions},
            ),
        )
        added += 1
    return dict(added=added)


def valid(s, x):
    return all(
        s.get("metric", id)["data"].get("deleted") is None for id in x["evidence"]
    )


def run(s, d):
    op = d["op"]
    if op in ("metrics", "platformMetrics", "webConversion", "crmEvent"):
        if op != "metrics":
            origin = {
                "platformMetrics": "platform",
                "webConversion": "web",
                "crmEvent": "crm",
            }[op]
            require(
                d.get("permitted") is True, "Confirm source permission before importing"
            )
            rows = []
            for event in d["events"]:
                if origin == "platform":
                    from .channels import channels

                    require(event["channel"] in channels)
                else:
                    require(event["measure"] in measures[:3])
                rows.append(event | dict(source=origin + "/" + event["source"]))
            return ingest(s, dict(origin=origin, events=rows))
        return ingest(s, d)
    if op == "forget":
        r = s.get("metric", d["id"])
        return s.save("metric", dict(deleted=True), r["id"], r["version"])
    if op == "experiment":
        x = {
            k: d[k]
            for k in (
                "hypothesis",
                "unit",
                "variants",
                "from",
                "to",
                "primary",
                "stop",
                "campaign",
            )
        }
        require(
            all(x.values())
            and x["primary"] in measures
            and isinstance(x["variants"], list)
            and all(re.fullmatch(r"[\w .-]{1,60}", v) for v in x["variants"])
            and 2 <= len(set(x["variants"])) == len(x["variants"]) <= 20
            and instant(x["from"]) < instant(x["to"])
        )
        minimum = d.get("minimum", 1)
        require(type(minimum) is int and minimum > 0)
        return s.save("experiment", x | dict(minimum=minimum))
    if op == "suggest":
        x = s.get("experiment", d["id"])["data"]
        evidence = [
            r["id"]
            for r in s.items("metric")
            if r["data"]["campaign"] == x["campaign"]
            and r["data"]["variant"] in x["variants"]
            and instant(x["from"]) <= instant(r["data"]["at"]) < instant(x["to"])
        ]
        require(evidence, "No valid evidence")
        scores = {
            v: summary(s, x | dict(variant=v))["current"][x["primary"]]
            for v in x["variants"]
        }
        best = max(scores, key=lambda k: scores[k] if scores[k] is not None else -1)
        require(scores[best] is not None)
        old = active(s)
        counts = {
            v: summary(s, x | dict(variant=v))["current"]["exposures"]
            for v in x["variants"]
        }
        rates = {
            v: scores[v] / n if n and scores[v] is not None else None
            for v, n in counts.items()
        }
        if all(n is not None for n in rates.values()):
            best = max(rates, key=rates.get)
        new = "Test variant " + best + " for " + x["primary"]
        fixtures = regression(old, new)
        require(old != new, "This instruction is already active")
        return s.save(
            "suggestion",
            dict(
                experiment=d["id"],
                state="proposed",
                scores=scores,
                evidence=evidence,
                warning="Small or noisy samples and unequal exposure may bias raw totals",
                before=old,
                after=new,
                regression=fixtures,
                exposures=counts,
                rates=rates,
                sample=len(evidence),
                baseline=baseline(s),
                campaign=x["campaign"],
                stop=x["stop"],
                projectedMinor=2 * len(fixtures),
                currency="illustrative credits",
                author=s.user,
            ),
        )
    r = s.get("suggestion", d["id"])
    x = r["data"]
    allowed = {
        "approveSuggestion": ("proposed", "approved"),
        "stage": ("approved", "staged"),
        "promote": ("staged", "live"),
        "rollback": ("live", "reverted"),
    }
    prior, next_state = allowed[op]
    require(x["state"] == prior or (op == "rollback" and x["state"] == "staged"))
    if op != "rollback":
        require(
            valid(s, x) and x["before"] == active(s), "Evidence or baseline changed"
        )
        experiment = s.get("experiment", x["experiment"])["data"]
        require(
            baseline(s) == x.get("baseline")
            and instant(experiment["to"]) <= datetime.now(UTC)
            and len(x["evidence"]) >= experiment.get("minimum", 1),
            "Recompute after new evidence or the stopping boundary",
        )
        require(
            x["regression"] == regression(x["before"], x["after"])
            and all(a != b and len(b) <= 500 for a, b in x["regression"]),
            "Regression failed",
        )
    if op == "stage":
        require(
            not any(
                r["data"]["state"] == "staged" and valid(s, r["data"])
                for r in s.items("suggestion")
            ),
            "Another rollout is staged",
        )
        x["percent"] = 10
    if op == "promote":
        x["percent"] = 100
    if op == "approveSuggestion":
        check(not s.dual or x["author"] != s.user)
        x["reviewer"] = s.user
    return s.save("suggestion", x | dict(state=next_state), r["id"], r["version"])


def baseline(s):
    return digest(sorted(r["id"] for r in s.items("metric")))


def regression(before, after):
    from .routing import simulate, normalized

    def output(task, policy):
        return normalized("text", simulate("text", apply_instruction(task, policy)))[
            "text"
        ]

    return [
        [output(task, before), output(task, after)]
        for task in (
            "Write a brief",
            "Draft a channel caption",
            "Summarize the audience",
        )
    ]


def apply_instruction(text, policy):
    return policy + "\n" + text if policy else text


def rollout(s, unit):
    for r in s.items("suggestion"):
        x = r["data"]
        if x["state"] == "staged" and valid(s, x) and x.get("baseline") == baseline(s):
            if int(digest([s.b, r["id"], unit])[:8], 16) % 100 < x["percent"]:
                return x["after"]
    return active(s)


def active(s):
    return next(
        (
            r["data"]["after"]
            for r in s.items("suggestion")
            if r["data"]["state"] == "live" and valid(s, r["data"])
        ),
        "",
    )
