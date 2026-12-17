from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from securenexus.ingestion.pipeline import DocMeta, delete_document, ingest_document
from securenexus.policy.access import AclEntry
from securenexus.policy.classification import Classification
from securenexus.retrieval import search
from securenexus.retrieval.search import SearchOptions, hybrid_search
from tests.conftest import DEV1, DEV2, EMB, ids

pytestmark = pytest.mark.db

ALLOW = AclEntry("group", "dev", "allow")
DENY = AclEntry("user", DEV1.user_id, "deny")
DIVERSITY = SearchOptions(mmr_lambda=0.5, exact=True)
OPTIONS = [
    SearchOptions(), SearchOptions(fusion="weighted", alpha=0.7),
    SearchOptions(legs=frozenset({"vector"})), SearchOptions(legs=frozenset({"keyword"})),
]


@pytest.fixture
def add(db, settings, seeded_org):
    def write(doc, version, *, family="deploy", acl=(ALLOW,), tenant=DEV1.tenant_id,
              body=None, level=Classification.INTERNAL):
        return ingest_document(
            db, doc_id=doc, tenant_id=tenant, title="배포 매뉴얼", classification=level,
            acl=list(acl), source_type="md", data=(body or f"배포 승인 절차 OPS-17 {doc}").encode(),
            meta=DocMeta("u_dev1", datetime(2026, 6, 30 - version, tzinfo=timezone.utc), family, version),
            embedder=EMB, settings=settings,
        )
    return write


@pytest.mark.parametrize("options", OPTIONS[:2])
def test_latest_version_ranks_above_superseded(db, add, options):
    add("old", 1)
    add("new", 3)
    seen = []

    class Observe:
        def rerank(self, query, hits, k):
            seen.extend(hits)
            return hits

    hits = hybrid_search(db, DEV1, "배포 승인 절차", EMB, options=options, reranker=Observe())
    assert ids(seen) == ids(hits) == ["new", "old"]
    assert [h.is_latest for h in hits] == [True, False]
    assert hits[0].version == 3 and hits[0].updated_at < hits[1].updated_at
    db.execute(text("UPDATE documents SET family_id='other' WHERE id='new'"))
    unadjusted = {h.document_id: h.score for h in hybrid_search(db, DEV1, "배포 승인 절차", EMB, options=options)}
    assert hits[1].score == unadjusted["old"] * 0.5
    assert hits[0].score == unadjusted["new"]


@pytest.mark.parametrize("options", [*OPTIONS, DIVERSITY])
def test_unreadable_newer_version_does_not_penalize_readable_one(db, add, options):
    add("old", 1)
    add("other", 9, family="sibling")
    baseline = hybrid_search(db, DEV1, "OPS-17", EMB, options=options)
    assert len(baseline) == 2
    add("denied", 2, acl=[ALLOW, DENY])
    add("foreign", 3, tenant="helix_bio")
    add("restricted", 4, level=Classification.RESTRICTED)
    add("hr", 5, acl=[AclEntry("group", "hr", "allow")])
    add("removed", 6)
    delete_document(db, "removed")
    assert add("copy", 7, body="배포 승인 절차 OPS-17 old").duplicate_of == "old"
    assert hybrid_search(db, DEV1, "OPS-17", EMB, options=options) == baseline
    flags = {h.document_id: h.is_latest for h in hybrid_search(db, DEV2, "OPS-17", EMB, options=options)}
    assert flags == {"denied": True, "old": False, "other": True}


def test_newer_version_outside_candidate_budget_and_pending_reindex(db, add):
    add("old", 1, body="BANANA")
    opts = SearchOptions(legs=frozenset({"keyword"}), candidates=1)

    def one():
        return hybrid_search(db, DEV1, "BANANA", EMB, k=1, options=opts)[0]

    original = one()
    add("new", 2, body="ORANGE")
    hit = one()
    assert hit.document_id == "old" and not hit.is_latest
    assert hit.score == original.score  # Keyword-only is a raw comparison mode.
    assert add("copy", 3, body="ORANGE").duplicate_of == "new"
    assert delete_document(db, "new") == ["copy"]
    assert one() == original
    add("copy", 3, body="ORANGE")
    assert not one().is_latest


def test_identifier_only_candidates_have_version_flags(db, add, monkeypatch):
    add("old", 1)
    add("new", 2)
    monkeypatch.setattr(search, "_fetch_vector_candidates", lambda *args: [])
    monkeypatch.setattr(search, "_fetch_keyword_candidates", lambda *args: [])
    hits = hybrid_search(db, DEV1, "OPS-17", EMB)
    assert {h.version: h.is_latest for h in hits} == {1: False, 2: True}
    assert all(h.score == 0 for h in hits)


