"""Exercise loopback contracts without sending material to an external provider."""

import base64
import io
import json
import os
import threading
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import TestCase, skipUnless
from unittest.mock import patch
from PIL import Image
from .fidelity import verify
from .formats import png
from .model_bridge import generate, critique
from .motion import timeline, provenance, zoom
from .test_media import movie


class Adapters(TestCase):
    def test_bridge(self):
        raw = png(Image.new("RGB", (320, 240), "#123456"))
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(
                    self.rfile.read(int(self.headers["Content-Length"]))
                )
                requests.append((self.path, self.headers["Idempotency-Key"], payload))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        dict(
                            model="offline-test",
                            units=1,
                            png=base64.b64encode(raw).decode(),
                            pcm24k=base64.b64encode(bytes(12000)).decode(),
                            findings=["Review edge"],
                        )
                    ).encode()
                )

        with (
            HTTPServer(("127.0.0.1", 0), Handler) as server,
            patch.dict(
                os.environ,
                STUDIO_MODEL_PORT=str(server.server_port),
                STUDIO_IMAGE_MODEL="offline-test",
                STUDIO_SPEECH_MODEL="offline-test",
                STUDIO_PRESENTER_MODEL="offline-test",
                STUDIO_CRITIQUE_MODEL="offline-test",
            ),
        ):
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                src = dict(width=320, height=240, subject="Tree", context="omitted")
                im, meta = generate(src, "workspace")
                self.assertEqual(meta["units"], 1)
                self.assertEqual(im.getpixel((0, 0)), (18, 52, 86))
                generate(src, "workspace")
                self.assertEqual(requests[0][1], requests[1][1])
                self.assertNotIn("context", requests[0][2]["input"])
                self.assertEqual(critique(raw, "png", "workspace")["state"], "received")
                from types import SimpleNamespace

                x = movie()
                x["presenter"].update(adapter="local", appearance="Synthetic")
                x.update(voice="local", shots=x["shots"][:1], reveal=False)
                usage = []
                clip = timeline(
                    SimpleNamespace(t="demo", b="demo", private=False),
                    x,
                    {},
                    "mp4",
                    lambda: None,
                    usage,
                )
                verify(clip, "mp4", x)
                self.assertEqual(len(usage), 2)
                self.assertEqual(
                    [v[0] for v in requests[-2:]], ["/v1/presenter", "/v1/speech"]
                )
                with patch.dict(os.environ, STUDIO_CRITIQUE_MODEL="other"):
                    self.assertEqual(
                        critique(raw, "png", "workspace")["state"], "unavailable"
                    )
            finally:
                server.shutdown()
                thread.join()

    def test_timing_and_media(self):
        x = movie()
        x.update(
            subtitles=[
                dict(start=0.25, end=1.25, text="First"),
                dict(start=1.25, end=2.75, text="Next"),
            ]
        )
        x["shots"][0].update(
            keyframes=[
                dict(at=0, scale=1),
                dict(at=0.5, scale=1.5),
                dict(at=1, scale=1),
            ]
        )
        self.assertEqual(zoom(x["shots"][0], 0.5), 1.5)
        self.assertEqual(provenance(x)["transcript"][2]["start"], 2)
        # Seek by timestamp through a transition and inspect the outro on
        # decoded frames, including the supplied synthetic logo and caption.
        import tempfile
        import subprocess
        from pathlib import Path
        from imageio_ffmpeg import get_ffmpeg_exe

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "proof.mp4"
            path.write_bytes(
                timeline(
                    None,
                    x,
                    dict(clip=Image.new("RGB", (64, 64), "red")),
                    "mp4",
                    lambda: None,
                )
            )

            def seek(second):
                pixels = subprocess.run(
                    [
                        get_ffmpeg_exe(),
                        "-loglevel",
                        "error",
                        "-ss",
                        str(second),
                        "-i",
                        str(path),
                        "-frames:v",
                        "1",
                        "-f",
                        "rawvideo",
                        "-pix_fmt",
                        "rgb24",
                        "pipe:1",
                    ],
                    capture_output=True,
                    check=True,
                    timeout=15,
                ).stdout
                return Image.frombytes("RGB", (480, 270), pixels)

            first, transition, chart, last = map(seek, (0.5, 1, 1.5, 2.8))
            self.assertGreater(
                first.crop((20, 6, 180, 28)).convert("L").getextrema()[1], 190
            )
            self.assertNotEqual(
                transition.getpixel((140, 104)), chart.getpixel((140, 104))
            )
            self.assertGreater(last.getpixel((450, 54))[0], 200)
            self.assertGreater(
                last.crop((20, 241, 140, 265)).convert("L").getextrema()[1], 145
            )
            self.assertGreater(
                first.crop((20, 214, 125, 240)).convert("L").getextrema()[1], 180
            )
        for fmt in ("gif", "webm", "mp4", "proxy", "vtt"):
            raw = timeline(
                None, x, dict(clip=Image.new("RGB", (64, 64), "red")), fmt, lambda: None
            )
            verify(raw, fmt, x)
            if fmt == "vtt":
                self.assertIn(b"00:00:00.250 --> 00:00:01.250", raw)

    @skipUnless(os.name == "nt", "Windows system speech")
    def test_system_speech(self):
        x = movie()
        out = io.BytesIO()
        with wave.open(out, "wb") as dst:
            dst.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            dst.writeframes(bytes(96000))
        x.update(
            voice="system",
            shots=[dict(kind="presenter", caption="Hello", script="Hello", seconds=3)],
            reveal=False,
            audio=base64.b64encode(out.getvalue()).decode(),
            campaign="Trial",
            audioPermission="original",
            gain=0.8,
            duck=True,
        )
        data = timeline(None, x, {}, "mp4", lambda: None)
        verify(data, "mp4", x)
        self.assertGreater(len(data), 8000)
