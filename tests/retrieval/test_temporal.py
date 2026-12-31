from datetime import date, datetime, timezone

import pytest

from securenexus.ingestion.pipeline import DocMeta, ingest_document
from securenexus.policy.access import AclEntry
from securenexus.policy.classification import Classification
from securenexus.retrieval.search import SearchOptions, hybrid_search
from securenexus.retrieval.temporal import NOW, asked_day, fits, transition
from tests.conftest import DEV1, EMB

TODAY = date(2026, 12, 31)


@pytest.mark.parametrize("query,expected", [
    ("지금 보관함은 몇 칸인가요", NOW),
    ("현재 상한은?", NOW),
    ("현행 마감은 몇 틱", NOW),
    ("2026년 11월 1일 당시 상한은", date(2026, 11, 1)),
    ("10월 20일 기준 인장 수", date(2026, 10, 20)),
    ("12월 31일 기준", TODAY),
    ("0.8.3 기준 상한", None),
    ("2025-03-02 시점의 정원", date(2025, 3, 2)),
    ("상한은 언제 바뀌었나요", None),
    ("현재 값은 언제 바뀌었나요", None),
    ("다음 패치에서 예정된 두께", None),
    ("12월 2일 장애 원인", None),
    ("보관함은 몇 칸인가요", None),
    ("2월 30일 당시 상한", None),
])
def test_asked_day(query, expected):
    assert asked_day(query, TODAY) == expected


@pytest.mark.parametrize("evidence,now,november", [
    ("적용 기간: 2026-12-02 ~ 현재 | 상태: 현재 적용 중", True, False),
    ("적용 기간: 2026-10-14 ~ 2026-12-01 | 상태: 지난 값", False, True),
    ("적용 기간: 라이브 미적용 | 상태: 개발 중", False, False),
    ("담당 UI · 상태 개발 빌드에만 적용. 라이브 미적용", False, False),
    ("상태: 예정", False, False),
    ("기간이 적혀 있지 않은 문장", None, None),
])
def test_fits(evidence, now, november):
    assert fits(evidence, NOW) is now
    assert fits(evidence, date(2026, 11, 1)) is november


def test_transition():
    matches = transition("상한이 20개에서 15개로 언제 바뀌었나요")
    assert matches("이전: 20개 | 이후: 15개")
    assert not matches("이전: 없음 | 이후: 20개 | 적용일 2026-12-15")
    assert not matches("이전: 120개 | 이후: 15개")
    plain = transition("체력이 54,000에서 48,600으로 바뀐 날")
    assert plain("54,000 → 48,600")
    assert not plain("154,000 → 48,600")
    assert transition("상한은 몇 개인가요") is None


@pytest.fixture
def add(db, settings, seeded_org):
    def write(doc, body):
        ingest_document(
            db, doc_id=doc, tenant_id=DEV1.tenant_id, title="값 대장",
            classification=Classification.INTERNAL, acl=[AclEntry("group", "dev", "allow")],
            source_type="md", data=body.encode(),
            meta=DocMeta("u_dev1", datetime(2026, 12, 31, tzinfo=timezone.utc), None, 1),
            embedder=EMB, settings=settings,
        )
    return write


def row(before, after, period, status):
    return f"보관함 칸 | 이전: {before} | 이후: {after} | 적용 기간: {period} | 상태: {status}"


ROWS = {
    "past": row("40칸", "50칸", "2026-09-08 ~ 2026-10-31", "지난 값"),
    "live": row("50칸", "60칸", "2026-11-01 ~ 현재", "현재 적용 중"),
    "draft": row("60칸", "80칸", "라이브 미적용", "개발 중"),
}


@pytest.mark.db
@pytest.mark.parametrize("query,expected", [
    ("지금 보관함 칸 80칸", "live"),
    ("2026년 10월 1일 당시 보관함 칸 60칸", "past"),
])
def test_ranking_follows_the_time_the_question_asks_about(db, add, query, expected):
    for doc, body in ROWS.items():
        add(doc, body)
    hits = hybrid_search(db, DEV1, query, EMB, k=3)
    assert hits[0].document_id == expected
    assert {h.document_id for h in hits} == set(ROWS)


@pytest.mark.db
def test_change_question_prefers_evidence_stating_both_amounts(db, add):
    add("echo", "보관함 칸이 60칸으로 바뀐 날")
    add("change", row("50칸", "60칸", "2026-11-01 ~ 현재", "현재 적용 중"))
    query = "보관함 칸이 50칸에서 60칸으로 바뀐 날"
    plain = hybrid_search(db, DEV1, query, EMB, k=2, options=SearchOptions(time_aware=False))
    assert [h.document_id for h in plain] == ["echo", "change"]
    assert hybrid_search(db, DEV1, query, EMB, k=2)[0].document_id == "change"


@pytest.mark.db
def test_time_awareness_can_be_turned_off(db, add):
    for doc, body in ROWS.items():
        add(doc, body)
    query = "지금 보관함 칸 80칸"
    plain = hybrid_search(db, DEV1, query, EMB, k=3, options=SearchOptions(time_aware=False))
    aware = {h.document_id: h.score for h in hybrid_search(db, DEV1, query, EMB, k=3)}
    scores = {h.document_id: h.score for h in plain}
    assert plain[0].document_id == "draft"
    assert aware["draft"] == scores["draft"] * 0.25 and aware["live"] == scores["live"] * 2
