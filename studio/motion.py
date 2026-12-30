"""Local storyboard renderer. Only generated filenames reach FFmpeg."""

import base64
import io
import os
import subprocess
import tempfile
import wave
from html import escape
from .core import digest
from pathlib import Path
from PIL import Image, ImageOps
from imageio_ffmpeg import get_ffmpeg_exe
from .core import require
from .formats import Board, png
from .diagram import graph


def cues(d):
    elapsed = 0
    for row in d["shots"]:
        require(
            all(
                type(v) is int and 0 <= v <= 45
                for v in (row["seconds"], row.get("trim", 0), row.get("trimEnd", 0))
            )
        )
        length = row["seconds"] - row.get("trim", 0) - row.get("trimEnd", 0)
        require(type(length) is int and 1 <= length <= 12 and elapsed + length <= 45)
        yield elapsed, elapsed + length, row
        elapsed += length


def subtitles(d):
    shots = list(cues(d))
    if "subtitles" not in d:
        return [(a, b, r["caption"]) for a, b, r in shots]
    require(1 <= len(d["subtitles"]) <= 120)
    result = []
    end = 0
    for cue in d["subtitles"]:
        a, b = cue["start"], cue["end"]
        require(
            end <= a < b <= shots[-1][1] and cue["text"].strip(),
            "Check subtitle timing",
        )
        result.append((a, b, cue["text"]))
        end = b
    return result


def provenance(d):
    shots = list(cues(d))
    require(shots)
    return dict(
        transcript=[
            dict(start=a, end=b, text=r.get("script", r["caption"]))
            for a, b, r in shots
        ],
        captions=subtitles(d),
        profile=digest(d["presenter"]),
        voice=d.get("voice", "silent"),
        language=d.get("language", "Neutral English"),
        appearance=d["presenter"].get("asset") or "fixture",
        disclosure=d.get("disclose", False),
        permission="asset consent checked"
        if d["presenter"]["kind"] == "real"
        else "fictional",
        audio=d.get("audioPermission", "") if d.get("audio") else "none",
    )


def captions(d):
    def stamp(n):
        return f"00:00:{n:06.3f}"

    return (
        "WEBVTT\n\n"
        + "\n\n".join(
            f"{stamp(a)} --> {stamp(b)}\n{escape(text)}" for a, b, text in subtitles(d)
        )
        + "\n"
    ).encode()


def zoom(row, t):
    """Interpolate normalized keyframes in source time, including trimmed clips."""
    first, last = row.get("zoom", [1, 1])
    keys = row.get("keyframes", [dict(at=0, scale=first), dict(at=1, scale=last)])
    require(2 <= len(keys) <= 40 and keys[0]["at"] == 0 and keys[-1]["at"] == 1)
    require(
        all(1 <= k["scale"] <= 2 for k in keys)
        and all(a["at"] < b["at"] for a, b in zip(keys, keys[1:])),
        "Invalid keyframes",
    )
    for a, b in zip(keys, keys[1:]):
        if t <= b["at"]:
            p = (t - a["at"]) / (b["at"] - a["at"])
            if row.get("ease") != "linear":
                p = p * p * (3 - 2 * p)
            return a["scale"] + p * (b["scale"] - a["scale"])
    return keys[-1]["scale"]


