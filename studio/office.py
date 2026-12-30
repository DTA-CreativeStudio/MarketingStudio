"""Editable Office objects plus fixed-layout PDF proofs."""

import io
from docx import Document
from docx.shared import Inches, Pt
from docx.shared import RGBColor as WordColor
from docx.opc.part import Part
from docx.opc.packuri import PackURI
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import parse_xml
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.dml.color import RGBColor
from PIL import ImageOps, ImageFont
from .formats import Board, encode, png
from .diagram import graph
from .core import require


def word_chart(doc, chart, index, width, height):
    """Attach a real DrawingML chart and its workbook to the Word package."""
    package = doc.part.package
    part = Part(
        PackURI(f"/word/charts/chart{index}.xml"),
        chart.content_type,
        chart.blob,
        package,
    )
    for rel in chart.rels.values():
        require(rel.reltype == RT.PACKAGE and not rel.is_external)
        book = Part(
            PackURI(f"/word/embeddings/data{index}.xlsx"),
            rel.target_part.content_type,
            rel.target_part.blob,
            package,
        )
        part.load_rel(rel.reltype, book, rel.rId)
    rid = doc.part.relate_to(part, RT.CHART)
    # Only generated integer dimensions and relationship IDs enter this XML.
    drawing = parse_xml(f"""<w:drawing xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
        xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
        xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"
        xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
        <wp:inline><wp:extent cx="{int(width)}" cy="{int(height)}"/>
        <wp:docPr id="{1000 + index}" name="Chart {index}"/>
        <a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">
        <c:chart r:id="{rid}"/></a:graphicData></a:graphic></wp:inline></w:drawing>""")
    doc.add_paragraph().add_run()._r.append(drawing)


def collateral(s, d, images, fmt):
    deck = d["kind"] == "deck"
    width, height = (1280, 720) if deck else (816, 1056)
    require(
        (d["width"], d["height"]) == (width, height),
        "Use widescreen or Letter at 96 dpi",
    )
    presentation = Presentation()
    presentation.slide_width = Inches(width / 96)
    presentation.slide_height = Inches(height / 96)
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.left_margin = section.right_margin = Inches(0.6)
    section.header.paragraphs[0].text = d["header"]
    section.footer.paragraphs[0].text = d["footer"] + "  /  "
    accent = d["theme"]
    for style in ("Heading 1", "Header", "Footer", "Caption"):
        doc.styles[style].font.color.rgb = WordColor.from_string(accent[1:])
    doc.styles["Normal"].font.size = Pt(12)
    doc.styles["Heading 1"].font.size = Pt(24)
    section.top_margin = section.bottom_margin = Inches(0.85)
    section.footer.paragraphs[0]._p.append(
        parse_xml(
            '<w:fldSimple xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" w:instr="PAGE"/>'
        )
    )
    pages = []
    for index, page in enumerate(d["pages"], 1):
        if index > 1:
            doc.add_page_break()
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        slide.notes_slide.notes_text_frame.text = page.get("notes", "")
        board = Board((width, height), "#ffffff")
        board.box((0, 0, width, 10), accent)

        def px(n):
            return Inches(n / 96)

        def line(text, y, size, color):
            board.text(60, y, text, size, color, width - 120)
            shape = slide.shapes.add_textbox(
                px(50), px(y - 4), px(width - 95), px(size + 16)
            )
            para = shape.text_frame.paragraphs[0]
            para.text = text
            para.font.size = Pt(size * 0.75)
            para.font.color.rgb = RGBColor.from_string(color[1:])

        line(d["header"], 32, 16, accent)
        line(d["footer"] + "   /   " + str(index), height - 44, 16, accent)
        y = 86
        for n, text in enumerate([page["heading"], *page["items"]]):
            size = 36 if n == 0 else 22
            if n == 0:
                doc.add_heading(text, level=1)
            else:
                doc.add_paragraph(text, style="List Bullet")
                text = "- " + text
            font = ImageFont.load_default(size=size)
            words = text.split()
            require(words, "Empty paragraph")
            run = ""
            for word in words:
                if run and font.getlength(run + " " + word) > width - 135:
                    line(run, y, size, accent)
                    y += size + 10
                    run = ""
                run = (run + " " + word).strip()
            line(run, y, size, accent)
            y += size + 18
        table = page.get("table")
        if table:
            cols = len(table[0])
            require(1 <= cols <= 12 and len(table) <= 18)
            native = slide.shapes.add_table(
                len(table), cols, px(60), px(y), px(width - 120), px(len(table) * 38)
            ).table
            word_table = doc.add_table(rows=len(table), cols=cols)
            word_table.style = "Table Grid"
            cw = (width - 120) // cols
            for i, row in enumerate(table):
                require(len(row) == cols)
                for j, cell in enumerate(row):
                    board.box((60 + j * cw, y, cw - 2, 34), "#e0edf0")
                    board.text(66 + j * cw, y + 6, cell, 16, accent, cw - 12)
                    word_table.cell(i, j).text = cell
                    target = native.cell(i, j)
                    target.text = cell
                    target.text_frame.paragraphs[0].font.size = Pt(12)
                y += 38
        if page.get("diagram") or page.get("asset"):
            g = page.get("diagram")
            im = graph(s, g).im if g else images[page["asset"]]
            pic = ImageOps.contain(im, (width - 120, 240))
            raw = png(pic)
            if g and g["template"] == "chart":
                data = CategoryChartData()
                data.categories = [n["label"] for n in g["nodes"]]
                data.add_series(g["units"], [n["value"] for n in g["nodes"]])
                chart = slide.shapes.add_chart(
                    XL_CHART_TYPE.COLUMN_CLUSTERED,
                    px(60),
                    px(y),
                    px(width - 120),
                    px(pic.height),
                    data,
                ).chart
                chart.has_title = True
                chart.chart_title.text_frame.text = g["legend"]
                for axis, name in (
                    (chart.value_axis, g["units"]),
                    (chart.category_axis, g["axis"]),
                ):
                    axis.has_title = True
                    axis.axis_title.text_frame.text = name
                word_chart(doc, chart.part, index, px(width - 140), px(pic.height))
                from .diagram import evidence

                page = page | dict(caption=page["caption"] + " / " + evidence(s, g))
            else:
                doc.add_picture(io.BytesIO(raw), width=px(pic.width))
                slide.shapes.add_picture(
                    io.BytesIO(raw), px(60), px(y), width=px(pic.width)
                )
            board.picture(pic, 60, y)
            y += pic.height + 8
            line(page["caption"], y, 16, accent)
            doc.add_paragraph(page["caption"], style="Caption")
            y += 32
        if page.get("citation"):
            line(page["citation"], y, 16, accent)
            doc.add_paragraph(page["citation"])
            y += 32
        require(y <= height - 72, "Content clips. Insert a new page.")
        pages.append(board.im)
    if fmt == "pdf":
        return encode(pages, fmt, d)
    if fmt == "png":
        return png(pages[d.get("page", 0)])
    out = io.BytesIO()
    (presentation if deck else doc).save(out)
    return out.getvalue()
