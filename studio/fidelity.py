"""Reopen generated drafts before committing them. No external inputs or URLs."""

from io import BytesIO
from zipfile import ZipFile
from xml.etree.ElementTree import fromstring
from PIL import Image
from pypdf import PdfReader
from .core import require
import subprocess
import re
import tempfile
from pathlib import Path
from imageio_ffmpeg import get_ffmpeg_exe
from .motion import cues, captions


def decode_video(raw, fmt, d):
    """Use a seekable local file so MP4 metadata at EOF is available."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / ("movie." + ("mp4" if fmt == "proxy" else fmt))
        path.write_bytes(raw)
        proc = subprocess.run(
            [
                get_ffmpeg_exe(),
                "-hide_banner",
                "-nostdin",
                "-xerror",
                "-threads",
                "2",
                "-protocol_whitelist",
                "file",
                "-i",
                str(path),
                "-f",
                "null",
                "-",
            ],
            timeout=35,
            capture_output=True,
        )
    info = proc.stderr.decode(errors="replace")
    require(proc.returncode == 0 and "Video:" in info, "Video failed decoding")
    w, h = d["width"], d["height"]
    if fmt == "proxy":
        w, h = (480, 270) if w >= h else (270, 480)
    require(
        f"{w}x{h}" in info and ("Audio:" in info) == (fmt != "gif"),
        "Unexpected media streams",
    )
    length = re.search(r"Duration: 00:00:(\d+\.\d+)", info)
    require(
        length
        and abs(float(length[1]) - list(cues(d))[-1][1]) <= max(0.15, 1 / d["fps"]),
        "Unexpected duration",
    )
    if fmt != "gif" and d["presenter"]["kind"] == "fictional":
        require("Disclosed AI presenter" in info, "Missing disclosure metadata")


def verify(raw, fmt, d):
    require(0 < len(raw) <= 32000000, "File too large")
    stream = BytesIO(raw)
    if fmt in ("mp4", "proxy", "webm", "gif"):
        decode_video(raw, fmt, d)
    elif fmt in ("png", "jpeg", "webp", "swipe", "poster"):
        with Image.open(stream) as im:
            require(
                im.format == {"swipe": "PNG", "poster": "PNG"}.get(fmt, fmt.upper())
            )
            if fmt != "swipe":
                expected = (d["width"], d["height"])
                require(im.size == expected, "Unexpected proof dimensions")
            if d.get("alpha") and d["kind"] == "scene" and fmt == "png":
                require("A" in im.getbands())
            im.verify()
    elif fmt == "pdf":
        expected = len(d.get("scene", d).get("pages", d.get("slides", [1])))
        require(len(PdfReader(stream).pages) == expected, "Page count mismatch")
    elif fmt == "svg":
        require(fromstring(raw).tag == "{http://www.w3.org/2000/svg}svg")
    elif fmt in ("zip", "native", "docx", "pptx"):
        with ZipFile(stream) as z:
            require(z.testzip() is None)
            if fmt == "pptx":
                require(
                    sum(
                        n.startswith("ppt/slides/slide") and n.endswith(".xml")
                        for n in z.namelist()
                    )
                    == len(d["pages"])
                )
            if fmt == "docx":
                require("word/document.xml" in z.namelist())
            if fmt == "zip" and d["kind"] in ("scene", "carousel"):
                require(
                    len(z.namelist())
                    == len(d["scene"]["pages"] if "scene" in d else d["slides"])
                )
    elif fmt == "html":
        require(b"<h1" in raw and b"<script" not in raw)
    elif fmt == "vtt":
        require(raw == captions(d))
    else:
        require(fmt == "txt" and raw.decode().strip())
