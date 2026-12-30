"""Deterministic checks are independent from critique and adjudication."""

import re
from .core import require, pack
from .diagram import overlap
from .scene import lines
from .outreach import url


def contrast(a, b):
    def luminance(color):
        require(re.fullmatch("#[0-9a-fA-F]{6}", color), "Use a six-digit color")
        channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        return sum(
            w * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
            for w, v in zip((0.2126, 0.7152, 0.0722), channels)
        )

    lo, hi = sorted((luminance(a), luminance(b)))
    return (hi + 0.05) / (lo + 0.05)


def report(d, config):
    issues = []

    def issue(category, path, reason, blocking=True):
        issues.append(
            dict(category=category, path=path, reason=reason, blocking=blocking)
        )

    brand = config.get("brand", {})

    def scan(value, path):
        if isinstance(value, list):
            for i, v in enumerate(value):
                scan(v, path + [i])
        elif isinstance(value, dict):
            if value.get("needsEvidence") and value.get("illustrative"):
                issue(
                    "evidence",
                    path + ["claim"],
                    "Rebind the imported chart to a verified claim",
                )
            for k, v in value.items():
                if k not in ("audio", "hash"):
                    scan(v, path + [k])
        elif isinstance(value, str):
            for address in re.findall(r"[\w.+-]+@[\w.-]+\.\w+", value):
                if (
                    not brand.get("email")
                    or address.casefold() != brand["email"].casefold()
                ):
                    issue("brand", path, "Unverified email")
            if re.search(r"\b(teh|recieve|seperate|adn)\b", value, re.I):
                issue("spelling", path, "Possible misspelling", False)
            if re.search(r"\b\d+(?:\.\d+)?%", value) and not d.get("illustrative"):
                issue("evidence", path, "Verify percentage claim")

    scan(d, [])
    for i, page in enumerate(d.get("scene", {}).get("pages", [])):
        boxes = []
        for j, a in enumerate(page["layers"]):
            p = ["scene", "pages", i, "layers", j]
            x, y, w, h = a["box"]
            if min(x, y) < 0 or x + w > page["width"] or y + h > page["height"]:
                issue("geometry", p + ["box"], "Outside page")
            if a["type"] == "text":
                if a["style"].get("font") != "Studio":
                    issue("font", p + ["style", "font"], "Select licensed Studio font")
                if lines(a)[3]:
                    issue("geometry", p + ["text"], "Overflow")
                if any(overlap(a["box"], b) for b in boxes):
                    issue("overlap", p + ["box"], "Text overlaps")
                boxes.append(a["box"])
                if contrast(a["style"]["color"], d["scene"]["background"]) < (
                    3 if a["style"]["size"] >= 24 else 4.5
                ):
                    issue(
                        "accessibility", p + ["style", "color"], "Check contrast", False
                    )
    for i, row in enumerate(d.get("slides", [])):
        if contrast(row.get("theme", "#132336"), "#ffffff") < 4.5:
            issue("accessibility", ["slides", i, "theme"], "Insufficient text contrast")
        if len(row["text"]) > 40:
            issue("platform", ["slides", i, "text"], "Long headline", False)
    for i, row in enumerate(d.get("blocks", [])):
        try:
            url(row["url"])
        except ValueError:
            issue("platform", ["blocks", i, "url"], "Invalid CTA link")
        if row.get("asset") and not row.get("alt", "").strip():
            issue("accessibility", ["blocks", i, "alt"], "Missing alternative text")
    if d["kind"] == "email" and d.get("consent") is not True:
        issue("rights", ["consent"], "Consent required")
    if d["kind"] == "email":
        try:
            url(d.get("unsubscribe", ""))
        except ValueError:
            issue("rights", ["unsubscribe"], "Invalid unsubscribe link")
    if (
        d["kind"] in ("email", "landing", "ads", "deck", "document")
        and contrast(d.get("theme", "#126068"), "#ffffff") < 4.5
    ):
        issue("accessibility", ["theme"], "Insufficient contrast")
    if d["kind"] == "art" and d.get("reference") and not d.get("permission"):
        issue("rights", ["permission"], "Reference permission required")
    if d["kind"] in ("deck", "document"):
        for i, p in enumerate(d["pages"]):
            if (p.get("asset") or p.get("diagram")) and not p.get(
                "caption", ""
            ).strip():
                issue("accessibility", ["pages", i, "caption"], "Caption required")
    if d["kind"] == "video":
        if d["presenter"]["kind"] == "fictional" and d.get("disclose") is not True:
            issue("disclosure", ["disclose"], "AI disclosure required")
        for i, row in enumerate(d["shots"]):
            if not row["caption"].strip():
                issue("accessibility", ["shots", i, "caption"], "Caption required")
    quality = config.get("quality", {})
    weights = quality.get("weights", {})
    threshold = quality.get("threshold", quality.get("thresholds", {}))
    tier = "flagship" if d.get("flagship") else d.get("tier", "routine")
    require(tier in ("routine", "commercial", "flagship"))
    if isinstance(threshold, dict):
        threshold = threshold.get(tier, threshold.get("pass", 90))
    require(0 <= threshold <= 100)
    require(all(type(v) in (float, int) and 0 <= v <= 100 for v in weights.values()))
    domains = dict(
        geometry="technical",
        overlap="visual",
        accessibility="clarity",
        spelling="clarity",
        font="brand",
        disclosure="brand",
        evidence="strategy",
        rights="technical",
    )
    deductions = {}
    for item in issues:
        category = item["category"]
        domain = category if category in weights else domains.get(category, category)
        deductions[domain] = weights.get(domain, deductions.get(domain, 0) + 2)
    score = max(0, 100 - sum(deductions.values()))
    return dict(
        issues=issues,
        score=score,
        threshold=threshold,
        proposed=True,
        weights=weights,
        tier=tier,
        deductions=deductions,
        mandatory=quality.get("mandatory", []),
        deterministic="blocked"
        if score < threshold or any(x["blocking"] for x in issues)
        else "clear",
        model="unavailable",
        human="required",
        release=False,
    )


def diff(a, b, path=None):
    path = path or []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            yield from diff(a.get(k), b.get(k), path + [k])
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            yield from diff(x, y, path + [i])
    elif a != b:
        yield dict(path=path, before=pack(a)[:160], after=pack(b)[:160])
