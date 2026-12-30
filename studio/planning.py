"""Reserve in UTC, plan in wall time. Recompute from actual immutable choices."""

import csv
import io
from .core import check, digest
from .knowledge import visible
from collections import Counter
from datetime import datetime, timedelta, UTC
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from .core import db, require, uid, Conflict

CHANNELS = dict(LinkedIn=3, Instagram=3, X=3, Facebook=2, YouTube=1)
DEFAULTS = dict(
    weights=[40, 30, 30],
    pillars=["Education", "Industry", "Commercial"],
    styles=[f"Style {n + 1}" for n in range(6)],
    themes=["dark", "light"],
    human=50,
    cadence=CHANNELS,
)
FIELDS = "objective persona industry offer service pain cta metric".split()


def wall(value, zone):
    local = datetime.fromisoformat(value)
    if local.tzinfo:
        return local.astimezone(UTC)
    aware = local.replace(tzinfo=zone)
    instant = aware.astimezone(UTC)
    require(
        instant.astimezone(zone).replace(tzinfo=None) == local
        and aware.utcoffset() == aware.replace(fold=1).utcoffset(),
        "Missing or ambiguous local time. Supply an offset",
    )
    return instant


def balance(items, rules):
    used, styles, themes = Counter(), Counter(), Counter()
    debt = [0, 0, 0]
    human = 0
    reserved = set()
    for n, x in enumerate(
        sorted(
            (x for x in items if x["state"] != "canceled"),
            key=lambda x: (x["at"], x["id"]),
        )
    ):
        c, i = x["channel"], x["industry"]
        if (c, x["at"]) in reserved:
            raise Conflict()
        reserved.add((c, x["at"]))
        debt = [a + b for a, b in zip(debt, rules["weights"])]
        pillar = debt.index(max(debt))
        proposal = dict(
            style=rules["styles"][styles[i] % 6],
            theme=rules["themes"][themes[c] % 2],
            pillar=rules["pillars"][pillar],
            human=(n + 1) * rules["human"] - human * 100 >= 50,
        )
        x["order"] = n + 1
        if x["state"] == "approved":
            x["suggested"] = proposal
            x["review"] = proposal != x["art"] and x.get("exception") != digest(
                [proposal, x["order"], x["at"]]
            )
        else:
            x["art"] = proposal
        art = x["art"]
        human += art["human"]
        # Continue from the actual approved art even if the planned rotation differed.
        styles[i] = (
            rules["styles"].index(art["style"]) + 1
            if art["style"] in rules["styles"]
            else styles[i] + 1
        )
        themes[c] = (
            rules["themes"].index(art["theme"]) + 1
            if art["theme"] in rules["themes"]
            else themes[c] + 1
        )
        debt[rules["pillars"].index(art["pillar"])] -= 100
        used[c] += 1
    return dict(items=items, rules=rules, debt=debt, counts=dict(used))


