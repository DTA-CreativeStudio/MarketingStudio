"""Scene v2. The original image and logo anchors remain for v1 foreign keys."""

from PIL import Image, ImageOps, ImageDraw, ImageFont
from .core import require, uid, original, digest, check, one
import re
import io
import copy
import math

SIZES = [
    [1080, 1350],
    [1080, 1080],
    [1080, 1920],
    [1920, 1080],
    [1600, 900],
    [1280, 720],
]
TEMPLATES = {
    "Executive statement": 0.38,
    "Industry problem": 0.32,
    "Education": 0.42,
    "Verified statistic": 0.45,
    "Before/after": 0.28,
    "Service promotion": 0.34,
    "Carousel": 0.36,
    "Video cover": 0.4,
}


def presets(policy):
    config = policy.get("config", {})
    return dict(
        styles=config.get("styles", ["Classic"]),
        themes={
            k: v
            for k, v in config.get(
                "themes",
                {
                    "dark": dict(background="#19372f", text="#ffffff"),
                    "light": dict(background="#ffffff", text="#19372f"),
                },
            ).items()
            if k in ("dark", "light")
        },
        sizes=list(config.get("formats", {}).values()) or SIZES,
        templates=list(TEMPLATES),
    )


def image_size(raw):
    with Image.open(io.BytesIO(raw)) as im:
        return im.size


def layer(role, rect, **fields):
    return dict(
        id=uid(),
        role=role,
        type="asset" if role in ("image", "logo") else "text",
        box=rect,
        locked=False,
        group="",
        rotation=0,
        clip=True,
        constraints={},
        style={},
        **fields,
    )


def migrate(s, scene):
    if "pages" in scene:
        validate(s.t, s.b, scene)
        return copy.deepcopy(scene)
    from .core import validate_scene

    hashes = validate_scene(s.t, s.b, scene)
    bg = Image.new("RGB", (1, 1), scene["background"])
    ink = "#ffffff" if bg.convert("L").getpixel((0, 0)) < 145 else "#111111"
    layers = []
    for role, box in (
        ("logo", [62, 50, 200, 116]),
        ("image", [62, 540, 956, 670]),
        ("text", [62, 175, 950, 340]),
        ("footer", [62, 1250, 950, 55]),
    ):
        if role in hashes:
            layers.append(
                layer(role, box, asset=scene[role], hash=hashes[role], crop=[0.5, 0.5])
            )
        else:
            a = layer(role, box, text=scene[role])
            a["style"] = dict(
                size=34 if role == "footer" else 86, color=ink, font="Studio"
            )
            while a["style"]["size"] > 12 and lines(a)[3]:
                a["style"]["size"] -= 2
            layers.append(a)
    return scene | dict(
        schemaVersion="2.0",
        provenance=dict(origin=digest(scene)),
        pages=[dict(id=uid(), width=1080, height=1350, layers=layers)],
    )


def color(v):
    require(re.fullmatch("#[0-9A-Fa-f]{6}", v))


