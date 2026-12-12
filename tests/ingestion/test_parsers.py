from __future__ import annotations

import io

import docx
import pytest
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

from securenexus.ingestion.parsers import (
    ParseError,
    Section,
    parse_docx,
    parse_markdown,
    parse_pdf,
)


def make_pdf(pages: list[str]) -> bytes:
    buf = io.BytesIO()
    pdfmetrics.registerFont(UnicodeCIDFont("HYGothic-Medium"))
    c = canvas.Canvas(buf, invariant=1)
    for page_text in pages:
        if page_text:
            c.setFont("HYGothic-Medium", 12)
            y = 750
            for line in page_text.splitlines():
                c.drawString(72, y, line)
                y -= 18
        c.showPage()
    c.save()
    return buf.getvalue()


def make_docx(
    *,
    heading: str | None = None,
    paragraphs: list[str] | None = None,
    table: list[list[str]] | None = None,
) -> bytes:
    doc = docx.Document()
    if heading:
        doc.add_heading(heading, level=1)
    for p in paragraphs or []:
        doc.add_paragraph(p)
    if table:
        tbl = doc.add_table(rows=len(table), cols=len(table[0]))
        for r_idx, row in enumerate(table):
            for c_idx, val in enumerate(row):
                tbl.rows[r_idx].cells[c_idx].text = val
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_markdown_heading_path() -> None:
    s = parse_markdown("# 인사 정책\n## 연봉 조정\n내년 인상률은 5%입니다.")
    assert len(s) == 1
    assert s[0] == Section(location="인사 정책 > 연봉 조정", text="내년 인상률은 5%입니다.")


def test_markdown_multiple_headings_and_table() -> None:
    md = (
        "# 운영 매뉴얼\n"
        "## 개요\n"
        "기본 운영 지침\n"
        "## 장비 목록\n"
        "| ID | 이름 |\n"
        "| --- | --- |\n"
        "| EQ-1 | 원심분리기 |\n"
        "| EQ-2 | PCR기 |\n"
    )
    secs = parse_markdown(md)
    assert secs[0] == Section(location="운영 매뉴얼 > 개요", text="기본 운영 지침")
    table_secs = [x for x in secs if x.location.endswith("표1")]
    assert [x.location for x in table_secs] == [
        "운영 매뉴얼 > 장비 목록 > 표1",
        "운영 매뉴얼 > 장비 목록 > 표1",
    ]
    assert [x.text for x in table_secs] == [
        "ID: EQ-1 | 이름: 원심분리기",
        "ID: EQ-2 | 이름: PCR기",
    ]


def test_pdf_empty_page_skipped_with_page_numbers_kept() -> None:
    secs = parse_pdf(make_pdf(["첫 페이지", "", "셋째 페이지"]))
    assert [x.location for x in secs] == ["p.1", "p.3"]
    assert "첫 페이지" in secs[0].text
    assert "셋째 페이지" in secs[1].text


def test_docx_table_rows_carry_header() -> None:
    secs = parse_docx(
        make_docx(
            heading="장비 목록",
            table=[["ID", "이름"], ["EQ-1", "원심분리기"], ["EQ-2", "PCR기"]],
        )
    )
    rows = [x.text for x in secs if x.location.endswith("표1")]
    assert [x.location for x in secs if x.location.endswith("표1")] == [
        "장비 목록 > 표1",
        "장비 목록 > 표1",
    ]
    assert rows == ["ID: EQ-1 | 이름: 원심분리기", "ID: EQ-2 | 이름: PCR기"]


def test_docx_table_only_document_parses_without_error() -> None:
    secs = parse_docx(
        make_docx(table=[["코드", "설명"], ["ITEM_SWORD_0042", "전설 검"]])
    )
    assert secs == [Section(location="표1", text="코드: ITEM_SWORD_0042 | 설명: 전설 검")]


def test_corrupt_files_raise_parse_error() -> None:
    with pytest.raises(ParseError):
        parse_pdf(b"not a pdf")
    with pytest.raises(ParseError):
        parse_docx(b"not a docx")