def schedule(s, d):
    db("SELECT pg_advisory_xact_lock(hashtext(%s))", s.b)
    rows = s.items("schedule")
    last = rows[0] if rows else {}
    data = last.get("data", {})
    items = data.get("items", [])
    rules = DEFAULTS | data.get("rules", {})
    if d["op"] == "plan":
        s.allow("edit")
        require(all(isinstance(d[k], str) and d[k].strip() for k in FIELDS))
        require(type(d["budget"]) is int and d["budget"] >= 0)
        owner = s.owner(d.get("owner", s.user))
        if d.get("policy"):
            s.policy(d["policy"])
        if s.private and not rows:
            rules["styles"] = (
                s.policy(d.get("policy") or s.active)
                .get("config", {})
                .get("styles", rules["styles"])
            )
        if "rules" in d:
            s.allow("policy")
            require(set(d["rules"]) <= set(DEFAULTS))
            overrides = d["rules"].copy()
            if s.private and not rows and overrides.get("styles") == DEFAULTS["styles"]:
                overrides.pop("styles")
            rules = rules | overrides
            require(
                isinstance(rules["cadence"], dict)
                and rules["cadence"]
                and set(rules["cadence"]) <= set(CHANNELS)
                and all(
                    type(v) is int and 1 <= v <= 7 for v in rules["cadence"].values()
                )
            )
            require(
                all(type(v) is int for v in rules["weights"])
                and type(rules["human"]) is int
            )
            require(
                len(rules["weights"]) == 3
                and sum(rules["weights"]) == 100
                and min(rules["weights"]) >= 0
                and 0 <= rules["human"] <= 100
            )
            for k, n in (("styles", 6), ("themes", 2), ("pillars", 3)):
                require(
                    isinstance(rules[k], list)
                    and all(isinstance(v, str) and v.strip() for v in rules[k])
                    and len(set(rules[k])) == len(rules[k]) == n
                )
            require(not rows or rules["pillars"] == data["rules"]["pillars"])
        try:
            zone = ZoneInfo(d["zone"])
        except ZoneInfoNotFoundError:
            raise ValueError("Unknown timezone")
        start = wall(d["start"], zone).astimezone(zone).replace(tzinfo=None)
        campaign = uid()
        for week in range(4):
            for c, count in rules["cadence"].items():
                for slot in range(count):
                    local = start + timedelta(days=7 * week + slot * (7 // count))
                    items.append(
                        dict(
                            id=uid(),
                            campaign=campaign,
                            state="draft",
                            channel=c,
                            industry=d["industry"],
                            zone=d["zone"],
                            at=wall(local.isoformat(), zone).isoformat(),
                        )
                    )
        data.setdefault("campaigns", {})[campaign] = {
            k: d[k] for k in FIELDS + ["budget"]
        } | dict(
            owner=owner,
            channels=list(rules["cadence"]),
            zone=d["zone"],
            quarter=f"{start.year}-Q{(start.month - 1) // 3 + 1}",
        )
    else:
        x = next((x for x in items if x["id"] == d["id"]), None)
        require(x and x["state"] != "canceled")
        s.allow(
            "review" if d["op"] == "approveSlot" or x["state"] == "approved" else "edit"
        )
        if x["version"] != d["base"]:
            raise Conflict()
        if d["op"] == "move":
            x["at"] = wall(d["at"], ZoneInfo(x["zone"])).isoformat()
            if x["state"] == "approved":
                x["scheduleReview"] = True
        elif d["op"] == "approveSlot":
            if x.get("review"):
                require(
                    d.get("resolution") in ("retain", "replace"),
                    "Resolve the art conflict explicitly",
                )
                if d["resolution"] == "replace":
                    x["art"] = x["suggested"]
                else:
                    x["exception"] = digest([x["suggested"], x["order"], x["at"]])
            x.update(state="approved", scheduleReview=False, reviewer=s.user)
        else:
            x["state"] = "canceled"
            x.pop("order", None)
    data.update(balance(items, rules))
    for x in items:
        x["version"] = last.get("version", 0) + 1
    return s.save("schedule", data, last.get("id"), last.get("version"))


def item(s, row, n):
    errors = []
    for key in ("objective", "audience", "channel"):
        if (
            not isinstance(row.get(key), str)
            or not row[key].strip()
            or row[key].startswith(("=", "+", "-", "@"))
        ):
            errors.append("Invalid " + key)
    if any(
        isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
        for v in row.values()
    ):
        errors.append("Formula-like CSV cell")
    if row.get("channel") not in CHANNELS:
        errors.append("Choose a supported channel")
    if None in row or None in row.values():
        errors.append("Column count mismatch")
    owner = row.get("owner") or s.user
    if str(owner).isdecimal() and int(owner) < 2147483648:
        from django.http import Http404

        try:
            owner = s.owner(int(owner))
        except Http404:
            errors.append("Unknown owner")
            owner = s.user
    else:
        errors.append("Invalid owner")
        owner = s.user
    return dict(
        row=n,
        fields={k: v for k, v in row.items() if k and k != "owner"},
        owner=owner,
        errors=errors,
        state="invalid" if errors else "draft",
        estimate=None,
    )


def active_row(s, brief_id, n):
    data = s.get("brief", brief_id)["data"]
    row = next((a for a in data["items"] if a["row"] == n), None)
    require(row and row["state"] in ("manual", "ready"), "Brief row unavailable")
    check(row["owner"] == s.user or "manage" in s.actions)
    s.owner(row["owner"])
    for id in data.get("sources", []):
        r = s.get("source", id)
        require(
            visible(s, r["data"])
            and r["version"] == data.get("sourceVersions", {}).get(id, r["version"]),
            "Refresh brief sources",
        )
    return data, row


def brief(s, d):
    s.allow("edit")
    db("SELECT pg_advisory_xact_lock(hashtext(%s))", s.b)
    if d["op"] == "brief":
        require(
            d["scope"] in ("single", "campaign", "batch")
            and d["mode"] in ("manual", "assisted", "automated")
            and d["form"] in ("guided", "expert")
        )
        require(
            d["risk"] in ("low", "medium", "high")
            and type(d["limit"]) is int
            and 1 <= d["limit"] <= 500
        )
        require(
            all(
                isinstance(d.get(k, ""), str)
                for k in ("constraints", "rights", "success")
            )
        )
        require(
            isinstance(d.get("sources", []), list) and len(d.get("sources", [])) <= 100
        )
        if d.get("campaign"):
            require(
                any(
                    d["campaign"] in x["data"]["campaigns"] for x in s.items("schedule")
                )
            )
        versions = {}
        for source in d.get("sources", []):
            record = s.get("source", source)
            versions[source] = record["version"]
            x = record["data"]
            check(visible(s, x) and x["visibility"] != "restricted")
        if "csv" in d:
            require(d["scope"] == "batch")
            try:
                reader = csv.DictReader(
                    io.StringIO(d["csv"].lstrip("\ufeff")), strict=True
                )
                require(
                    reader.fieldnames
                    and len(set(reader.fieldnames)) == len(reader.fieldnames)
                    and {"objective", "audience", "channel"} <= set(reader.fieldnames),
                    "Check CSV headers",
                )
                rows = list(reader)
            except csv.Error:
                raise ValueError("Malformed CSV quoting")
        else:
            rows = d["items"]
        require(
            0 < len(rows) <= d["limit"] and (d["scope"] != "single" or len(rows) == 1)
        )
        data = {
            k: d[k]
            for k in "form mode scope limit risk constraints rights success sources campaign".split()
            if k in d
        }
        data.update(
            author=s.user,
            sourceVersions=versions,
            state="draft",
            items=[item(s, r, n + 1) for n, r in enumerate(rows)],
        )
        for a in data["items"]:
            if not a["errors"]:
                a["estimate"] = 0 if data["mode"] == "manual" else 6
        if d.get("id"):
            prior = s.get("brief", d["id"])
            check(
                prior["data"].get("author", prior["actor"]) == s.user
                or "manage" in s.actions
            )
            require(prior["data"]["state"] == "draft")
        return s.save("brief", data, d.get("id"), d.get("base"))
    data = s.get("brief", d["id"])["data"]
    require(data["state"] != "canceled")
    chosen = d["rows"]
    require(chosen and set(chosen) <= {x["row"] for x in data["items"]})
    for i, x in enumerate(data["items"]):
        if x["row"] not in chosen:
            continue
        check(x["owner"] == s.user or "manage" in s.actions)
        require(
            x["state"] in ("draft", "invalid")
            or (d["op"] == "cancelItems" and x["state"] != "canceled")
        )
        if d["op"] == "correct":
            corrected = item(s, d["corrections"][str(x["row"])], x["row"])
            if not corrected["errors"]:
                corrected["estimate"] = 0 if data["mode"] == "manual" else 6
            data["items"][i] = corrected
        elif d["op"] == "cancelItems":
            x["state"] = "canceled"
            for workflow in s.items("workflow"):
                w = workflow["data"]
                if (
                    w["brief"] == d["id"]
                    and w["row"] == x["row"]
                    and w["state"] not in ("rejected", "canceled", "draft")
                ):
                    w["state"] = "canceled"
                    for step in w["tasks"]:
                        if step["state"] == "pending":
                            step["state"] = "canceled"
                    s.save("workflow", w, workflow["id"], workflow["version"])
        else:
            require(not x["errors"], "Select valid rows only")
            x["state"] = "manual" if data["mode"] == "manual" else "ready"
            x["estimate"] = 0 if data["mode"] == "manual" else 6
    states = {x["state"] for x in data["items"]}
    data["state"] = (
        "canceled"
        if states == {"canceled"}
        else "partial"
        if states & {"invalid", "draft"}
        else "ready"
    )
    return s.save("brief", data, d["id"], d["base"])
