"""Draft output primitives. One display list drives both raster and vector proofs."""

import base64
import io
import re
from html import escape
from zipfile import ZipFile, ZipInfo
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageCms
from .core import require, digest


def rgb_source(raw):
    """Apply orientation and source ICC once. Untagged sources are assumed sRGB."""
    with Image.open(io.BytesIO(raw)) as source:
        im = ImageOps.exif_transpose(source)
        profile = im.info.get("icc_profile")
        if profile:
            try:
                alpha = im.convert("RGBA").getchannel("A")
                im = ImageCms.profileToProfile(
                    im if im.mode in ("CMYK", "L") else im.convert("RGB"),
                    ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                    ImageCms.createProfile("sRGB"),
                    outputMode="RGB",
                )
                im.putalpha(alpha)
            except (ImageCms.PyCMSError, OSError, ValueError):
                raise ValueError("Convert the source profile to sRGB")
        im = im.convert("RGBA")
        im.info.clear()
        return im


def png(im):
    return encode([im], "png", {})


def archive(files):
    out = io.BytesIO()
    with ZipFile(out, "w") as z:
        for name, data in sorted(files.items()):
            z.writestr(ZipInfo(name), data)
    return out.getvalue()


def encode(pages, fmt, d):
    out = io.BytesIO()
    quality = d.get("quality", 90)
    require(type(quality) is int and 1 <= quality <= 100)
    if fmt == "pdf":
        rgb = [p.convert("RGB") for p in pages]
        rgb[0].save(
            out,
            "PDF",
            save_all=True,
            append_images=rgb[1:],
            resolution=d.get("dpi", 96),
            quality=quality,
            creationDate=None,
            modDate=None,
        )
    elif fmt == "zip":
        return archive({f"{i:02}.png": png(p) for i, p in enumerate(pages, 1)})
    else:
        im = pages[0]
        require(fmt in ("png", "jpeg", "webp"))
        if fmt == "jpeg":
            im = im.convert("RGB")
        im.save(
            out,
            fmt,
            quality=quality,
            lossless=quality == 100,
            compress_level=d.get("compression", 6),
        )
    return out.getvalue()


def strip_tiles(source, width, count):
    require(source.width == width * count)
    for i in range(count):
        yield source.crop((i * width, 0, (i + 1) * width, source.height))


def rect(box, size):
    x, y, r, b = box
    require(
        all(type(n) is int for n in box)
        and 0 <= x < r <= size[0]
        and 0 <= y < b <= size[1],
        "Crop or mask outside image",
    )
    return x, y, r, b


