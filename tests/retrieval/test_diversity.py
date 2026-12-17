from datetime import datetime, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from securenexus.policy.classification import Classification
from securenexus.retrieval import search
from securenexus.retrieval.search import Hit, SearchOptions, hybrid_search
from tests.conftest import DEV1, DEV2, EMB, ids


def hit(cid, score, title=""):
    return Hit(cid, cid, title, "", "", Classification.INTERNAL, 1,
               datetime(2026, 1, 1, tzinfo=timezone.utc), True, score)


def test_mmr_uses_max_similarity_and_normalized_relevance():
    hits = [hit("a", .03), hit("b", .029), hit("c", .028), hit("d", .02)]
    pairs = {("a", "b"): 1, ("a", "c"): 0, ("a", "d"): .1,
             ("b", "c"): -1, ("b", "d"): 0, ("c", "d"): .2}
    # b is similar to a even though it is very different from the last pick c.
    assert ids(search._mmr(hits, pairs, 0, set())) == list("acdb")
    assert ids(search._mmr(hits, pairs, .7, set())) == list("acbd")
    assert ids(search._mmr(hits, pairs, .99, set())) == list("abcd")
    assert search._mmr(hits, {}, 1, set()) == hits


def test_equal_scores_preserve_ties_and_identifier_tiers():
    hits = [hit("a", 0, "OPS-17"), hit("b", 0, "OPS-17"), hit("c", 0), hit("d", 0)]
    pairs = {(a.chunk_id, b.chunk_id): float(b.chunk_id == "b")
             for a in hits for b in hits if a.chunk_id < b.chunk_id}
    assert search._mmr(hits, pairs, .5, {"OPS-17"}) == hits
    assert ids(search._mmr(hits, pairs, .5, set())) == list("acdb")


@pytest.mark.parametrize("weight", [-.01, 1.01, float("nan"), float("inf")])
def test_invalid_lambda(weight):
    with pytest.raises(ValueError, match="mmr_lambda"):
        hybrid_search(None, DEV1, "query", EMB, options=SearchOptions(mmr_lambda=weight))


def test_exact_requires_vector():
    with pytest.raises(ValueError, match="vector"):
        hybrid_search(None, DEV1, "query", EMB, options=SearchOptions(legs=frozenset({"keyword"}), exact=True))


@pytest.mark.db
@pytest.mark.parametrize("prior", ["on", "off"])
def test_exact_restores_planner_within_transaction_even_on_failure(db, seeded_corpus, prior):
    db.execute(text("SELECT set_config('enable_indexscan', :prior, true)"), {"prior": prior})
    expected = hybrid_search(db, DEV1, "배포 승인", EMB)
    assert hybrid_search(db, DEV1, "배포 승인", EMB, options=SearchOptions(exact=True)) == expected
    assert db.scalar(text("SHOW enable_indexscan")) == prior
    with pytest.raises(DBAPIError):
        with search._exact_scan(db):
            assert db.scalar(text("SHOW enable_indexscan")) == "off"
            db.execute(text("SELECT 1 / 0"))
    assert db.scalar(text("SHOW enable_indexscan")) == prior


@pytest.mark.db
def test_mmr_uses_stored_vectors_and_respects_budget_and_reranker(db, seeded_corpus, monkeypatch):
    query = "배포"
    original = hybrid_search(db, DEV1, query, EMB)
    assert len(original) >= 4
    for index, h in enumerate(original):
        vec = [0.0] * EMB.dim
        vec[0 if index < 2 else 1] = 1
        db.execute(text("UPDATE chunks SET embedding=CAST(:v AS vector) WHERE id=:id"),
                   {"id": h.chunk_id, "v": str(vec)})

    class FixedOrder:
        def rerank(self, query, hits, k):
            assert set(ids(hits)) == set(ids(original))
            return original

    observed = []
    pairs = search._pair_similarities

    def observe(session, principal, hits):
        observed.append(ids(hits))
        return pairs(session, principal, hits)

    monkeypatch.setattr(search, "_pair_similarities", observe)
    result = hybrid_search(db, DEV1, query, EMB, k=2, reranker=FixedOrder(),
                           options=SearchOptions(mmr_lambda=0, candidates=3))
    assert observed == [ids(original[:3])]
    assert result == [original[0], original[2]]


@pytest.mark.db
def test_mmr_ignores_revoked_hits_and_backfills(db, seeded_corpus):
    events = []
    opts = SearchOptions(mmr_lambda=.5, exact=True)
    hits = hybrid_search(db, DEV2, "ITEM_SWORD_0042", EMB, k=2, options=opts,
                         audit_hook=lambda *args: events.append(args),
                         _before_reauth=lambda: db.execute(text(
                             "DELETE FROM document_acl WHERE document_id='drop_table'")))
    assert ("reauth_drop", ["drop_table"]) in events
    assert set(ids(hits)) == {"manual_deploy", "gdd_boss_x"}
