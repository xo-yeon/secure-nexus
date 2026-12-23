from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from securenexus.agent.graph import NO_EVIDENCE_MESSAGE
from securenexus.ingestion.pipeline import DocMeta, delete_document, ingest_document
from securenexus.llm.gateway import FakeLLM
from securenexus.policy.access import AclEntry
from securenexus.policy.classification import Classification
from securenexus.retrieval.search import hybrid_search
from tests.conftest import DEV1, EMB, ids

pytestmark = pytest.mark.db


@pytest.fixture
def add(db, settings, seeded_org):
    def write(doc, version, body, *, title="배포 규정", family="deploy", deny=False):
        acl = [AclEntry("group", "dev", "allow")]
        if deny:
            acl.append(AclEntry("user", DEV1.user_id, "deny"))
        ingest_document(
            db, doc_id=doc, tenant_id=DEV1.tenant_id, title=title,
            classification=Classification.INTERNAL, acl=acl,
            source_type="md", data=body.encode(), embedder=EMB, settings=settings,
            meta=DocMeta("u_dev1", datetime(2026, 6, 1, tzinfo=timezone.utc), family, version),
        )
    return write


def ask(graph_with, question, answer="대체 답변 [doc:old]"):
    llm = FakeLLM(scripted=[answer])
    result = graph_with(llm).invoke({"principal": DEV1, "question": question, "run_id": "request"})
    return result, llm.calls


def assert_no_call(db, out, calls):
    assert calls == []
    assert out["hits"] == out["citations"] == []
    assert out["status"] == "no_evidence"
    assert out["answer"] == NO_EVIDENCE_MESSAGE
    assert not db.scalar(text("SELECT count(*) FROM usage_events WHERE run_id='request'"))
    row = db.execute(text(
        "SELECT decision, document_ids, meta FROM audit_events "
        "WHERE action='chat' AND meta->>'run_id'='request'"
    )).one()
    assert row.decision == "no_evidence" and not row.document_ids
    assert row.meta == {"run_id": "request", "status": "no_evidence", "hit_count": 0, "citation_count": 0}


@pytest.mark.parametrize("deny", [False, True])
def test_missing_edition_keeps_search_results_but_skips_generation(db, add, graph_with, deny):
    add("old", 1, "배포 규정 승인 절차. v2는 별도 공지.")
    add("new", 2, "배포 규정 승인 절차 개정", deny=deny)
    if not deny:
        delete_document(db, "new")
    add("other", 2, "휴가 신청", family="vacation", title="휴가")
    question = "배포 규정 승인 절차 Ｖ２에서"
    assert ids(hybrid_search(db, DEV1, question, EMB)) == ["old", "other"]
    assert_no_call(db, *ask(graph_with, question))


@pytest.mark.parametrize("question", ["OPS-17 v2", "OPS-18 v1", "OPS-1", "OPS-170", "OPS-17 OPS-19",
                                       "v1 v3 비교", "v10"])
def test_partial_match_or_wrong_version_is_not_evidence(db, add, graph_with, question):
    add("old", 1, "OPS-17 이전 절차")
    add("new", 2, "OPS-18 현행 절차")
    assert_no_call(db, *ask(graph_with, question))


def test_denied_exact_code_cannot_be_replaced_by_similar_code(db, add, graph_with):
    add("old", 1, "접수 창구 CODE_1234")
    add("denied", 1, "접수 창구 CODE_1243", family="private", deny=True)
    assert_no_call(db, *ask(graph_with, "code_1243의 접수 창구"))


@pytest.mark.parametrize("question", ["배포 규정 v1", "ｏｐｓ－１７의 Ｖ１", "OPS-17", "OPS-V1"])
def test_requested_old_edition_or_exact_title_only_reaches_model(add, graph_with, question):
    add("old", 1, "이전 절차", title="배포 규정 OPS-17 OPS-V1")
    add("new", 2, "OPS-170 현행 절차")
    out, calls = ask(graph_with, question, "이전 절차 [doc:old]")
    assert out["status"] == "answered" and out["citations"][0]["version"] == 1
    assert ids(out["hits"]) == ["old"]
    assert "이전 절차" in calls[0][1] and "현행 절차" not in calls[0][1]


@pytest.mark.parametrize("question", ["v1과 v2 비교", "OPS-17과 OPS-18 비교"])
def test_multi_target_citations_must_cover_request(add, graph_with, question):
    add("old", 1, "OPS-17 이전 절차")
    add("new", 2, "OPS-18 현행 절차")
    out, calls = ask(graph_with, question)
    assert len(calls) == 1 and out["status"] == "insufficient"
    assert out["answer"] == NO_EVIDENCE_MESSAGE and not out["citations"]
    complete, _ = ask(graph_with, question, "이전 절차 [doc:old] 현행 절차 [doc:new]")
    assert complete["status"] == "answered"


def test_unversioned_question_keeps_search_order(db, add, graph_with):
    add("old", 1, "이전 절차")
    add("new", 2, "현행 절차")
    question = "최신 배포 규정"
    out, _ = ask(graph_with, question, "현행 절차 [doc:new]")
    assert out["hits"] == hybrid_search(db, DEV1, question, EMB, per_document=2)
    assert out["citations"][0]["version"] == 2
