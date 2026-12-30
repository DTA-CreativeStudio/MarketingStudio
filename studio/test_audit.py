"""Acceptance regressions for the formats audit."""

from unittest import TestCase
from PIL import Image
from .formats import carousel
from .preflight import report
from .outreach import url
from .test_media import example
from .diagram import graph
from .interchange import portable
from .fidelity import verify


class Audit(TestCase):
    def test_tier(self):
        config = dict(
            quality=dict(
                weights=dict(clarity=10),
                thresholds=dict(routine=80, commercial=90, flagship=99),
            )
        )
        d = dict(kind="art", title="teh", tier="flagship")
        q = report(d, config)
        self.assertEqual(q["threshold"], 99)
        self.assertEqual(q["score"], 90)
        self.assertEqual(q["deterministic"], "blocked")
        self.assertEqual(
            report(d | dict(tier="commercial"), config)["deterministic"], "clear"
        )

    def test_bad_destinations(self):
        for bad in [
            "https://127.0.0.1/",
            "https://a..b/",
            "https://example.org/%0d%0a",
            "https://bad_name.org",
            "https://example.org/%GG",
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                url(bad)

    def test_tiled_strip(self):
        colors = ["red", "blue", "green"]
        tiles = {c: Image.new("RGB", (240, 320), c) for c in colors}
        d = dict(width=240, height=320, slides=[{}] * 3, tiles=colors, seams=True)
        for c, im in zip(colors, carousel(d, tiles, lambda: None), strict=True):
            self.assertEqual(im.convert("RGB").tobytes(), tiles[c].tobytes())

    def test_secrets(self):
        for secret in [
            "https://example.org/?access_token=private",
            "https://example.org/?%74oken=abc",
            "password = abc",
        ]:
            with self.assertRaises(ValueError):
                portable(dict(url=secret))

    def test_bad_video(self):
        with self.assertRaises(ValueError):
            verify(
                b"1234ftyp" + bytes(60),
                "mp4",
                dict(kind="video", width=480, height=270),
            )

    def test_no_empty_evidence(self):
        d = example()
        d["nodes"][0]["value"] = False
        with self.assertRaises(ValueError):
            graph(None, d)

    def test_edge_conflict(self):
        d = dict(
            template="architecture",
            legend="Routing",
            nodes=[
                dict(id=str(i), x=20 + 330 * i, y=120, label="Box") for i in range(3)
            ],
            edges=[{"from": "0", "to": "2", "label": "Crosses node"}],
        )
        with self.assertRaises(ValueError):
            graph(None, d)
