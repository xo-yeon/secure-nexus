from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from securenexus.ingestion.pipeline import DocMeta, ingest_document
from securenexus.llm.gateway import FakeLLM
from securenexus.policy.access import AclEntry
from securenexus.policy.classification import Classification
from securenexus.retrieval.search import hybrid_search
from tests.conftest import DEV1, EMB

pytestmark = pytest.mark.db


@pytest.fixture
def manual(db, settings, seeded_org):
    def load(doc_id, body, strategy="hierarchical", size=100):
        ingest_document(
            db, doc_id=doc_id, tenant_id=DEV1.tenant_id, title=doc_id,
            classification=Classification.INTERNAL, acl=[AclEntry("group", "dev", "allow")],
            source_type="md", data=body.encode(), embedder=EMB, settings=settings,
            meta=DocMeta("u_dev1", datetime(2026, 6, 1, tzinfo=timezone.utc), doc_id, 1, "manual"),
            strategy=strategy, max_chars=size, overlap=0,
        )
    return load


def ask(graph):
    return graph.invoke({"principal": DEV1, "question": "EVENT_42", "run_id": "context"})


def test_graph_sends_one_full_section_with_verified_citation(db, manual, graph_with):
    body = "EVENT_42 " + "가" * 700 + " 끝"
    manual("event", "# 안내\n" + body)
    llm = FakeLLM(scripted=["결과 [doc:event]"])
    out = ask(graph_with(llm))
    assert [h.text for h in out["hits"]] == [body]
    assert llm.calls[0][1].count(body) == 1
    assert out["citations"][0]["location"] == "안내"
    assert len(hybrid_search(db, DEV1, "EVENT_42", EMB)[0].text) <= 100


@pytest.mark.parametrize("strategy", ["fixed", "structure", "structure_prefix"])
def test_other_strategies_keep_original_chunks(db, manual, graph_with, strategy):
    manual("event", "# 안내\nEVENT_42 " + "가" * 300, strategy)
    raw = hybrid_search(db, DEV1, "EVENT_42", EMB, per_document=2)
    assert ask(graph_with(FakeLLM()))["hits"] == raw


def test_same_location_different_ordinals_and_documents(db, manual, graph_with):
    for doc in ("event", "other"):
        manual(doc, "# 일정\nEVENT_42 " + doc + "가" * 80 + "\n# 일정\nEVENT_42 " + doc + "나" * 80, size=30)
    llm = FakeLLM(scripted=["결과 [doc:event] [doc:other]"])
    out = ask(graph_with(llm))
    assert len(out["hits"]) == 4
    assert sum(len(h.text) > 30 for h in out["hits"]) == 3
    assert all(h.document_id in h.text for h in out["hits"])
    assert [c["location"] for c in out["citations"]] == ["일정", "일정"]


@pytest.mark.parametrize("length,expanded", [(3900, True), (3901, False), (5000, False)])
def test_total_budget_keeps_later_chunks(db, manual, length, expanded):
    from securenexus.agent.context import expand_context

    manual("large", "가" * length, size=500)
    manual("small", "나" * 100, "structure_prefix")
    hits = hybrid_search(db, DEV1, "가", EMB, per_document=2)
    large = [h for h in hits if h.document_id == "large"]
    small = next(h for h in hits if h.document_id == "small")
    original = [large[0], small, large[1]]
    result = expand_context(db, DEV1, original)
    if expanded:
        assert [h.text for h in result] == ["가" * length, small.text]
    else:
        assert result == original
    assert sum(len(h.text) for h in result) <= 4000


def test_missing_parent_keeps_original_chunks(db, manual, graph_with):
    manual("event", "# 안내\nEVENT_42 " + "가" * 300)
    raw = hybrid_search(db, DEV1, "EVENT_42", EMB, per_document=2)
    db.execute(text("DELETE FROM sections WHERE document_id='event'"))
    assert ask(graph_with(FakeLLM()))["hits"] == raw


def test_merged_parent_keeps_strictest_chunk_classification(db, manual):
    from securenexus.agent.context import expand_context

    manual("event", "# 안내\nEVENT_42 " + "가" * 300)
    raw = hybrid_search(db, DEV1, "EVENT_42", EMB, per_document=2)
    db.execute(text("UPDATE chunks SET classification='confidential' WHERE id=:id"),
               {"id": raw[1].chunk_id})
    merged, = expand_context(db, DEV1, raw)
    assert merged.chunk_id == raw[0].chunk_id
    assert merged.classification == Classification.CONFIDENTIAL


@pytest.fixture
def after_auth(db, monkeypatch):
    from securenexus.agent import graph

    authorize = graph._reauthorize_hits

    def schedule(change):
        def mutate(*args, **kwargs):
            hits = authorize(*args, **kwargs)
            assert hits
            db.execute(text(change))
            return hits

        monkeypatch.setattr(graph, "_reauthorize_hits", mutate)

    return schedule


