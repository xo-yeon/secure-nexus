from datetime import datetime, timezone

import pytest

from securenexus.agent.tables import restore_row_label
from securenexus.policy.classification import Classification
from securenexus.retrieval.search import Hit


def row(text="구분: 창가 좌석 | 요금: 15%", *, complete=True):
    return Hit(
        chunk_id="chunk", document_id="seat", title="좌석 안내", location="요금 > 표1",
        text=text, classification=Classification.INTERNAL, version=1,
        updated_at=datetime(2026, 6, 1, tzinfo=timezone.utc), is_latest=True,
        score=1, is_table_row=complete,
    )


@pytest.mark.parametrize("body", ["15%", "요금: 15%", '"15%"'])
def test_restore_named_row_for_exact_value_or_cell(body):
    answer = f"{body} [doc:seat]"
    assert restore_row_label("창가  좌석의 요금은?", answer, [row()]) == f"창가 좌석 — {answer}"


def test_value_must_come_from_the_named_row_even_when_both_rows_are_in_context():
    hits = [row("구분: 통로 좌석 | 요금: 10%"), row()]
    question = "창가 좌석을 선택하면 요금은?"
    assert restore_row_label(question, "10% [doc:seat]", hits) == "10% [doc:seat]"
    assert restore_row_label(question, "15% [doc:seat]", hits) == "창가 좌석 — 15% [doc:seat]"


@pytest.mark.parametrize("body,restore", [
    ("창가 | 요금: 0.5%", True),
    ("이름: 창가 | 0.5%", True),
    ("창가 | 요금: 5%", False),
    ("통로 | 요금: 0.5%", False),
    ("0.5% | 창가", False),
    ("창가 | 평일", False),
    ("SEAT_25 | 창가 | 요금: 0.5%", False),
])
def test_ordered_multi_column_extract(body, restore):
    hits = [row("코드: SEAT_25 | 이름: 창가 | 요금: 0.5% | 적용: 평일")]
    answer = f"{body} [doc:seat]"
    assert restore_row_label("seat_25 요금", answer, hits) == ("SEAT_25 — " if restore else "") + answer


@pytest.mark.parametrize("body", [
    "창가 좌석은 15%입니다.", "창가 좌석", "5%", "15", "-15%", "115%", "합계: 15%",
    "약 15%", "15% [doc:seat] 또는 10%", "15% [doc:other]", "INSUFFICIENT",
])
def test_never_rewrite_prose_wrong_cells_or_other_citations(body):
    answer = f"{body} [doc:seat]"
    assert restore_row_label("창가 좌석 할인율", answer, [row()]) == answer


@pytest.mark.parametrize("question,hits", [
    ("창가 좌석표 요금", [row()]),
    ("비창가 좌석 요금", [row()]),
    ("창가 좌석 요금", [row(complete=False)]),
    ("창가 좌석 요금", [row("구분: 창가 좌석 | 15%")]),
    ("창가 좌석과 통로 좌석 요금", [row(), row("구분: 통로 좌석 | 요금: 10%")]),
    ("창가 좌석 요금", [row(), row("구분: 창가 좌석 | 요금: 20%")]),
    ("SKU-12의 요금", [row("코드: SKU-1 | 요금: 15%")]),
    ("[doc:other] 요금", [row("구분: [doc:other] | 요금: 15%")]),
])
def test_skip_ambiguous_or_unverified_rows(question, hits):
    answer = "15% [doc:seat]"
    assert restore_row_label(question, answer, hits) == answer
