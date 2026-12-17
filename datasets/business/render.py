"""Render the business fixtures with stable metadata and native tables."""
from io import BytesIO

import docx
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas

from datasets.synthetic.generate import _FIXED_DOCX_DT, _normalize_docx_zip

HEADERS = ["구분", "확인 자료"]


def render_pdf(title, chapters):
    stream = BytesIO()
    font = "HYGothic-Medium"
    pdfmetrics.registerFont(UnicodeCIDFont(font))
    page = Canvas(stream, pagesize=A4, invariant=1)
    page.setTitle(title)
    page.setAuthor("SecureNexus")
    for number, chapter in enumerate(chapters, 1):
        page.setFillColorRGB(.08, .36, .4)
        page.setFont(font, 11)
        page.drawString(54, 777, title)
        page.drawRightString(541, 777, f"{number} / {len(chapters)}")
        page.setFillColorRGB(.09, .16, .22)
        page.setFont(font, 19)
        page.drawString(54, 739, chapter["heading"])
        page.setFont(font, 11)
        y = 705
        for para in chapter["body"].splitlines():
            for line in simpleSplit(para, font, 11, 484):
                page.drawString(54, y, line)
                y -= 18
            y -= 8
        rows = [HEADERS, *chapter["rows"]]
        bottom = y - 30 * len(rows)
        if bottom < 50:
            raise ValueError("PDF chapter exceeds one page")
        page.setFillColorRGB(.88, .94, .95)
        page.rect(54, y - 30, 487, 30, fill=1, stroke=0)
        page.setStrokeColorRGB(.51, .64, .67)
        page.setFillColorRGB(.09, .16, .22)
        for x in (54, 248, 541):
            page.line(x, bottom, x, y)
        for row in rows:
            page.line(54, y, 541, y)
            for x, value in zip((65, 259), row, strict=True):
                page.drawString(x, y - 19, value)
            y -= 30
        page.line(54, y, 541, y)
        page.showPage()
    page.save()
    return stream.getvalue()


def render_docx(title, chapters):
    doc = docx.Document()
    props = doc.core_properties
    props.title, props.author = title, "SecureNexus"
    props.created = props.modified = props.last_printed = _FIXED_DOCX_DT
    section = doc.sections[0]
    section.left_margin = section.right_margin = Inches(1)
    for name, size in [("Normal", 12), ("Heading 1", 18), ("Heading 2", 15)]:
        style = doc.styles[name]
        style.font.name = "Times New Roman"
        fonts = style.element.get_or_add_rPr().rFonts
        for key in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme"):
            fonts.attrib.pop(qn(f"w:{key}"), None)
        fonts.set(qn("w:eastAsia"), "Apple SD Gothic Neo")
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.line_spacing = 1.1
    doc.add_heading(title, level=1)
    for index, chapter in enumerate(chapters):
        heading = doc.add_heading(chapter["heading"], level=2)
        heading.paragraph_format.page_break_before = index > 0
        for para in chapter["body"].splitlines():
            doc.add_paragraph(para)
        table = doc.add_table(rows=0, cols=2)
        table.style = "Light Shading Accent 1"
        for row in [HEADERS, *chapter["rows"]]:
            for cell, value in zip(table.add_row().cells, row, strict=True):
                cell.text = value
    stream = BytesIO()
    doc.save(stream)
    return _normalize_docx_zip(stream.getvalue())
