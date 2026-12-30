import io
import subprocess
from zipfile import ZipFile
from unittest import TestCase
from xml.etree import ElementTree
from docx import Document
from pptx import Presentation
from PIL import Image
from imageio_ffmpeg import get_ffmpeg_exe
from .motion import timeline
from .office import collateral
from .outreach import outreach
from .diagram import graph


def example():
    return dict(
        template="chart",
        legend="Trend",
        axis="Year",
        units="Hours",
        illustrative=True,
        nodes=[dict(id=str(i), value=i, label=str(2020 + i)) for i in range(1, 4)],
        edges=[],
    )


def movie():
    return dict(
        width=480,
        height=270,
        fps=6,
        shots=[
            dict(kind="presenter", seconds=1, caption="Plan work", script="Plan work"),
            dict(
                kind="diagram",
                seconds=1,
                caption="Read data",
                diagram=example(),
                transition="fade",
            ),
            dict(kind="b-roll", asset="clip", seconds=1, caption="Act now"),
        ],
        presenter=dict(kind="fictional", name="Ayo"),
        disclose=True,
        outro="Learn more",
        logo="clip",
        flagship=True,
        reveal=True,
    )


class Media(TestCase):
    def test_graph(self):
        x = example()
        self.assertIn(b"Illustrative", graph(None, x).svg())
        x.update(
            template="process",
            nodes=[
                dict(id=n, x=40 + 330 * i, y=120, label=n)
                for i, n in enumerate(["Review", "Approved", "Rejected"])
            ],
            edges=[
                {"from": "Review", "to": "Approved", "label": "yes"},
                {"from": "Review", "to": "Rejected", "label": "no"},
            ],
        )
        x["nodes"][2].update(x=40, y=410)
        x["edges"][1].update(out="bottom", **{"in": "top"})
        svg = graph(None, x).svg()
        ElementTree.fromstring(svg)
        self.assertEqual(svg.count(b"<polygon"), 2)
        x["nodes"][1]["x"] = 50
        with self.assertRaises(ValueError):
            graph(None, x)

    def test_motion(self):
        x = movie()
        images = {"clip": Image.new("RGB", (160, 160), "red")}
        for fmt in ("mp4", "webm", "gif", "vtt", "poster", "proxy"):
            if fmt == "webm":
                x.update(width=270, height=480)
            data = timeline(None, x, images, fmt, lambda: None)
            if fmt == "vtt":
                self.assertIn(b"00:00:03.000", data)
            elif fmt in ("poster", "gif"):
                self.assertEqual(Image.open(io.BytesIO(data)).size, (270, 480))
            else:
                result = subprocess.run(
                    [get_ffmpeg_exe(), "-i", "pipe:0", "-f", "null", "-"],
                    input=data,
                    capture_output=True,
                )
                self.assertIn(b"Audio:", result.stderr)
                self.assertIn(b"AI presenter", result.stderr)
                self.assertIn(b"480x270" if fmt == "mp4" else b"270x480", result.stderr)
                self.assertIn(b"00:00:03", result.stderr)
        x["disclose"] = False
        with self.assertRaises(ValueError):
            timeline(None, x, images, "poster", lambda: None)

    def test_office(self):
        page = dict(
            heading="A longer heading that wraps across several lines of type",
            items=["First step"],
            table=[["Jan", "Feb", "Mar", "Apr", "May", "Jun"]],
            diagram=example(),
            caption="Example chart",
            citation="Illustrative",
            notes="Explain",
        )
        d = dict(
            kind="deck",
            pages=[page] * 6,
            width=1280,
            height=720,
            header="Sales",
            footer="Draft",
            theme="#123456",
        )
        deck = Presentation(io.BytesIO(collateral(None, d, {}, "pptx")))
        self.assertEqual(len(deck.slides), 6)
        self.assertTrue(any(x.has_chart for x in deck.slides[0].shapes))
        d.update(kind="document", pages=[page] * 3, width=816, height=1056)
        raw = collateral(None, d, {}, "docx")
        with ZipFile(io.BytesIO(raw)) as z:
            for index in range(1, 4):
                self.assertIn(b"barChart", z.read(f"word/charts/chart{index}.xml"))
                with ZipFile(
                    io.BytesIO(z.read(f"word/embeddings/data{index}.xlsx"))
                ) as book:
                    self.assertIn("xl/worksheets/sheet1.xml", book.namelist())
        doc = Document(io.BytesIO(raw))
        self.assertEqual(len(doc.tables), 3)
        self.assertEqual(doc.paragraphs[0].text, page["heading"])
        doc.paragraphs[0].text = "Edited"
        out = io.BytesIO()
        doc.save(out)
        self.assertEqual(Document(out).paragraphs[0].text, "Edited")
        page["heading"] = "long " * 1000
        with self.assertRaises(ValueError):
            collateral(None, d, {}, "docx")

    def test_mail(self):
        row = dict(
            heading="<script>",
            body="hello",
            cta="Open",
            url="https://example.org",
            asset="pic",
            alt="Logo",
        )
        d = dict(
            kind="email",
            blocks=[row],
            consent=True,
            unsubscribe="https://example.org/remove",
            tracking="Test",
        )
        images = dict(pic=Image.new("RGB", (100, 100)))
        z = ZipFile(io.BytesIO(outreach(d, images, "zip")))
        self.assertIn("images/0.png", z.namelist())
        self.assertNotIn(b"<script>", z.read("index.html"))
        self.assertIn(b"utm_campaign=Test", z.read("message.txt"))
        row["url"] = "javascript:alert(0)"
        with self.assertRaises(ValueError):
            outreach(d, images, "html")
        d["consent"] = False
        with self.assertRaises(ValueError):
            outreach(d, images, "txt")
