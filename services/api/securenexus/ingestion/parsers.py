from __future__ import annotations

from dataclasses import dataclass
import io
import re
from typing import Literal
from zipfile import BadZipFile, ZipFile

import docx
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
import pdfplumber

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
_MD_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$")
_DOCX_HEADING_RE = re.compile(r"^Heading\s+(\d+)$", re.IGNORECASE)
DOCX_UNCOMPRESSED_LIMIT = 50 * 1024 * 1024
PDF_PAGE_LIMIT = 200
SourceType = Literal["md", "pdf", "docx"]


class ParseError(Exception):
    """Raised when a source document cannot be parsed."""


class UploadParseError(ParseError):
    """A safe, user-facing reason code for a rejected upload."""


@dataclass(frozen=True)
class Section:
    location: str
    text: str


def _clean_cell(val: str | None) -> str:
    if val is None:
        return ""
    return " ".join(val.split())


def _format_table_rows(
    raw_rows: list[list[str | None]],
    base_location: str,
    table_idx: int,
) -> list[Section]:
    cleaned = [[_clean_cell(c) for c in row] for row in raw_rows]
    non_empty = [row for row in cleaned if any(row)]
    if not non_empty:
        return []

    loc = f"{base_location} > 표{table_idx}" if base_location else f"표{table_idx}"
    if len(non_empty) == 1:
        return [Section(location=loc, text=" | ".join(c for c in non_empty[0] if c))]

    headers = non_empty[0]
    sections: list[Section] = []
    for row in non_empty[1:]:
        parts: list[str] = []
        width = max(len(headers), len(row))
        for i in range(width):
            h = headers[i] if i < len(headers) and headers[i] else f"열{i + 1}"
            v = row[i] if i < len(row) else ""
            if v:
                parts.append(f"{h}: {v}")
        if parts:
            sections.append(Section(location=loc, text=" | ".join(parts)))
    return sections


def _split_md_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def parse_markdown(md: str) -> list[Section]:
    if not isinstance(md, str):
        raise ParseError("Markdown input must be a string")

    sections: list[Section] = []
    headings: list[tuple[int, str]] = []
    buf: list[str] = []
    table_idx = 0
    in_fence = False

    def current_path() -> str:
        return " > ".join(title for _, title in headings)

    def flush() -> None:
        nonlocal buf
        text = "\n".join(buf).strip()
        buf = []
        if text:
            loc = current_path() or "본문"
            sections.append(Section(location=loc, text=text))

    lines = md.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            in_fence = not in_fence
            buf.append(line)
            i += 1
            continue

        if not in_fence:
            heading_match = _HEADING_RE.match(line)
            if heading_match:
                flush()
                level = len(heading_match.group(1))
                title = heading_match.group(2).strip()
                while headings and headings[-1][0] >= level:
                    headings.pop()
                headings.append((level, title))
                i += 1
                continue

            if (
                "|" in line
                and i + 1 < len(lines)
                and _MD_TABLE_SEP_RE.match(lines[i + 1])
            ):
                flush()
                table_idx += 1
                raw_rows: list[list[str | None]] = [_split_md_table_row(line)]
                i += 2
                while i < len(lines) and "|" in lines[i] and lines[i].strip():
                    raw_rows.append(_split_md_table_row(lines[i]))
                    i += 1
                sections.extend(_format_table_rows(raw_rows, current_path(), table_idx))
                continue

        buf.append(line)
        i += 1

    flush()
    return sections


def parse_pdf(data: bytes, *, upload: bool = False) -> list[Section]:
    if not data:
        raise ParseError("Empty PDF data")

    sections: list[Section] = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if upload:
                if pdf.doc.encryption is not None:
                    raise UploadParseError("invalid_file")
                if len(pdf.pages) > PDF_PAGE_LIMIT:
                    raise UploadParseError("pdf_too_many_pages")
            for page_num, page in enumerate(pdf.pages, start=1):
                page_loc = f"p.{page_num}"
                raw_tables = page.extract_tables() or []
                valid_tables = [
                    t for t in raw_tables if sum(1 for row in t if any(_clean_cell(c) for c in row)) >= 2
                ]

                if valid_tables:
                    table_objs = page.find_tables()
                    table_bboxes = [t.bbox for t in table_objs]

                    def _outside_tables(obj: dict) -> bool:
                        x0 = obj.get("x0")
                        top = obj.get("top")
                        if x0 is None or top is None:
                            return True
                        for bx0, btop, bx1, bbottom in table_bboxes:
                            if bx0 <= x0 <= bx1 and btop <= top <= bbottom:
                                return False
                        return True

                    body_text = (page.filter(_outside_tables).extract_text() or "").strip()
                    if body_text:
                        sections.append(Section(location=page_loc, text=body_text))
                    for t_idx, raw_table in enumerate(valid_tables, start=1):
                        sections.extend(_format_table_rows(raw_table, page_loc, t_idx))
                else:
                    text = (page.extract_text() or "").strip()
                    if text:
                        sections.append(Section(location=page_loc, text=text))
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError(f"Failed to parse PDF: {exc}") from exc

    return sections


