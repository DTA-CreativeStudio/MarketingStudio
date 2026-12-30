"""Resolve all external references again at export and download time."""

import io
from PIL import Image, ImageOps
from .formats import rgb_source
from .core import original, require, check, sha
from .formats import Board, art, encode, carousel
from .scene import validate, render_page
from .diagram import graph, evidence
from .office import collateral
from .outreach import outreach
from .motion import timeline
from .preflight import report

FORMATS = {
    "art": "png jpeg webp",
    "scene": "png jpeg webp svg pdf zip",
    "carousel": "png jpeg webp pdf zip swipe",
    "diagram": "svg png pdf jpeg webp",
    "video": "mp4 webm gif poster vtt proxy",
    "deck": "pptx pdf png",
    "document": "docx pdf png",
    "email": "zip html txt",
    "landing": "zip html txt",
    "ads": "zip html txt",
}


def references(d):
    match d["kind"]:
        case "art":
            yield d.get("reference")
        case "scene":
            yield d["scene"]["image"]
            yield d["scene"]["logo"]
            for page in d["scene"]["pages"]:
                for a in page["layers"]:
                    if a["type"] == "asset":
                        yield a["asset"]
        case "carousel":
            yield from d.get("tiles", [])
            yield d.get("background")
            for row in d["slides"]:
                yield row.get("logo")
        case "video":
            yield d["presenter"].get("asset")
            yield d.get("logo")
            for row in d["shots"]:
                yield row.get("asset")
        case "document" | "deck":
            for row in d["pages"]:
                yield row.get("asset")
        case "email" | "ads" | "landing":
            for row in d["blocks"]:
                yield row.get("asset")


def inspect(s, d):
    kind = d["kind"]
    require(kind in FORMATS and 0 < len(d["title"].strip()) <= 120)
    require(len(d.get("include", [])) <= 9)
    for ref in d.get("include", []):
        require(set(ref) == {"id", "version"} and type(ref["version"]) is int)
        s.get("draft", ref["id"], ref["version"])
    w, h = d["width"], d["height"]
    require(all(type(x) is int and 160 <= x <= 4096 for x in (w, h)))
    require(
        d.get("font", "Studio") == "Studio",
        "Only the bundled font is licensed for draft proofs",
    )
    require(type(d.get("compression", 6)) is int and 0 <= d.get("compression", 6) <= 9)
    for key in ("pages", "slides", "shots", "blocks", "nodes", "sizes"):
        if key in d:
            require(isinstance(d[key], list) and 1 <= len(d[key]) <= 20)
    require(
        w
        * h
        * max(
            len(d.get(k, []))
            for k in ("pages", "slides", "shots", "blocks", "nodes", "sizes")
        )
        <= (64_000_000 if kind == "carousel" and d.get("tiles") else 24_000_000)
        or kind == "video"
    )
    require(w * h <= 16_000_000)
    if kind == "ads":
        require(len(d["sizes"]) * len(d["blocks"]) <= 12)
    if kind == "art":
        require(len(d.get("mask", [])) + len(d.get("protect", [])) <= 100)
        require(
            not d.get("reference") or d.get("permission") is True,
            "Confirm reference permission",
        )
        require(
            d.get("provider", "fixture") in ("fixture", "local"), "Provider unavailable"
        )
        if d.get("provider") == "local":
            from .model_bridge import enabled

            require(enabled("image") and not s.private, "Provider unavailable")
            require(
                not d.get("reference"),
                "Local generation takes text only. Apply references in a subsequent masked edit.",
            )
    if kind == "scene":
        validate(s.t, s.b, d["scene"])
        require(
            w * h * len(d["scene"]["pages"]) <= 24_000_000, "Reduce output dimensions"
        )
        require(sum(p["width"] * p["height"] for p in d["scene"]["pages"]) <= 24000000)
    if kind == "video":
        require(len(d["shots"]) <= 12 and w * h <= 2073600)
        require(
            d["presenter"]["kind"] in ("fictional", "real")
            and d["presenter"]["name"].strip()
        )
        if d["presenter"]["kind"] == "real":
            require(d["presenter"].get("asset"), "Choose an approved presenter")
        if d.get("reveal"):
            require(
                d.get("flagship") is True and d.get("logo"),
                "Reveal requires a flagship logo",
            )
    if kind == "carousel" and d.get("tiles"):
        require(
            len(d["tiles"]) == len(d["slides"])
            and all(d["tiles"])
            and not d.get("background"),
            "Select one background tile per slide",
        )
    if kind == "diagram":
        require(d["template"] in ("process", "architecture", "comparison", "chart"))
        require(
            not any("value" in n for n in d["nodes"])
            or d.get("illustrative") is True
            or d["template"] == "chart",
            "Bind values to a chart",
        )
    ids = set(references(d)) - {None, ""}
    require(len(ids) <= (40 if kind == "carousel" else 16))
    assets = {}
    pixels = 0
    for key in ids:
        a = original(s.t, s.b, key)
        check(sha(a["bytes"]) == a["hash"])
        if (
            kind == "video"
            and d["presenter"].get("asset") == key
            and d["presenter"]["kind"] == "real"
        ):
            check(a["rights"].get("presenter") is True)
        if kind == "art":
            check(
                not a["rights"].get("restricted")
                and a["rights"].get("reference", True) is True
            )
        if kind == "video" and d.get("reveal") and key == d.get("logo"):
            from .assets import check_logo

            check_logo(a["bytes"])
        assets[key] = a["bytes"]
        with Image.open(io.BytesIO(a["bytes"])) as im:
            pixels += im.width * im.height
        require(pixels <= (80000000 if kind == "carousel" else 48000000))
    for row in [d, *d.get("shots", []), *d.get("pages", [])]:
        g = row.get("diagram") or row
        if g.get("template") == "chart":
            evidence(s, g)
    return assets


