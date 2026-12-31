"""Run one resumable preview job against an explicitly enrolled directory."""

from pathlib import Path
import base64
import hashlib
import io
import os
from PIL import Image, ImageOps
from examples.client import request


def run(root, call=request):
    def send(op, **args):
        return call(
            "worker",
            dict(op=op, version=1, region=os.getenv("STUDIO_REGION", "local"), **args),
        )

    from uuid import UUID

    reply = send("pull")
    job = reply["job"]
    cache = root / ".studio-cache"
    if cache.is_symlink():
        raise ValueError("Linked cache")
    for item in reply.get("invalidated", []):
        purge(cache, str(UUID(item["id"])))
    if not job:
        return
    data = job["data"]
    import re

    if not re.fullmatch("[a-zA-Z0-9_-]{1,80}", data["ref"]):
        raise ValueError("Invalid reference")
    path = root / data["ref"]
    if path.is_symlink():
        raise ValueError("Linked input")
    if path.exists() and (not path.is_file() or path.stat().st_size > 8000000):
        raise ValueError("Unsupported local input")
    raw = path.read_bytes() if path.exists() else None

    def digest(raw):
        return hashlib.sha256(raw).hexdigest()

    local = digest(raw) if raw else data["base"]
    if data.get("server") and not data["restricted"]:
        if (
            not re.fullmatch("[a-f0-9]{64}", data["server"])
            or not 0 < data["size"] <= 8000000
        ):
            raise ValueError("Invalid manifest")
        # Persist only nonrestricted server bytes. Each completed chunk is
        # reusable after reconnection and the final digest fences partial data.
        cache.mkdir(exist_ok=True)
        parts = []
        for offset in range(0, data["size"], 262144):
            part = cache / (str(UUID(job["id"])) + ".part." + str(offset))
            if part.is_symlink():
                raise ValueError("Linked checkpoint")
            size = min(262144, data["size"] - offset)
            if part.exists():
                if part.stat().st_size != size:
                    raise ValueError("Incomplete checkpoint")
                chunk = part.read_bytes()
            else:
                page = send("fetch", id=job["id"], offset=offset)
                chunk = base64.b64decode(page["content"], validate=True)
                if page["offset"] != offset or len(chunk) != size:
                    raise ValueError("Invalid chunk")
                preserve(part, chunk)
            parts.append(chunk)
        remote = b"".join(parts)
        if digest(remote) != data["server"]:
            raise ValueError("Digest mismatch")
        if local != data["server"]:
            preserve(root / (data["ref"] + ".server." + data["server"]), remote)
        if data.get("choice") and local == data.get("local"):
            if data["choice"] == "server":
                raw = remote
        elif local == data["base"] or raw is None or data["location"] == "cloud":
            raw = remote
    if not raw:
        raise ValueError("Missing local input")
    with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG"]) as im:
        if im.width * im.height > 24000000:
            raise ValueError("Image too large")
        if data.get("task") == "render":
            if not all(16 <= data[k] <= 4096 for k in ("width", "height")):
                raise ValueError("Unsupported render size")
            im = ImageOps.fit(
                ImageOps.exif_transpose(im),
                (data["width"], data["height"]),
                method=Image.Resampling.LANCZOS,
            )
        else:
            im.thumbnail((320, 320))
        out = io.BytesIO()
        im.convert("RGB").save(out, "PNG")
    result = digest(out.getvalue())
    receipt = send("report", id=job["id"], local=local, result=result)
    if receipt["state"] not in ("done", "conflict", "resolved"):
        raise ValueError("Output authorization expired")
    preserve(root / (data["ref"] + "." + result + ".png"), out.getvalue())
    purge(cache, str(UUID(job["id"])))
    return receipt


def purge(cache, job):
    # Never touch source, conflict copies or exported artwork.
    if not cache.is_dir():
        return
    for part in cache.glob(job + ".part.*"):
        if part.suffix[1:].isdigit() and not part.is_symlink() and part.is_file():
            part.unlink()


def preserve(path, raw):
    try:
        with path.open("xb") as f:
            f.write(raw)
    except FileExistsError:
        if path.is_symlink() or path.read_bytes() != raw:
            raise ValueError("Conflicting copy")


if __name__ == "__main__":
    print(run(Path(os.environ["STUDIO_ROOT"]).resolve(strict=True)))
