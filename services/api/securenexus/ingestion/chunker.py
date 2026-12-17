from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
import re
from typing import Literal, get_args

from securenexus.ingestion.parsers import Section

ChunkStrategy = Literal["fixed", "structure", "structure_prefix", "hierarchical"]
DocCategory = Literal["policy", "manual", "contract", "general"]
STRATEGIES = get_args(ChunkStrategy)
CHUNKER_VERSION = 2
DEFAULT_STRATEGY: dict[DocCategory, ChunkStrategy] = {
    "policy": "structure_prefix",
    "manual": "hierarchical",
    "contract": "structure_prefix",
    "general": "structure_prefix",
}

# A single newline may just be a PDF line wrap. Keep decimals and version numbers intact.
_BOUNDARY = re.compile(r"""[.!?。！？]["'”’」)]*\s+|\n[ \t]*\n+""")


@dataclass(frozen=True)
class Chunk:
    ord: int
    location: str
    text: str
    embed_text: str
    section_ord: int


def _pieces(body: str, size: int, overlap: int) -> Iterator[str]:
    """Prefer complete sentences, falling back to exact windows for long runs."""
    ends = [match.end() for match in _BOUNDARY.finditer(body)]
    start = 0
    while start + size < len(body):
        limit = start + size
        index = bisect_right(ends, limit) - 1
        if index >= 0 and ends[index] > start + overlap:
            end = ends[index]
            # Reuse whole trailing sentences up to the requested overlap.
            next_start = ends[bisect_left(ends, end - overlap)]
        else:
            end = limit
            next_start = end - overlap
        yield body[start:end]
        start = next_start
    yield body[start:]


def _fixed(sections: list[Section], size: int, overlap: int) -> list[Chunk]:
    starts, parents, bodies = [], [], []
    offset = 0
    for index, section in enumerate(sections):
        body = section.text.strip()
        if body:
            starts.append(offset)
            parents.append(index)
            bodies.append(body)
            offset += len(body) + 1
    joined = "\n".join(bodies)
    chunks = []
    for start in range(0, len(joined), size - overlap):
        piece = joined[start:start + size]
        if piece.strip():
            first = start + len(piece) - len(piece.lstrip())
            parent = parents[bisect_right(starts, first) - 1]
            chunks.append(Chunk(len(chunks), sections[parent].location, piece, piece, parent))
        if start + size >= len(joined):
            break
    return chunks


def _prefixed(title: str, location: str, piece: str) -> str:
    title = title.strip()
    path = location.strip()
    if title and path.partition(" > ")[0] == title:
        path = path.partition(" > ")[2]
    # A PDF can already carry the title and page counter in its first line.
    first = piece.partition("\n")[0].strip()
    if re.sub(r"\s+\d+\s*/\s*\d+$", "", first) == title:
        title = ""
    prefix = " > ".join(part for part in (title, path) if part)
    return f"{prefix}\n{piece}" if prefix else piece


def chunk_document(
    sections: list[Section],
    strategy: ChunkStrategy,
    *,
    title: str,
    max_chars: int = 800,
    overlap: int = 150,
) -> list[Chunk]:
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    if overlap < 0 or overlap >= max_chars:
        raise ValueError("overlap must satisfy 0 <= overlap < max_chars")
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown chunk strategy: {strategy!r}")
    if strategy == "fixed":
        return _fixed(sections, max_chars, overlap)

    chunks = []
    for section_ord, section in enumerate(sections):
        body = section.text.strip()
        if not body:
            continue
        for piece in _pieces(body, max_chars, overlap):
            if not piece.strip():
                continue
            embed_text = piece if strategy == "structure" else _prefixed(title, section.location, piece)
            chunks.append(Chunk(len(chunks), section.location, piece, embed_text, section_ord))
    return chunks