def art(size, d, previous=None, reference=None, generated=None):
    """Offline procedural background. Never synthesizes a wordmark or headline."""
    require(
        d.get("provider", "fixture") == "fixture" or generated is not None,
        "Image provider unavailable",
    )
    w, h = size
    seed = int(
        digest(
            [
                d.get(k)
                for k in ("style", "composition", "lighting", "subject", "exclusions")
            ]
        )[:8],
        16,
    )
    zone = d.get("space", 30)
    require(type(zone) is int and 0 <= zone <= 90)
    top = h * zone // 100
    im = Image.new("RGB", size, "#112439")
    draw = ImageDraw.Draw(im)
    for i in range(14):
        x = (seed * (i + 1)) % w
        draw.ellipse(
            (x - w // 4, top + i * (h - top) // 16, x + w // 4, h + h // 3),
            fill=(25 + i * 3, 85 + seed % 65 + i * 4, 110 + i * 6),
        )
    if generated is not None:
        im.paste(generated.crop((0, top, w, h)), (0, top))
    if reference is not None:
        if d.get("crop"):
            reference = reference.crop(rect(d["crop"], reference.size))
        im.paste(ImageOps.fit(reference.convert("RGB"), (w, h - top)), (0, top))
    if previous is not None:
        require(previous.size == size, "Restore parent dimensions")
        mask = Image.new("L", size, 0 if d.get("mask") else 255)
        for key, value in (("mask", 255), ("protect", 0)):
            for box in d.get(key, []):
                mask.paste(value, rect(box, size))
        im = Image.composite(im, previous, mask)
    return im


def uri(im):
    return "data:image/png;base64," + base64.b64encode(png(im)).decode()


class Board:
    def __init__(self, size, background):
        self.im = Image.new("RGBA", size, background)
        self.draw = ImageDraw.Draw(self.im)
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{size[0]}" height="{size[1]}" viewBox="0 0 {size[0]} {size[1]}">'
        ]
        if isinstance(background, str):
            self.box((0, 0, *size), background)

    def box(self, box, color):
        x, y, w, h = box
        require(re.fullmatch("#[0-9a-fA-F]{6}", color))
        self.draw.rectangle((x, y, x + w - 1, y + h - 1), fill=color)
        self.parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}"/>'
        )

    def picture(self, im, x, y):
        self.im.alpha_composite(im.convert("RGBA"), (x, y))
        self.parts.append(
            f'<image x="{x}" y="{y}" width="{im.width}" height="{im.height}" href="{uri(im)}"/>'
        )

    def text(self, x, y, text, size, color="#ffffff", width=None):
        font = ImageFont.load_default(size=size)
        require(
            isinstance(text, str)
            and text.isprintable()
            and re.fullmatch("#[0-9a-fA-F]{6}", color)
        )
        require(
            font.getlength(text) <= (width or self.im.width - x)
            and y + size <= self.im.height,
            "Text clips. Shorten or resize.",
        )
        self.draw.text((x, y), text, font=font, fill=color, anchor="lt")
        self.parts.append(
            f'<text x="{x}" y="{y}" dominant-baseline="text-before-edge" font-family="Aileron, sans-serif" font-size="{size}" fill="{color}">{escape(text)}</text>'
        )

    def svg(self, size=None):
        if size:
            self.parts[0] = (
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{size[0]}" height="{size[1]}" viewBox="0 0 {self.im.width} {self.im.height}" preserveAspectRatio="xMidYMid meet">'
            )
        return ("".join(self.parts) + "</svg>").encode()


def carousel(d, images, checkpoint):
    w, h = d["width"], d["height"]
    rows = d["slides"]
    strip = images.get(d.get("background"))
    if d.get("tiles"):
        require(
            not strip and len(d["tiles"]) == len(rows),
            "Supply one background tile per slide",
        )
        tiles = (images[k] for k in d["tiles"])
    elif strip:
        require(strip.size == (w * len(rows), h), "Supply exact strip dimensions")
        tiles = strip_tiles(strip, w, len(rows))
    for i, row in enumerate(rows):
        checkpoint()
        board = Board((w, h), "#133448")
        if strip or d.get("tiles"):
            tile = next(tiles)
            require(tile.size == (w, h), "Supply exact tile dimensions")
            board.im.alpha_composite(tile.convert("RGBA"))
        else:
            # Sample in strip coordinates even when no full-size bitmap exists.
            for x in range(w):
                v = 60 + int(120 * (i * w + x) / (w * len(rows)))
                board.draw.line((x, 0, x, h), fill=(22, v, 143))
        if not d.get("seams"):
            color = row.get("theme", "#132336")
            board.box((0, h // 4, w, h // 4), color)
            board.box((0, h - h // 8, w, h // 8), color)
            board.text(w // 18, h // 3, row["text"], w // 20, width=w * 9 // 10)
            board.text(w // 18, h - h // 12, row["footer"], w // 32, width=w * 7 // 10)
            if i + 1 < len(rows):
                board.text(w * 4 // 5, h - h // 12, row.get("hint", "Next >"), w // 32)
            if row.get("logo"):
                board.picture(
                    ImageOps.contain(images[row["logo"]], (w // 5, h // 7)),
                    w // 18,
                    h // 20,
                )
        yield board.im
