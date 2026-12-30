"""Offline handoff. No mail or tracking requests are made by the preview."""

from html import escape
from urllib.parse import urlsplit, urlencode, urlunsplit, unquote
import re
from PIL import ImageOps
from .core import require
from .formats import archive, png, Board


def url(value, tracking=""):
    require(re.fullmatch(r"[A-Za-z0-9:/?&=#%._~+,-]+", value), "Invalid link")
    u = urlsplit(value)
    require(
        u.scheme == "https"
        and u.hostname
        and not u.username
        and u.port in (None, 443)
        and len(value) <= 4096
        and len(u.hostname) <= 253
        and re.fullmatch(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", u.hostname
        )
        and not u.hostname.endswith((".local", ".localhost", ".internal"))
        and not re.search(r"%(?![a-fA-F0-9]{2})", value)
        and unquote(value, errors="strict").isprintable(),
        "Use a public HTTPS destination",
    )
    if tracking:
        u = u._replace(
            query="&".join(
                filter(None, [u.query, urlencode({"utm_campaign": tracking})])
            )
        )
    return urlunsplit(u)


def outreach(d, images, fmt):
    require(1 <= len(d["blocks"]) <= 20)
    accent = d.get("theme", "#126068")
    require(re.fullmatch("#[a-fA-F0-9]{6}", accent))
    email = d["kind"] == "email"
    if email:
        require(d.get("consent") is True, "Confirm outreach consent")
        unsubscribe = url(d["unsubscribe"])
    html = [
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Preview</title><body style="margin:auto;max-width:640px;padding:5%;overflow-wrap:anywhere;font:18px/1.5 sans-serif;color:#10283d">'
    ]
    plain = []
    files = {}
    for i, row in enumerate(d["blocks"]):
        require(
            all(
                isinstance(row[k], str) and row[k].strip()
                for k in ("heading", "body", "cta")
            ),
            "Complete content block",
        )
        href = url(row["url"], d.get("tracking"))
        tag = "h2" if i else "h1"
        html.append(f'<{tag} style="color:{accent}">{escape(row["heading"])}</{tag}>')
        plain.append(row["heading"])
        if row.get("asset"):
            require(row["alt"].strip(), "Add alternative text")
            name = f"images/{i}.png"
            files[name] = png(images[row["asset"]])
            html.append(
                f'<img src="{name}" alt="{escape(row["alt"])}" width="600" style="width:100%;height:auto">'
            )
            plain.append(row["alt"])
        html.append(
            f'<p>{escape(row["body"])}</p><a style="display:inline-block;background:{accent};color:white;padding:12px" href="{escape(href)}">{escape(row["cta"])}</a>'
        )
        plain.extend([row["body"], row["cta"] + " " + href])
        if d["kind"] == "ads":
            for w, h in d["sizes"]:
                require([w, h] in [[300, 250], [1200, 628], [1080, 1080], [1080, 1920]])
                board = Board((w, h), accent)
                if row.get("asset"):
                    board.picture(ImageOps.fit(images[row["asset"]], (w, h // 2)), 0, 0)
                board.text(w // 20, h * 3 // 5, row["heading"], w // 17)
                board.text(w // 20, h * 4 // 5, row["cta"], w // 24, "#7ae2d8")
                files[f"ad-{i + 1}-{w}x{h}.png"] = png(board.im)
    if email:
        html.append(f'<p><a href="{escape(unsubscribe)}">Unsubscribe</a></p>')
        plain.append("Unsubscribe " + unsubscribe)
    files["index.html"] = ("".join(html) + "</body></html>").encode()
    files["message.txt"] = "\n\n".join(plain).encode()
    return (
        archive(files)
        if fmt == "zip"
        else files["index.html" if fmt == "html" else "message.txt"]
    )
