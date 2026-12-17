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


def test_category_defaults() -> None:
    assert DEFAULT_STRATEGY == {
        "policy": "structure_prefix", "manual": "hierarchical",
        "contract": "structure_prefix", "general": "structure_prefix",
    }


def test_fixed_uses_first_content_location_in_each_window():
    sections = [Section("a", "가나다"), Section("blank", " "), Section("b", "라마바"), Section("c", "사")]
    chunks = chunk_document(sections, "fixed", title="t", max_chars=5, overlap=2)
    assert [(c.section_ord, c.location) for c in chunks] == [(0, "a"), (2, "b"), (2, "b")]
    assert [c.text for c in chunks] == ["가나다\n라", "\n라마바\n", "바\n사"]
    assert all(c.text == c.embed_text for c in chunks)


@pytest.mark.parametrize("strategy", ["structure", "structure_prefix", "hierarchical"])
def test_structured_preserves_sentences_and_table_rows(strategy):
    sections = [Section("a", "하나. 둘째! 셋째? 넷째."), Section("표1", "행1"), Section("표1", "행2")]
    chunks = chunk_document(sections, strategy, title="t", max_chars=10, overlap=4)
    assert [c.text.strip() for c in chunks] == ["하나. 둘째!", "둘째! 셋째?", "셋째? 넷째.", "행1", "행2"]
    assert [c.section_ord for c in chunks] == [0, 0, 0, 1, 2]
    for c in chunks:
        prefix = "" if strategy == "structure" else f"t > {c.location}\n"
        assert c.embed_text == prefix + c.text


@pytest.mark.parametrize("location,body,expected", [
    ("지침 > 교육", "신청서", "지침 > 교육\n신청서"),
    ("지침", "신청서", "지침\n신청서"),
    ("지침서", "신청서", "지침 > 지침서\n신청서"),
    ("p.1", "지침 1 / 4\n신청서", "p.1\n지침 1 / 4\n신청서"),
])
def test_prefix_only_deduplicates_complete_title(location, body, expected):
    sections = [Section(location, body)]
    chunks = chunk_document(sections, "structure_prefix", title="지침")
    assert chunks == chunk_document(sections, "hierarchical", title="지침")
    assert chunks[0].embed_text == expected
    assert chunks[0].text == body and chunks[0].location == location


@pytest.mark.parametrize("strategy", ["fixed", "structure", "structure_prefix", "hierarchical"])
def test_limits_and_long_unbroken_input(strategy):
    for size, overlap in [(0, 0), (1, -1), (2, 2)]:
        with pytest.raises(ValueError):
            chunk_document([], strategy, title="", max_chars=size, overlap=overlap)
    assert not chunk_document([Section("empty", "  ")], strategy, title="")
    chunks = chunk_document([Section("a", "abcde")], strategy, title="", max_chars=2, overlap=1)
    assert [c.text for c in chunks] == ["ab", "bc", "cd", "de"]


def test_unknown_strategy_fails_even_for_empty_input():
    with pytest.raises(ValueError):
        chunk_document([], "unknown", title="")


def test_do_not_cut_inside_decimal_or_at_a_visual_line_wrap():
    body = "첫 문장. 버전 3.12\n확인. 계속 진행합니다."
    chunks = chunk_document([Section("절", body)], "structure", title="", max_chars=14, overlap=0)
    assert [c.text.strip() for c in chunks] == ["첫 문장.", "버전 3.12\n확인.", "계속 진행합니다."]
    assert "".join(c.text for c in chunks) == body
