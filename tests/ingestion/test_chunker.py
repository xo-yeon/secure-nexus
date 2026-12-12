from __future__ import annotations

import pytest

from securenexus.ingestion.chunker import (
    DEFAULT_STRATEGY,
    Chunk,
    chunk_document,
)
from securenexus.ingestion.parsers import Section


def test_structure_prefix_adds_title_path_to_embed_text_only() -> None:
    cs = chunk_document(
        [Section("연봉 조정", "인상률 표")],
        "structure_prefix",
        title="인사 정책",
    )
    assert len(cs) == 1
    c = cs[0]
    assert isinstance(c, Chunk)
    assert c.ord == 0
    assert c.section_ord == 0
    assert c.location == "연봉 조정"
    assert c.text == "인상률 표"
    assert c.embed_text == "인사 정책 > 연봉 조정\n인상률 표"


def test_chunks_respect_section_boundary_and_overlap() -> None:
    cs = chunk_document(
        [Section("a", "가" * 1700), Section("b", "나")],
        "structure_prefix",
        title="t",
        max_chars=800,
        overlap=150,
    )
    assert [c.location for c in cs] == ["a", "a", "a", "b"]
    assert [c.section_ord for c in cs] == [0, 0, 0, 1]
    assert [c.ord for c in cs] == [0, 1, 2, 3]
    assert cs[1].text[:150] == cs[0].text[-150:]
    assert cs[2].text[:150] == cs[1].text[-150:]


def test_phase1_default_strategy_is_structure_prefix_for_all_categories() -> None:
    assert DEFAULT_STRATEGY == {
        "policy": "structure_prefix",
        "manual": "structure_prefix",
        "contract": "structure_prefix",
        "general": "structure_prefix",
    }


@pytest.mark.parametrize("strategy", ["fixed", "structure", "hierarchical"])
def test_phase2_strategies_not_implemented_in_phase1(strategy: str) -> None:
    with pytest.raises(NotImplementedError):
        chunk_document([Section("a", "본문")], strategy, title="t")  # type: ignore[arg-type]