def validate(t, b, scene):
    require(
        scene["schemaVersion"] == "2.0"
        and 1 <= len(scene["pages"]) <= 24
        and isinstance(scene["provenance"], dict)
    )
    color(scene["background"])
    policy = scene["provenance"].get("policy")
    protected = ""
    if policy:
        model = one(
            "SELECT data FROM policy WHERE t=%s AND b=%s AND id=%s", t, b, policy
        )["data"]
        brand = model.get("config", {}).get("brand", {})
        protected = "   ".join(brand[k] for k in ("website", "email") if k in brand)
    ids = set()
    hashes = {k: original(t, b, scene[k])["hash"] for k in ("logo", "image")}
    cache = {scene[k]: v for k, v in hashes.items()}
    for p in scene["pages"]:
        require(p["id"] and p["id"] not in ids)
        ids.add(p["id"])
        require(
            all(type(p[k]) is int and 64 <= p[k] <= 4096 for k in ("width", "height"))
            and 1 <= len(p["layers"]) <= 100
        )
        if protected:
            contacts = [a for a in p["layers"] if a["role"] == "footer"]
            require(
                len(contacts) == 1
                and contacts[0]["text"] == protected
                and contacts[0]["locked"],
                "Keep the approved contact details",
            )
        area = 0
        for a in p["layers"]:
            require(isinstance(a["id"], str) and a["id"] and a["id"] not in ids)
            ids.add(a["id"])
            require(
                len(a["box"]) == 4
                and all(type(n) is int and abs(n) <= 4096 for n in a["box"])
                and min(a["box"][2:]) > 0
            )
            area += a["box"][2] * a["box"][3]
            require(
                area <= 48000000
                and -360 <= a["rotation"] <= 360
                and isinstance(a["group"], str)
            )
            require(
                isinstance(a["role"], str)
                and isinstance(a["constraints"], dict)
                and type(a["locked"]) is bool
                and type(a["clip"]) is bool
            )
            for axis in ("horizontal", "vertical"):
                require(
                    a["constraints"].get(axis, "start")
                    in ("start", "end", "center", "stretch", "scale")
                )
            if a["role"] in ("image", "logo"):
                require(a["type"] == "asset" and a["asset"] == scene[a["role"]])
            if a["role"] in ("text", "footer", "cta"):
                require(a["type"] == "text")
            style = a["style"]
            color(style.get("color", "#ffffff"))
            if a["type"] == "asset":
                if a["asset"] not in cache:
                    require(len(cache) < 16)
                    cache[a["asset"]] = original(t, b, a["asset"])["hash"]
                require(
                    cache[a["asset"]] == a["hash"]
                    and len(a["crop"]) == 2
                    and all(0 <= v <= 1 for v in a["crop"]),
                    "Missing or changed original",
                )
                hashes[a["id"]] = a["hash"]
            elif a["type"] == "text":
                require(
                    isinstance(a["text"], str)
                    and len(a["text"]) <= 2000
                    and type(style["size"]) is int
                    and 8 <= style["size"] <= 240
                )
                for run in a.get("runs", []):
                    require(isinstance(run["text"], str))
                    color(run["color"])
                if "runs" in a:
                    require("".join(r["text"] for r in a["runs"]) == a["text"])
            else:
                require(
                    a["type"] == "path"
                    and 2 <= len(a["points"]) <= 1024
                    and all(
                        len(pt) == 2 and all(0 <= v <= 1 for v in pt)
                        for pt in a["points"]
                    )
                )
    return hashes


def lines(a):
    w, h = a["box"][2:]
    font = ImageFont.load_default(size=a["style"]["size"])
    rows = []
    for para in a["text"].split("\n"):
        current = ""
        for word in para.split(" "):
            # Hard-wrap unbroken headlines while preserving exact contact strings.
            if a["role"] == "text" and font.getlength(word) > w:
                if current:
                    rows.append(current)
                    current = ""
                for char in word:
                    if current and font.getlength(current + char) > w:
                        rows.append(current)
                        current = ""
                    current += char
                continue
            candidate = (current + " " + word) if current else word
            if current and font.getlength(candidate) > w:
                rows.append(current)
                current = word
            else:
                current = candidate
        rows.append(current)
    step = round(a["style"]["size"] * 1.25)
    return (
        rows,
        font,
        step,
        step * len(rows) > h or any(font.getlength(row) > w for row in rows),
    )


def anchor(box, old, new, constraints):
    # Custom layers can pin either edge, keep center offsets or scale with a page.
    box = list(box)
    for axis, key in enumerate(("horizontal", "vertical")):
        rule = constraints.get(key, "start")
        delta = new[axis] - old[axis]
        if rule == "end":
            box[axis] += delta
        if rule == "center":
            box[axis] += round(delta / 2)
        if rule == "stretch":
            box[axis + 2] = max(1, box[axis + 2] + delta)
        if rule == "scale":
            ratio = new[axis] / old[axis]
            box[axis] = round(box[axis] * ratio)
            box[axis + 2] = max(1, round(box[axis + 2] * ratio))
    return box