def test_latest_rechecked_when_newer_version_disappears(db, add):
    add("old", 1)
    add("new", 2)
    before = hybrid_search(db, DEV1, "배포 승인 절차", EMB)
    assert not next(h for h in before if h.document_id == "old").is_latest
    hit, = hybrid_search(db, DEV1, "배포 승인 절차", EMB,
                         _before_reauth=lambda: delete_document(db, "new"))
    assert hit.document_id == "old" and hit.is_latest
    assert hit.score == 2 * next(h.score for h in before if h.document_id == "old")


def test_no_family_means_standalone(db, add):
    add("first", 1)
    add("second", 2)
    db.execute(text("UPDATE documents SET family_id=NULL"))
    hits = hybrid_search(db, DEV1, "배포 승인 절차", EMB)
    assert len(hits) == 2 and all(h.is_latest for h in hits)


@pytest.mark.parametrize("query,expected", [
    ("배포 승인 절차 v1", "old"),
    ("배포 승인 절차 Ｖ１의", "old"),
    ("배포 승인 절차 v10", "new"),
    ("배포 승인 절차 OPS-V1", "new"),
    ("배포 승인 절차 v1.2", "new"),
    ("배포 승인 절차 v1 v2", "new"),
])
@pytest.mark.parametrize("options", [SearchOptions(), DIVERSITY])
def test_explicit_version_only_moves_siblings(db, add, query, expected, options):
    add("old", 1)
    add("new", 2)
    hits = hybrid_search(db, DEV1, query, EMB, options=options)
    assert hits[0].document_id == expected
    assert {h.document_id: h.is_latest for h in hits} == {"old": False, "new": True}


@pytest.mark.parametrize("options", [SearchOptions(), DIVERSITY])
def test_explicit_version_preserves_exact_identifier_priority(db, add, options):
    add("old", 1, body="배포 매뉴얼")
    add("new", 2)
    assert ids(hybrid_search(db, DEV1, "OPS-17 v1", EMB, options=options)) == ["new", "old"]


@pytest.mark.parametrize("options", OPTIONS[2:])
def test_single_leg_preserves_original_order_and_scores(db, add, options):
    add("old", 1)
    add("new", 2)

    def ranked():
        return hybrid_search(db, DEV1, "배포 승인 절차 v1", EMB, options=options)

    hits = ranked()
    assert {h.version: h.is_latest for h in hits} == {1: False, 2: True}
    db.execute(text("UPDATE documents SET family_id='different' WHERE id='new'"))
    assert [(h.chunk_id, h.score) for h in hits] == [(h.chunk_id, h.score) for h in ranked()]


def test_hybrid_penalty_checks_versions_outside_both_limits(db, add, monkeypatch):
    add("old", 1, body="BANANA")
    add("new", 2, body="ORANGE")
    # Query the exact old vector while limiting each leg to one candidate.
    source = db.scalar(text("SELECT embed_text FROM chunks WHERE document_id='old'"))
    vector = EMB.embed([source])[0]
    monkeypatch.setattr(EMB, "embed", lambda texts: [vector])
    hit, = hybrid_search(db, DEV1, "BANANA", EMB, k=1, options=SearchOptions(candidates=1))
    assert hit.document_id == "old" and not hit.is_latest
    assert hit.score == pytest.approx(0.5 * 2 / 61)


@pytest.mark.parametrize("options", [SearchOptions(), DIVERSITY])
def test_group_revocation_mid_search_removes_penalty_and_stale_ranking(db, add, options):
    direct = [AclEntry("user", DEV1.user_id, "allow")]
    add("old", 1, acl=direct)
    add("new", 2)
    add("other", 1, family="other", acl=direct)
    raw = hybrid_search(db, DEV1, "배포 승인 절차", EMB, options=options)
    old = next(h for h in raw if h.document_id == "old")
    assert not old.is_latest

    def revoke():
        db.execute(text("DELETE FROM memberships WHERE user_id='u_dev1'"))

    verified = hybrid_search(db, DEV1, "배포 승인 절차", EMB, options=options, _before_reauth=revoke)
    assert set(ids(verified)) == {"old", "other"}
    assert all(h.is_latest for h in verified)
    assert next(h.score for h in verified if h.document_id == "old") == 2 * old.score
    assert verified == sorted(verified, key=lambda h: (-h.score, h.chunk_id))