def _docx_heading_level(paragraph: Paragraph) -> int | None:
    style_name = paragraph.style.name if paragraph.style is not None else ""
    if not style_name:
        return None
    if style_name.lower() == "title":
        return 1
    match = _DOCX_HEADING_RE.match(style_name)
    if match:
        return int(match.group(1))
    return None


def parse_docx(data: bytes) -> list[Section]:
    if not data:
        raise ParseError("Empty DOCX data")

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise ParseError(f"Failed to parse DOCX: {exc}") from exc

    sections: list[Section] = []
    headings: list[tuple[int, str]] = []
    buf: list[str] = []
    table_idx = 0

    def current_path() -> str:
        return " > ".join(title for _, title in headings)

    def flush() -> None:
        nonlocal buf
        text = "\n".join(buf).strip()
        buf = []
        if text:
            loc = current_path() or "본문"
            sections.append(Section(location=loc, text=text))

    for child in document.element.body.iterchildren():
        if isinstance(child, CT_P):
            paragraph = Paragraph(child, document)
            text = paragraph.text.strip()
            level = _docx_heading_level(paragraph)
            if level is not None:
                flush()
                if text:
                    while headings and headings[-1][0] >= level:
                        headings.pop()
                    headings.append((level, text))
            elif text:
                buf.append(text)
        elif isinstance(child, CT_Tbl):
            flush()
            table_idx += 1
            table = Table(child, document)
            raw_rows: list[list[str | None]] = [
                [cell.text for cell in row.cells] for row in table.rows
            ]
            sections.extend(_format_table_rows(raw_rows, current_path(), table_idx))

    flush()
    return sections


def _check_word_package(data: bytes) -> None:
    if not data.startswith(b"PK\x03\x04"):
        raise UploadParseError("invalid_file")
    with ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 2048 or sum(part.file_size for part in entries) > DOCX_UNCOMPRESSED_LIMIT:
            raise UploadParseError("docx_too_large")
        names = {part.filename for part in entries}
        if (len(names) != len(entries) or not {"[Content_Types].xml", "word/document.xml"} <= names
                or any(part.flag_bits & 1 or part.filename.lower().endswith("vbaproject.bin") for part in entries)):
            raise UploadParseError("invalid_file")


def _parse_document(source_type: SourceType, data: bytes, upload: bool) -> list[Section]:
    if source_type == "pdf":
        if upload and not data.startswith(b"%PDF-"):
            raise UploadParseError("invalid_file")
        return parse_pdf(data, upload=upload)
    if source_type == "docx":
        if upload:
            _check_word_package(data)
        return parse_docx(data)
    if source_type == "md":
        body = data.decode("utf-8-sig")
        if upload and (re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", body) or body.startswith("%PDF-")):
            raise UploadParseError("invalid_file")
        return parse_markdown(body)
    raise ValueError(f"Unsupported source_type: {source_type!r}")


def parse_document(source_type: SourceType, data: bytes, *, upload: bool = False) -> list[Section]:
    if not upload:
        return _parse_document(source_type, data, upload)
    try:
        sections = _parse_document(source_type, data, upload)
    except UploadParseError:
        raise
    except (ParseError, BadZipFile, ValueError, OSError, KeyError, RuntimeError) as exc:
        raise UploadParseError("invalid_file") from exc

    if not any(char.isalnum() for section in sections for char in section.text):
        raise UploadParseError("no_text")
    if any("\x00" in section.text or "\x00" in section.location for section in sections):
        raise UploadParseError("invalid_file")
    return sections