def layout(s, d):
    scene = migrate(s, d["scene"])
    policy = s.policy(d.get("policy") or s.active)
    options = presets(policy)
    w, h = d["size"]
    require([w, h] in options["sizes"] and d["style"] in options["styles"])
    theme = options["themes"][d["theme"]]
    scene["background"] = theme["background"]
    scene["provenance"].update(
        template=d["template"],
        theme=d["theme"],
        style=d["style"],
        policy=d.get("policy") or s.active,
    )
    idx = options["styles"].index(d["style"])
    brand = policy.get("config", {}).get("brand", {})
    footer = "   ".join(brand[k] for k in ("website", "email") if k in brand)
    grid = 8
    margin = round(min(w, h) * 0.06 / grid) * grid
    inner = w - margin * 2
    warnings = []
    for page in scene["pages"]:
        old = (page["width"], page["height"])
        page.update(width=w, height=h)
        roles = {a["role"] for a in page["layers"]}
        require(
            {"image", "text", "footer", "logo"} <= roles,
            "Restore missing template slots first",
        )
        if not any(a["role"] == "cta" for a in page["layers"]):
            page["layers"].append(
                layer("cta", [0, 0, 1, 1], text=brand.get("primaryCTA", "Learn more"))
            )
        split = round(h * TEMPLATES[d["template"]] / grid) * grid
        wide = w > h
        boxes = dict(
            logo=[margin, margin, inner // 5, round(h * 0.09)],
            text=[
                margin,
                round(0.2 * h),
                inner // 2 if wide else inner,
                round(h * 0.45) if wide else split - round(h * 0.1),
            ],
            image=[
                w // 2 + grid if wide else margin,
                margin if wide else split + round(0.12 * h),
                inner // 2 - grid if wide else inner,
                round(h * 0.66) if wide else round(0.66 * h) - split,
            ],
            cta=[margin, round(0.8 * h), inner, round(0.07 * h)],
            footer=[margin, round(0.89 * h), inner, round(0.05 * h)],
        )
        # Landscape compositions use the same editorial emphasis as portrait.
        # Keep a gutter between art and copy even after snapping to the grid.
        if wide:
            copy_width = round(inner * (0.15 + TEMPLATES[d["template"]]) / grid) * grid
            boxes["text"][2] = copy_width - grid
            boxes["image"][0] = margin + copy_width + grid
            boxes["image"][2] = inner - copy_width - grid
        if d["template"] in ("Industry problem", "Video cover"):
            if wide:
                boxes["image"][0] = margin
                boxes["text"][0] = w - margin - boxes["text"][2]
                boxes["logo"][0] = boxes["text"][0]
            else:
                boxes["image"][1] = round(h * 0.2)
                boxes["text"][1] = round(h * 0.78) - boxes["text"][3]
        if d["template"] == "Service promotion":
            boxes["cta"][1] = round(0.79 * h)
            boxes["cta"][3] = round(0.09 * h)
        for a in page["layers"]:
            role = a["role"]
            if role == "footer" and footer:
                a.update(text=footer, locked=True)
                a.pop("runs", None)
                scene["footer"] = footer
            if role not in boxes or a.get("override"):
                a["box"] = anchor(a["box"], old, (w, h), a["constraints"])
            if role in boxes and not a.get("override"):
                a["box"] = [round(v / grid) * grid for v in boxes[role]]
                if role == "logo":
                    ow, oh = image_size(original(s.t, s.b, a["asset"])["bytes"])
                    ratio = min(a["box"][2] / ow, a["box"][3] / oh)
                    a["box"][2:] = [max(1, round(n * ratio)) for n in (ow, oh)]
                if a["type"] == "text":
                    a["style"].update(
                        color=theme["text"],
                        font=d.get("font", "Studio"),
                        size=round(
                            min(w, h)
                            * dict(text=0.082 - idx * 0.004, footer=0.026, cta=0.04)[
                                role
                            ]
                        ),
                    )
                    while a["style"]["size"] > 16 and lines(a)[3]:
                        a["style"]["size"] -= 2
            left, top, width, height = a["box"]
            if role == "logo":
                ow, oh = image_size(original(s.t, s.b, a["asset"])["bytes"])
                if abs(width * oh - height * ow) > max(ow, oh):
                    warnings.append("logo frame differs from original ratio")
            theta = math.radians(a["rotation"])
            dx = (
                abs(width * math.cos(theta)) + abs(height * math.sin(theta)) - width
            ) / 2
            dy = (
                abs(height * math.cos(theta)) + abs(width * math.sin(theta)) - height
            ) / 2
            if (
                min(left - dx, top - dy, w - left - width - dx, h - top - height - dy)
                < margin - grid
            ):
                warnings.append(role + " outside safe zone")
            if a["type"] == "text":
                if a["style"].get("font") != "Studio":
                    warnings.append(role + " missing font")
                if lines(a)[3]:
                    warnings.append(role + " overflow")
    validate(s.t, s.b, scene)
    return dict(scene=scene, warnings=warnings, grid=grid, safe=margin)


def templates(s, d):
    if d["op"] == "approveTemplate":
        s.allow("review")
        r = s.get("template", d["id"])
        check(s.user != r["actor"])
        x = r["data"]
        validate(s.t, s.b, x["scene"])
        if x["scene"]["provenance"].get("template") == "Verified statistic":
            from .intelligence import inspect_claim

            require(x.get("claim"), "Attach a verified statistic")
            claim = s.get("claim", x["claim"]["id"])
            require(
                claim["version"] == x["claim"]["version"]
                and inspect_claim(s, claim["data"])["clear"],
                "Reverify the statistic",
            )
        require(not x["warnings"] and x["state"] == "draft")
        return s.save(
            "template",
            x | dict(state="approved", snapshot=digest(x["scene"])),
            r["id"],
            d["base"],
        )
    s.allow("edit")
    if d["op"] == "migrate":
        return dict(scene=migrate(s, d["scene"]))
    result = layout(s, d)
    if d["op"] == "template":
        require(d["title"].strip())
        if d["template"] == "Verified statistic" and d.get("claim"):
            from .intelligence import inspect_claim, numbers

            r = s.get("claim", d["claim"])
            require(inspect_claim(s, r["data"])["clear"] and numbers(r["data"]["text"]))
            require(
                all(
                    any(a.get("text") == r["data"]["text"] for a in pg["layers"])
                    for pg in result["scene"]["pages"]
                ),
                "Use the exact verified claim",
            )
            result["claim"] = dict(id=r["id"], version=r["version"])
        return s.save(
            "template",
            result | dict(title=d["title"], state="draft"),
            d.get("id"),
            d.get("base"),
        )
    return result


def proof(t, b, scene, index):
    validate(t, b, scene)
    require(type(index) is int and 0 <= index < len(scene["pages"]))
    assets = {
        a["asset"] for a in scene["pages"][index]["layers"] if a["type"] == "asset"
    }
    images = {id: original(t, b, id)["bytes"] for id in assets}
    result = render_page(scene, images, lambda: None, index)
    result.thumbnail((1400, 1400))
    raw = io.BytesIO()
    result.save(raw, "PNG")
    return raw.getvalue()


def render_page(scene, images, checkpoint, index=0, alpha=False, vector=None):
    p = scene["pages"][index]
    canvas = Image.new(
        "RGBA", (p["width"], p["height"]), None if alpha else scene["background"]
    )
    for a in p["layers"]:
        checkpoint()
        x, y, w, h = a["box"]
        tile = Image.new("RGBA", (w, h))
        draw = ImageDraw.Draw(tile)
        color = a["style"].get("color", "#ffffff")
        if a["type"] == "asset":
            from .formats import rgb_source

            im = rgb_source(images[a["asset"]])
            if a["role"] == "logo":
                logo = ImageOps.contain(im, (w, h))
                tile.alpha_composite(
                    logo,
                    (
                        round((w - logo.width) * a["crop"][0]),
                        round((h - logo.height) * a["crop"][1]),
                    ),
                )
            else:
                tile = ImageOps.fit(im, (w, h), centering=tuple(a["crop"]))
        elif a["type"] == "path":
            draw.polygon([(u * w, v * h) for u, v in a["points"]], fill=color)
        else:
            rows, font, step, _ = lines(a)
            colors = [run["color"] for run in a.get("runs", []) for _ in run["text"]]
            pos = 0
            for i, line in enumerate(rows):
                if colors:
                    # A hard line break consumes no extra character. Locate
                    # the actual run instead of assuming a space per row.
                    pos = a["text"].find(line, pos)
                    require(pos >= 0, "Invalid rich text run")
                    for n, char in enumerate(line):
                        draw.text(
                            (font.getlength(line[:n]), i * step),
                            char,
                            font=font,
                            fill=colors[pos + n],
                        )
                else:
                    draw.text((0, i * step), line, font=font, fill=color)
                pos += len(line)
        if a["rotation"]:
            tile = tile.rotate(-a["rotation"], expand=not a["clip"])
            x += (w - tile.width) // 2
            y += (h - tile.height) // 2
        canvas.alpha_composite(tile, (x, y))
        if vector:
            if a["type"] == "asset":
                vector.picture(tile, x, y)
                continue
            x, y = a["box"][:2]
            if a["rotation"]:
                vector.parts.append(
                    f'<g transform="rotate({float(a["rotation"])} {x + w / 2} {y + h / 2})">'
                )
            if a["type"] == "path":
                pts = " ".join(f"{x + u * w},{y + v * h}" for u, v in a["points"])
                vector.parts.append(f'<polygon points="{pts}" fill="{color}"/>')
            else:
                from html import escape

                cursor = 0
                for i, line in enumerate(rows):
                    if not line:
                        continue
                    content = escape(line)
                    if colors:
                        cursor = a["text"].index(line, cursor)
                        content = "".join(
                            f'<tspan fill="{colors[cursor + j]}">{escape(char)}</tspan>'
                            for j, char in enumerate(line)
                        )
                        cursor += len(line)
                    vector.parts.append(
                        f'<text x="{x}" y="{y + i * step + font.getmetrics()[0]}" font-family="Aileron,sans-serif" font-size="{a["style"]["size"]}" fill="{color}" textLength="{font.getlength(line)}" lengthAdjust="spacingAndGlyphs" xml:space="preserve">{content}</text>'
                    )
            if a["rotation"]:
                vector.parts.append("</g>")
    return canvas if alpha else canvas.convert("RGB")
