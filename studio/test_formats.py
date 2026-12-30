import io
from unittest import TestCase
from PIL import Image, ImageChops
from .formats import art, encode, strip_tiles


class Formats(TestCase):
    def test_mask(self):
        size = (360, 480)
        before = art(size, {"subject": "City"})
        self.assertEqual(len(before.crop((0, 0, 360, 120)).getcolors()), 1)
        after = art(
            size, {"subject": "Forest", "protect": [[0, 250, 360, 400]]}, before
        )
        self.assertIsNone(
            ImageChops.difference(before, after).crop((0, 250, 360, 400)).getbbox()
        )
        self.assertNotEqual(before.tobytes(), after.tobytes())

    def test_strip(self):
        source = Image.new("RGB", (9720, 1350))
        for x in range(1080, 9720, 1080):
            source.putpixel((x, 0), (255, 10, 0))
            source.putpixel((x - 1, 0), (10, 255, 0))
        pages = list(strip_tiles(source, 1080, 9))
        result = source.copy()
        result.paste("white", (0, 0, *source.size))
        for i, p in enumerate(pages):
            result.paste(Image.open(io.BytesIO(encode([p], "png", {}))), (1080 * i, 0))
        self.assertIsNone(ImageChops.difference(result, source).getbbox())
        from pypdf import PdfReader

        pdf = PdfReader(io.BytesIO(encode(pages, "pdf", {})))
        self.assertEqual(len(pdf.pages), 9)
        for page in pdf.pages:
            self.assertEqual(page.images[0].image.size, (1080, 1350))

    def test_numbered_delivery(self):
        from zipfile import ZipFile
        from .formats import carousel

        tiles = {
            str(i): Image.new("RGB", (360, 450), (i * 20, 90, 80)) for i in range(9)
        }
        rows = [dict(text=f"Slide {i}", footer=f"Footer {i}") for i in range(9)]
        d = dict(slides=rows, tiles=list(tiles), width=360, height=450)
        pages = list(carousel(d, tiles, lambda: None))
        with ZipFile(io.BytesIO(encode(pages, "zip", d))) as z:
            self.assertEqual(z.namelist(), [f"{i:02}.png" for i in range(1, 10)])
            for i, name in enumerate(z.namelist()):
                im = Image.open(io.BytesIO(z.read(name)))
                self.assertEqual(im.getpixel((0, 0))[0], i * 20)
                self.assertGreater(
                    len(im.crop((10, 400, 145, 447)).getcolors(50000)), 1
                )
                self.assertEqual(
                    len(im.crop((280, 400, 359, 447)).getcolors(50000)) == 1, i == 8
                )
