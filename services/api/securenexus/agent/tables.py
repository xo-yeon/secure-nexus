"""Restore an omitted row label only for exact cells of a cited table row."""
from __future__ import annotations

import re
import unicodedata

from securenexus.retrieval.search import Hit


def _named(question: str, label: str) -> bool:
    # Allow Korean particles, but not a longer word, identifier or number.
    key = unicodedata.normalize("NFKC", label).casefold()
    if not re.fullmatch(r"[\w -]+", key):
        return False
    return bool(re.search(
        rf"(?<![\w-]){re.escape(key)}(?:의|은|는|이|가|을|를|에|에서|와|과|로|으로)?(?![\w-])",
        question,
    ))


def _matches_cells(body: str, cells: list[str]) -> bool:
    """An extract may omit column headings, but must preserve adjacent cells in order."""
    parts = body.split(" | ")
    for start in range(len(cells) - len(parts) + 1):
        span = cells[start:start + len(parts)]
        if all(part == cell or part == cell.partition(": ")[2]
               for part, cell in zip(parts, span, strict=True)):
            return True
    return False


def restore_row_label(question: str, answer: str, cited_hits: list[Hit]) -> str:
    """Keep the model's value, units and citation intact. Never infer a missing value."""
    question = " ".join(unicodedata.normalize("NFKC", question).casefold().split())
    rows = []
    for hit in cited_hits:
        if not hit.is_table_row:
            continue
        cells = hit.text.split(" | ")
        if len(cells) < 2 or any(cell.count(": ") != 1 for cell in cells):
            continue
        label = cells[0].split(": ")[1]
        if _named(question, label):
            rows.append((label, cells[1:], hit.document_id))
    if len(rows) != 1:
        return answer

    label, cells, doc_id = rows[0]
    body, citation, rest = answer.rpartition(f"[doc:{doc_id}]")
    if not citation or rest.strip() or "[doc:" in body:
        return answer
    body = body.strip()
    if body.startswith('"') and body.endswith('"'):
        body = body[1:-1]
    if body.partition(" | ")[0] == label:
        return answer
    if _matches_cells(body, cells):
        return f"{label} — {answer}"
    return answer
