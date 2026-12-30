import io
import warnings
from PIL import Image, ImageOps
from .storage import DatabaseStore
from .core import one, require, sha, pack, allowed


def upload(t, b, id, raw, user=None):
    require(0 < len(raw) <= 8_000_000, "file size")
    session = one(
        "SELECT id,rights FROM asset WHERE t=%s AND b=%s AND id=%s AND (uploader IS NULL OR uploader=%s) AND state='quarantine' AND created>now()-interval '1 hour' FOR UPDATE",
        t,
        b,
        id,
        user,
    )
    require(allowed(session["rights"]), "Expired or revoked upload")
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            im = Image.open(io.BytesIO(raw), formats=["JPEG", "PNG"])
            require(
                im.width * im.height <= 16000000
                and not getattr(im, "is_animated", False)
            )
            im.load()
            preview = ImageOps.exif_transpose(im).convert("RGBA")
            preview.thumbnail((360, 360))
            out = io.BytesIO()
            preview.save(out, "PNG")
        except (OSError, Warning, Image.DecompressionBombError):
            raise ValueError("invalid image")
    h = sha(raw)
    DatabaseStore.put(t, h, raw, out.getvalue())
    return one(
        "UPDATE asset SET hash=%s,state='ready' WHERE t=%s AND b=%s AND id=%s RETURNING id,hash",
        h,
        t,
        b,
        id,
    )


def start(t, b, d, user=None):
    require(isinstance(d["name"], str) and d["name"].strip())
    require(allowed(d["rights"]), "rights incomplete or expired")
    if d.get("parent"):
        one("SELECT id FROM asset WHERE t=%s AND b=%s AND id=%s", t, b, d["parent"])
    return one(
        "INSERT INTO asset(t,b,name,rights,tags,parent,uploader) VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING id",
        t,
        b,
        d["name"][:120],
        pack(d["rights"]),
        d.get("tags", "")[:300],
        d.get("parent"),
        user,
    )


def check_logo(raw):
    # Check the original alpha channel without transcoding or recolouring it.
    with Image.open(io.BytesIO(raw)) as im:
        low, high = im.convert("RGBA").getchannel("A").getextrema()
        require(
            low < 255 and high > 0,
            "Expected a transparent original with visible artwork",
        )


def bind_logos(t, b, logos):
    from .core import original

    manifest = {}
    for key in ("light", "dark", "icon"):
        if key not in logos:
            manifest[key] = {"status": "unresolved"}
            continue
        row = original(t, b, logos[key])
        check_logo(row["bytes"])
        with Image.open(io.BytesIO(row["bytes"])) as image:
            manifest[key] = dict(
                status="validated",
                asset=row["id"],
                hash=row["hash"],
                width=image.width,
                height=image.height,
                pixels=sha(image.convert("RGBA").tobytes()),
            )
    require(
        len({m["hash"] for m in manifest.values() if "hash" in m}) == len(logos),
        "Duplicate logo content",
    )
    return manifest
