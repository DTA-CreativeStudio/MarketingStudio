"""Graph coordinates and ports are expressed in the exported viewBox."""

import math
from html import escape
from PIL import ImageFont
from .core import require
from .formats import Board
from .intelligence import inspect_claim, numbers


def evidence(s, d):
    require(
        all(
            type(n["value"]) in (float, int) and 0 <= n["value"] <= 1e9
            for n in d["nodes"]
        ),
        "Use finite numeric values",
    )
    require(d["units"].strip() and d["axis"].strip(), "Label both axes")
    if d.get("illustrative") is True:
        return "Illustrative data"
    claim = s.get("claim", d["claim"])
    data = claim["data"]
    require(
        data.get("refs")
        and claim["version"] == d["version"]
        and inspect_claim(s, data)["clear"],
        "Verify source before rendering",
    )
    for n in d["nodes"]:
        suffix = "%" if d["units"].casefold() in ("percent", "%", "percentage") else ""
        require(str(n["value"]) + suffix in numbers(data["text"]), "Unsupported number")
        require(
            n["label"].strip() and n["label"].casefold() in data["text"].casefold(),
            "Unsupported category",
        )
    return "Source: " + s.get("source", data["refs"][0]["id"])["data"]["publisher"]


def overlap(a, b):
    return all(a[i] < b[i] + b[i + 2] and b[i] < a[i] + a[i + 2] for i in (0, 1))


def graph(s, d):
    nodes = d["nodes"]
    require(1 <= len(nodes) <= 12 and len(d["edges"]) <= 30)
    chart = d["template"] == "chart"
    board = Board((1080, 720), "#ffffff")
    ink = "#12283f"
    board.text(44, 30, d["legend"], 32, ink)
    boxes = {}
    alt = [d["legend"]]
    if chart:
        source = evidence(s, d)
        board.text(42, 95, d["units"], 20, ink)
        board.text(42, 654, source, 18, ink)
        board.text(460, 608, d["axis"], 18, ink)
        board.box((60, 539, 960, 3), ink)
        maximum = max(n["value"] for n in nodes)
        require(0 < maximum <= 1e9)
    for i, n in enumerate(nodes):
        key = n["id"]
        require(key not in boxes and isinstance(key, str))
        if chart:
            require(0 <= n["value"] <= maximum)
            step = 950 // len(nodes)
            h = max(1, int(360 * n["value"] / maximum))
            x, y, w = 69 + i * step, 539 - h, step - 15
            board.text(x, y - 28, str(n["value"]), 18, ink, w)
            board.text(x, 554, n["label"], 17, ink, w)
            alt.append(f"{n['label']} {n['value']} " + d["units"] + " " + source)
        else:
            x, y = n["x"], n["y"]
            w, h = 214, 76
            require(
                type(x) is type(y) is int and 0 <= x <= 1080 - w and 90 <= y <= 720 - h,
                "Node outside page",
            )
            alt.append(n["label"])
        box = (x, y, w, h)
        require(not any(overlap(box, b) for b in boxes.values()), "Collision at " + key)
        boxes[key] = box
        board.box(box, "#126068")
        if not chart:
            board.text(x + 10, y + 25, n["label"], 20, width=w - 20)

    def port(key, side):
        x, y, w, h = boxes[key]
        return dict(
            left=(x, y + h // 2),
            right=(x + w, y + h // 2),
            top=(x + w // 2, y),
            bottom=(x + w // 2, y + h),
        )[side]

    labels = []
    for e in d["edges"]:
        a, b = e["from"], e["to"]
        require(a != b and not chart)
        x, y = port(a, e.get("out", "right"))
        u, v = port(b, e.get("in", "left"))
        # Check interior intersections independently of the direction of travel.
        require(math.hypot(u - x, v - y) >= 22, "Ports too close")
        for left, top, w, h in boxes.values():
            t0, t1 = 0.0, 1.0
            for start, delta, lo, hi in (
                (x, u - x, left + 1, left + w - 1),
                (y, v - y, top + 1, top + h - 1),
            ):
                if delta == 0:
                    if not lo <= start <= hi:
                        t1 = -1
                else:
                    low, high = sorted(((lo - start) / delta, (hi - start) / delta))
                    t0, t1 = max(t0, low), min(t1, high)
            require(t0 > t1, "Edge crosses a node. Change ports or layout.")
        angle = math.atan2(v - y, u - x)
        points = [(u, v)] + [
            (round(u - 16 * math.cos(angle + t)), round(v - 16 * math.sin(angle + t)))
            for t in (-0.48, 0.48)
        ]
        board.draw.line((x, y, u, v), fill=ink, width=3)
        board.draw.polygon(points, fill=ink)
        pts = " ".join(f"{i},{j}" for i, j in points)
        board.parts.append(
            f'<line x1="{x}" x2="{u}" y1="{y}" y2="{v}" stroke="{ink}" stroke-width="3"/><polygon points="{pts}" fill="{ink}"/>'
        )
        label = e.get("label", "")
        if label:
            length = math.ceil(ImageFont.load_default(size=17).getlength(label))
            left = (x + u) // 2 + (10 if abs(v - y) > abs(u - x) else -length // 2)
            top = (y + v) // 2 - 24
            box = (left, top, length, 21)
            require(
                left >= 0
                and top >= 0
                and not any(overlap(box, z) for z in [*boxes.values(), *labels]),
                "Edge label collision",
            )
            labels.append(box)
            board.text(left, top, label, 17, ink)
        names = {n["id"]: n["label"] for n in nodes}
        alt.append(f"{names[a]} to {names[b]} {label}")
    board.parts.insert(1, "<desc>" + escape(". ".join(alt)) + "</desc>")
    return board
