from unittest import TestCase
from .preflight import report
from .formats import carousel, art
from .outreach import outreach
from PIL import Image
from .motion import timeline
from .test_media import movie
from unittest.mock import patch
import tempfile
from pathlib import Path


class Gates(TestCase):
    def test_threshold(self):
        d = dict(kind="art", title="teh")
        self.assertEqual(
            report(d, dict(quality=dict(threshold=98)))["deterministic"], "clear"
        )
        self.assertEqual(
            report(d, dict(quality=dict(threshold=99)))["deterministic"], "blocked"
        )
        self.assertFalse(report(d, {})["release"])
        with self.assertRaises(ValueError):
            art((300, 200), dict(provider="offline"))

    def test_local_copy(self):
        pages = [dict(text="One", footer="A"), dict(text="Two", footer="B")]
        d = dict(width=360, height=450, slides=pages)
        a, b = carousel(d, {}, lambda: None)
        pages[0].update(text="Other", footer="Updated")
        pages[1]["hint"] = "Invalid last hint"
        c, e = carousel(d, {}, lambda: None)
        self.assertNotEqual(a.tobytes(), c.tobytes())
        self.assertEqual(b.tobytes(), e.tobytes())
        pages.reverse()
        d["seams"] = True
        tiles = list(
            carousel(d, dict(strip=Image.new("RGB", (720, 450))), lambda: None)
        )
        self.assertEqual(len(tiles), 2)

    def test_cancel(self):
        def cancel():
            raise ValueError("Canceled")

        with tempfile.TemporaryDirectory() as tmp, patch("tempfile.tempdir", tmp):
            with self.assertRaisesRegex(ValueError, "Canceled"):
                timeline(
                    None, movie(), dict(clip=Image.new("RGB", (20, 20))), "mp4", cancel
                )
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_relative(self):
        row = dict(
            heading="A", cta="Read", body="Body", url="https://example.org/" + "a" * 600
        )
        html = outreach(dict(kind="landing", blocks=[row]), {}, "html")
        self.assertIn(b"<h1", html)
        self.assertIn(row["url"].encode(), html)