def timeline(s, d, images, fmt, checkpoint, usage=None):
    shots = list(cues(d))
    track = subtitles(d)
    controls = d.get("tracks", {})
    profile = d["presenter"]
    ai = profile["kind"] == "fictional"
    require(
        profile["kind"] in ("fictional", "real") and (not ai or d["disclose"] is True),
        "AI disclosure required",
    )
    require(ai or profile.get("asset") in images, "Presenter consent required")
    require(not d.get("reveal") or (d["flagship"] is True and d["logo"] in images))
    require(1 <= len(shots) <= 12 and d["outro"].strip())
    if fmt == "vtt":
        return captions(d)
    face_image = None
    if profile.get("adapter") == "local":
        from .model_bridge import call

        require(
            ai and not profile.get("asset") and not s.private,
            "Use the local presenter only for fictional profiles",
        )
        checkpoint()
        result, meta = call(
            "presenter",
            dict(
                fictional=True,
                appearance=profile["appearance"],
                profile=digest(profile),
            ),
            [s.t, s.b],
        )
        with Image.open(
            io.BytesIO(base64.b64decode(result["png"], validate=True)), formats=["PNG"]
        ) as im:
            require(im.width * im.height <= 4000000 and not im.is_animated)
            face_image = im.convert("RGBA")
        if usage is not None:
            usage.append(meta)
    w, h = d["width"], d["height"]
    fps = d["fps"]
    require(
        fps in (6, 12, 24, 25, 30)
        and w % 2 == h % 2 == 0
        and w * h * fps * shots[-1][1] <= 500_000_000
    )
    if fmt == "proxy":
        w, h = (480, 270) if w >= h else (270, 480)
        fmt = "mp4"

    def still(row):
        board = Board((w, h), "#10283d")
        if row.get("asset") and controls.get("broll", True):
            board.picture(ImageOps.fit(images[row["asset"]], (w, h)), 0, 0)
        if row.get("diagram") and controls.get("overlays", True):
            pic = ImageOps.contain(
                graph(s, row["diagram"]).im, (w * 9 // 10, h * 3 // 5)
            )
            board.picture(pic, (w - pic.width) // 2, h // 7)
        elif row["kind"] == "presenter":
            r = min(w, h) // 7
            if face_image is not None or profile.get("asset"):
                face = ImageOps.contain(
                    face_image or images[profile["asset"]], (w, h * 3 // 5)
                )
                board.picture(face, (w - face.width) // 2, h // 8)
            else:
                # Stylized synthetic avatar, never an imitation of a real person.
                x, y = w // 2, h // 3
                board.draw.rounded_rectangle(
                    (x - 2 * r, y + r, x + 2 * r, y + 4 * r), r, "#247d83"
                )
                board.draw.ellipse((x - r, y - r, x + r, y + r), "#854f39")
                board.draw.pieslice((x - r, y - r, x + r, y + r), 180, 360, "#251d21")
                for dx in (-r // 3, r // 3):
                    board.draw.ellipse((x + dx - 3, y + 3, x + dx + 3, y + 9), "white")
                board.draw.arc(
                    (x - r // 3, y + r // 4, x + r // 3, y + r // 2), 0, 180, "white", 2
                )
        return board.im

    def frame(row, im, progress, previous, last, instant=0):
        trim = row.get("trim", 0)
        z = zoom(
            row,
            (trim + progress * (row["seconds"] - trim - row.get("trimEnd", 0)))
            / row["seconds"],
        )
        board = Board((w, h), "#10283d")
        board.im.paste(
            im.resize(
                (w, h),
                box=(
                    (w - w / z) / 2,
                    (h - h / z) / 2,
                    (w + w / z) / 2,
                    (h + h / z) / 2,
                ),
            )
        )
        if previous is not None and row.get("transition") == "fade" and progress < 0.2:
            board.im.paste(Image.blend(previous, board.im, progress * 5))
        board.box((0, 0, w, h // 9), "#10283d")
        board.text(
            w // 24,
            h // 32,
            "AI presenter · " + profile["name"] if ai else profile["name"],
            max(11, min(w, h) // 22),
        )
        board.box((0, 3 * h // 4, w, h // 4 + 1), "#10283d")
        caption = next((text for a, b, text in track if a <= instant < b), "")
        if caption and controls.get("captions", True):
            board.text(w // 24, 4 * h // 5, caption, max(11, min(w, h) // 19))
        if last and progress >= 0.5:
            board.text(
                w // 24, 9 * h // 10, d["outro"], max(10, min(w, h) // 23), "#6ae4cf"
            )
            if d.get("reveal"):
                logo = ImageOps.contain(images[d["logo"]], (w // 4, h // 6))
                board.im.alpha_composite(
                    logo.convert("RGBA"), (w - logo.width - 5, h // 8)
                )
        return board.im.convert("RGB")

    if fmt == "poster":
        row = shots[0][2]
        return png(frame(row, still(row), 0, None, False))
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        args = [
            get_ffmpeg_exe(),
            "-loglevel",
            "error",
            "-threads",
            "2",
            "-f",
            "rawvideo",
            "-pixel_format",
            "rgb24",
            "-video_size",
            f"{w}x{h}",
            "-framerate",
            str(fps),
            "-i",
            "pipe:0",
        ]
        if fmt == "gif":
            args += ["-an", "-loop", "0"]
        else:
            args += soundtrack(d, shots, folder, checkpoint, s, usage)
            codec = d.get(fmt, {"mp4": "libx264", "webm": "libvpx-vp9"}[fmt])
            require(
                codec
                in {"mp4": ["libx264", "mpeg4"], "webm": ["libvpx-vp9", "libvpx"]}[fmt]
            )
            args += [
                "-c:v",
                codec,
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac" if fmt == "mp4" else "libopus",
                "-metadata",
                "comment="
                + ("Disclosed AI presenter" if ai else "Consented presenter"),
            ]
        dest = folder / ("draft." + fmt)
        args += ["-threads", "2", "-fs", "32000000", "-t", str(shots[-1][1]), str(dest)]
        with subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as proc:
            import threading

            timeout = threading.Timer(100, proc.kill)
            timeout.start()
            try:
                prior = None
                for a, b, row in shots:
                    im = still(row)
                    for k in range((b - a) * fps):
                        if k % fps == 0:
                            checkpoint()
                        proc.stdin.write(
                            frame(
                                row,
                                im,
                                k / ((b - a) * fps),
                                prior,
                                b == shots[-1][1],
                                a + k / fps,
                            ).tobytes()
                        )
                    prior = im
                proc.stdin.close()
                require(proc.wait(timeout=30) == 0, "Media encoder failed")
            finally:
                timeout.cancel()
                if proc.poll() is None:
                    proc.kill()
        require(dest.stat().st_size <= 32000000, "Reduce duration or dimensions")
        return dest.read_bytes()


def soundtrack(d, shots, folder, checkpoint, s=None, usage=None):
    """Each cue owns its time slot. Speech is passed as data outside the script."""
    voice = d.get("voice", "silent")
    require(voice in ("silent", "system", "local"))
    args = ["-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono"]
    mix = ["[1:a]"]
    filters = []
    speaking = []
    if voice in ("system", "local"):
        require(voice == "local" or os.name == "nt", "Windows speech unavailable")
        for a, b, r in shots:
            if r.get("muted") or not d.get("tracks", {}).get("narration", True):
                continue
            checkpoint()
            script = """$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$v=New-Object System.Speech.Synthesis.SpeechSynthesizer
$v.SetOutputToWaveFile([System.IO.Path]::Combine((Get-Location).Path,'speech.wav'))
$v.Speak($env:STUDIO_CUE)
$v.SetOutputToNull()
$v.Dispose()"""
            require(0 < len(r["script"].strip()) <= 500)
            path = folder / f"{a}.wav"
            if voice == "local":
                from .model_bridge import call

                require(not s.private)
                result, meta = call(
                    "speech",
                    dict(
                        text=r["script"], language=d.get("language", "Neutral English")
                    ),
                    [s.t, s.b],
                )
                pcm = base64.b64decode(result["pcm24k"], validate=True)
                require(
                    0 < len(pcm) <= 48000 * (b - a) and len(pcm) % 2 == 0,
                    "Invalid voice length",
                )
                with wave.open(str(path), "wb") as dst:
                    dst.setparams((1, 2, 24000, 0, "NONE", "PCM"))
                    dst.writeframes(pcm)
                if usage is not None:
                    usage.append(meta)
            else:
                result = subprocess.run(
                    [
                        "powershell.exe",
                        "-NoProfile",
                        "-NonInteractive",
                        "-Command",
                        script,
                    ],
                    cwd=folder,
                    env=dict(os.environ, STUDIO_CUE=r["script"]),
                    timeout=15,
                    capture_output=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                require(result.returncode == 0, "Windows speech unavailable")
                (folder / "speech.wav").rename(path)
            with wave.open(str(path)) as src:
                speaking.append((a, a + src.getnframes() / src.getframerate()))
                require(
                    src.getnframes() / src.getframerate() <= b - a,
                    "Extend shot for speech",
                )
            args += ["-i", str(path)]
            i = len(mix) + 1
            filters.append(f"[{i}:a]adelay={a * 1000}:all=1[a{i}]")
            mix.append(f"[a{i}]")
    if d.get("audio") and d.get("tracks", {}).get("bed", True):
        require(
            d.get("audioPermission") in ("original", "authorized")
            and d["campaign"].strip()
        )
        raw = base64.b64decode(d["audio"], validate=True)
        with wave.open(io.BytesIO(raw)) as src:
            require(src.getnchannels() <= 2 and src.getframerate() <= 48000)
            path = folder / "track.wav"
            with wave.open(str(path), "wb") as dst:
                dst.setparams(src.getparams())
                dst.writeframes(src.readframes(src.getnframes()))
        args += ["-i", str(path)]
        gain = d["gain"]
        require(0 <= gain <= 2)
        i = len(mix) + 1
        # Duck only over the actual narration samples, including silent shot tails.
        windows = "+".join(f"between(t,{a},{b:.4f})" for a, b in speaking)
        volume = (
            f"if({windows},{gain * 0.25},{float(gain)})"
            if windows and d.get("duck")
            else str(float(gain))
        )
        filters.append(f"[{i}:a]volume='{volume}':eval=frame[bed]")
        mix.append("[bed]")
    if len(mix) > 1:
        filters.append(
            "".join(mix) + f"amix=inputs={len(mix)}:duration=first:normalize=0[out]"
        )
        args += ["-filter_complex", ";".join(filters), "-map", "0:v", "-map", "[out]"]
    return args
