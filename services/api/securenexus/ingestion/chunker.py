from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from securenexus.ingestion.parsers import Section

ChunkStrategy = Literal["fixed", "structure", "structure_prefix", "hierarchical"]
DocCategory = Literal["policy", "manual", "contract", "general"]

# Phase 1: all categories use structure_prefix.
DEFAULT_STRATEGY: dict[DocCategory, ChunkStrategy] = {
    "policy": "structure_prefix",
    "manual": "structure_prefix",
    "contract": "structure_prefix",
    "general": "structure_prefix",
}


@dataclass(frozen=True)
class Chunk:
    ord: int
    location: str
    text: str
    embed_text: str
    section_ord: int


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

    if strategy != "structure_prefix":
        raise NotImplementedError(
            f"Chunk strategy {strategy!r} is deferred to Phase 2; Phase 1 implements 'structure_prefix'."
        )

    step = max_chars - overlap
    chunks: list[Chunk] = []
    chunk_ord = 0

    for section_ord, section in enumerate(sections):
        body = section.text.strip()
        if not body:
            continue

        prefix = f"{title} > {section.location}\n" if title else f"{section.location}\n"
        start = 0
        while start < len(body):
            end = min(start + max_chars, len(body))
            piece = body[start:end]
            chunks.append(
                Chunk(
                    ord=chunk_ord,
                    location=section.location,
                    text=piece,
                    embed_text=f"{prefix}{piece}",
                    section_ord=section_ord,
                )
            )
            chunk_ord += 1
            if end >= len(body):
                break
            start += step

    return chunks