def render(s, d, fmt, checkpoint, previous=None, usage=None):
    kind = d["kind"]
    require(fmt in FORMATS[kind].split())
    check(report(d, s.policy(s.active).get("config", {}))["deterministic"] == "clear")
    raw = inspect(s, d)

    # Decode a requested tile on demand. Scene rendering reads raw originals.
    class Originals(dict):
        def __getitem__(self, k):
            return rgb_source(raw[k])

        def get(self, k, default=None):
            return self[k] if k in raw else default

    images = Originals.fromkeys(raw)
    size = d["width"], d["height"]
    page = d.get("page", 0)
    require(type(page) is int and page >= 0)
    all_pages = fmt in ("zip", "pdf")
    if kind == "art":
        ref = images.get(d.get("reference"))
        if ref and not d.get("acceptLowDetail"):
            from .formats import rect

            detail = ref.crop(rect(d["crop"], ref.size)) if d.get("crop") else ref
            require(
                detail.width >= size[0]
                and detail.height >= size[1] * (1 - d.get("space", 30) / 100),
                "Low resolution. Replace or acknowledge.",
            )
        generated = None
        if d.get("provider") == "local":
            from .model_bridge import generate

            generated, meta = generate(d, [s.t, s.b, d])
            if usage is not None:
                usage.append(meta)
        pages = [art(size, d, previous, ref, generated)]
    elif kind == "scene":
        scene = d["scene"]
        pages = []
        for i, p in enumerate(scene["pages"]):
            if not all_pages and i != page:
                continue
            alpha = d.get("alpha") is True
            require(not alpha or fmt in ("png", "webp", "svg"), "Disable transparency")
            for a in p["layers"]:
                if a["type"] == "asset" and not d.get("acceptLowDetail"):
                    w, h = a["box"][2:]
                    im = images[a["asset"]]
                    require(
                        (im.width >= w and im.height >= h)
                        or (a["role"] == "logo" and (im.width >= w or im.height >= h)),
                        "Low resolution. Replace or acknowledge.",
                    )
            vector = (
                Board((p["width"], p["height"]), None if alpha else scene["background"])
                if fmt == "svg"
                else None
            )
            im = render_page(scene, raw, checkpoint, i, alpha, vector)
            if vector:
                return vector.svg(size)
            if im.size != size:
                im = ImageOps.pad(
                    im,
                    size,
                    method=Image.Resampling.LANCZOS,
                    color=None if alpha else scene["background"],
                )
            pages.append(im)
    elif kind == "carousel":
        if fmt == "swipe":
            w, h = size
            width = min(480, w, round(650 * w / h))
            height = round(width * h / w)
            strip = Image.new("RGB", (width * len(d["slides"]), height))
            for i, im in enumerate(carousel(d, images, checkpoint)):
                strip.paste(im.resize((width, height)), (i * width, 0))
            return encode([strip], "png", {})
        pages = [
            im
            for i, im in enumerate(carousel(d, images, checkpoint))
            if all_pages or i == page
        ]
    elif kind == "diagram":
        board = graph(s, d)
        if fmt == "svg":
            return board.svg(size)
        pages = [ImageOps.pad(board.im, size, color="white")]
    elif kind == "video":
        return timeline(s, d, images, fmt, checkpoint, usage)
    elif kind in ("deck", "document"):
        return collateral(s, d, images, fmt)
    else:
        return outreach(d, images, fmt)
    require(pages, "Select an existing page")
    return encode(pages, fmt, d | dict(dpi=96))
