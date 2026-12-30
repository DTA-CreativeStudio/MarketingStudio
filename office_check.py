"""Generate synthetic fixtures for the independent desktop Office smoke test."""

from pathlib import Path
import os
import subprocess
import tempfile
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from pypdf import PdfReader
from studio.office import collateral
from studio.test_media import example


def fixtures():
    root = Path(".local/office-check")
    root.mkdir(parents=True, exist_ok=True)
    for kind, width, height, count, ext in [
        ("deck", 1280, 720, 6, "pptx"),
        ("document", 816, 1056, 3, "docx"),
    ]:
        pages = [
            dict(
                heading=f"Step {i + 1} in the approval process for distributed teams",
                items=["Collect feedback", "Verify the source"],
                table=[
                    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug"],
                    ["10", "12", "11", "12", "14", "13", "16", "18"],
                ],
                notes="Review evidence",
                diagram=example(),
                caption="Time spent",
                citation="Synthetic fixture",
            )
            for i in range(count)
        ]
        d = dict(
            kind=kind,
            width=width,
            height=height,
            pages=pages,
            theme="#10334b",
            header="Approval workflow",
            footer="Internal draft",
        )
        (root / ("fixture." + ext)).write_bytes(collateral(None, d, {}, ext))
        (root / (kind + ".pdf")).write_bytes(collateral(None, d, {}, "pdf"))


def independent():
    root = Path(".local/office-check").resolve()
    fonts = Path(os.environ["LOCALAPPDATA"]) / "ONLYOFFICE/DesktopEditors/data/fonts"
    exe = (
        Path(os.environ["ProgramFiles"]) / "ONLYOFFICE/DesktopEditors/converter/x2t.exe"
    )

    def convert(source, target, code):
        params = ET.Element("TaskQueueDataConvert")
        fields = dict(
            m_sFileFrom=root / source,
            m_sFileTo=root / target,
            m_nFormatTo=code,
            m_sFontDir=fonts,
            m_sAllFontsPath=fonts / "AllFonts.js",
            m_bIsNoBase64="true",
        )
        for k, v in fields.items():
            ET.SubElement(params, k).text = str(v)
        cfg = root / "convert.xml"
        with tempfile.TemporaryDirectory(dir=root) as folder:
            result = Path(folder) / target
            params.find("m_sFileTo").text = str(result)
            ET.ElementTree(params).write(cfg, encoding="utf-8")
            subprocess.run([str(exe), str(cfg)], check=True, timeout=90)
            (root / target).write_bytes(result.read_bytes())

    for ext, count, part in [
        ("docx", 3, "word/document.xml"),
        ("pptx", 6, "ppt/slides/slide1.xml"),
    ]:
        convert("fixture." + ext, ext + ".pdf", 513)
        pdf = PdfReader(root / (ext + ".pdf"))
        assert len(pdf.pages) == count
        for i, p in enumerate(pdf.pages, 1):
            text = p.extract_text()
            assert all(
                word in text
                for word in (
                    f"Step {i}",
                    "Trend",
                    "Jan",
                    "Aug",
                    "2023",
                    "Synthetic fixture",
                )
            )
        print(ext, "independent pages", count)
        # Change native text outside the authoring library. Keep the original
        # format to avoid introducing a second ODF layout conversion.
        with (
            ZipFile(root / ("fixture." + ext)) as src,
            ZipFile(root / ("edited." + ext), "w") as dest,
        ):
            for name in src.namelist():
                raw = src.read(name)
                if name == part:
                    assert b"Step 1" in raw
                    raw = raw.replace(b"Step 1", b"Edit 1", 1)
                dest.writestr(name, raw)
        convert("edited." + ext, "edited-" + ext + ".pdf", 513)
        pdf = PdfReader(root / ("edited-" + ext + ".pdf"))
        assert len(pdf.pages) == count and "Edit 1" in pdf.pages[0].extract_text()
        print(ext, "edited version reopened with unchanged pagination")


if __name__ == "__main__":
    fixtures()
    independent()