@pytest.mark.parametrize("change", [
    "DELETE FROM memberships WHERE user_id='u_dev1'",
    "INSERT INTO document_acl VALUES ('event','user','u_dev1','deny')",
    "UPDATE documents SET deleted_at=now() WHERE id='event'",
    "UPDATE documents SET classification='restricted' WHERE id='event'",
    "UPDATE documents SET family_id='other' WHERE id='event'",
    "UPDATE chunks SET text='replacement' WHERE document_id='event'",
])
def test_change_after_authorization_drops_context(db, manual, graph_with, after_auth, change):
    manual("event", "# 안내\nEVENT_42 " + "가" * 350)
    after_auth(change)
    llm = FakeLLM(echo_context=True)
    out = ask(graph_with(llm))
    assert not llm.calls and not out["citations"] and not out["hits"]
    assert out["status"] == "no_evidence"
    assert db.scalar(text("SELECT count(*) FROM audit_events WHERE action='reauth_drop'")) == 1


def test_revocation_of_only_exact_match_leaves_no_evidence(manual, graph_with, after_auth):
    manual("event", "# 안내\nEVENT_42 행사 기간")
    manual("other", "# 안내\nEVENT_24 행사 기간")
    after_auth("INSERT INTO document_acl VALUES ('event','user','u_dev1','deny')")
    llm = FakeLLM(scripted=["결과 [doc:other]"])
    out = ask(graph_with(llm))
    assert out["status"] == "no_evidence"
    assert not llm.calls and not out["citations"] and not out["hits"]


def test_partial_revocation_keeps_only_authorized_evidence(manual, graph_with, after_auth):
    manual("event", "# 안내\nEVENT_42 " + "가" * 300)
    manual("other", "# 일정\nEVENT_42 " + "나" * 300)
    after_auth("INSERT INTO document_acl VALUES ('event','user','u_dev1','deny')")
    llm = FakeLLM(scripted=["결과 [doc:other]"])
    out = ask(graph_with(llm))
    assert [h.document_id for h in out["hits"]] == ["other"]
    assert "가" * 20 not in llm.calls[0][1] and "나" * 300 in llm.calls[0][1]
    assert [c["document_id"] for c in out["citations"]] == ["other"]


def test_upgraded_classification_uses_private_model(manual, settings, graph_with, after_auth):
    manual("event", "# 안내\nEVENT_42 " + "가" * 300)
    after_auth("UPDATE documents SET classification='confidential' WHERE id='event'")
    cfg = settings.model_copy(update={
        "external_llm_enabled": True, "allow_external_synthetic_questions": True,
    })
    private = FakeLLM(scripted=["결과 [doc:event]"])
    external = FakeLLM(is_private=False)
    out = ask(graph_with(private=private, external=external, cfg=cfg))
    assert out["hits"][0].classification == Classification.CONFIDENTIAL
    assert len(private.calls) == 1 and not external.calls


@pytest.mark.parametrize("strategy", ["fixed", "structure", "structure_prefix", "hierarchical"])
def test_complete_table_cell_keeps_exact_label_units_and_citation(manual, graph_with, strategy):
    manual("event", "| 구분 | 할인율 | 참고 |\n| --- | --- | --- |\n| EVENT_42 | 0.5% | 기타 |", strategy)
    llm = FakeLLM(scripted=['"할인율: 0.5%" [doc:event]'])
    out = ask(graph_with(llm))
    assert out["status"] == "answered"
    assert out["answer"] == 'EVENT_42 — "할인율: 0.5%" [doc:event]'
    assert [c["location"] for c in out["citations"]] == ["표1"]
    assert len(llm.calls) == 1


@pytest.mark.parametrize("strategy,expected", [("structure", False), ("hierarchical", True)])
def test_only_complete_section_can_restore_a_label(manual, graph_with, strategy, expected):
    # The first fragment ends in a plausible but incomplete numeric value.
    size = len("코드: EVENT_42 | 수량: 12")
    manual("event", "| 코드 | 수량 |\n| --- | --- |\n| EVENT_42 | 120개 |", strategy, size)
    value = "120개" if expected else "12"
    out = ask(graph_with(FakeLLM(scripted=[f"{value} [doc:event]"])))
    assert out["hits"][0].is_table_row is expected
    assert out["answer"] == ("EVENT_42 — " if expected else "") + f"{value} [doc:event]"


def test_revoked_table_cannot_supply_a_missing_label(manual, graph_with, after_auth):
    manual("event", "| 코드 | 안내 |\n| --- | --- |\n| EVENT_42 | 안내실 |")
    manual("other", "# 공지\nEVENT_42 안내실")
    after_auth("INSERT INTO document_acl VALUES ('event','user','u_dev1','deny')")
    out = ask(graph_with(FakeLLM(scripted=["안내실 [doc:other]"])))
    assert [h.document_id for h in out["hits"]] == ["other"]
    assert out["answer"] == "안내실 [doc:other]"
