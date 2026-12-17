from datetime import datetime, timezone
from threading import Event
from time import perf_counter

import pytest
from sqlalchemy import text

from securenexus.retrieval import search
from securenexus.retrieval.selective import SelectiveReranker
from tests.conftest import DEV1, EMB, ids


def row(key, title="", body=""):
    return dict(chunk_id=key, document_id=key[0], title=title or key[0], location="",
                text=body or key, classification="internal", version=1, family_id=None, is_latest=True,
                updated_at=datetime.now(timezone.utc))


@pytest.fixture
def run(monkeypatch):
    monkeypatch.setattr(search, "_fetch_identifier_candidates", lambda *args: [])
    monkeypatch.setattr(search, "_reauthorize_hits", lambda db, user, hits, audit: hits)

    def ranked(worker, vec, kw=(), query="배포", **kwargs):
        monkeypatch.setattr(search, "_fetch_vector_candidates", lambda *args: vec)
        monkeypatch.setattr(search, "_fetch_keyword_candidates", lambda *args: kw)
        hits = search.hybrid_search(None, DEV1, query, EMB, reranker=worker, k=10, **kwargs)
        return [h.chunk_id for h in hits]

    return ranked


def reverse(query, passages):
    return list(range(len(passages)))


@pytest.mark.parametrize("size", [2, 3, 4])
def test_only_representatives_move_and_missing_leg_is_not_agreement(run, size):
    rows = [row(k) for k in ("a1", "a2", "a3", "b1", "c1", "d1", "e1")]
    calls = []

    def score(q, passages):
        calls.append((q, passages))
        return reverse(q, passages)

    with SelectiveReranker(score, {size: 1}, limit=size) as worker:
        expected = [x + "1" for x in "abcde"]
        expected[:size] = reversed(expected[:size])
        assert run(worker, rows) == expected
        assert calls == [("배포", [f"{x}\n{x}1" for x in "abcd"[:size]])]
        assert run(worker, rows, per_document=2) == [expected[0], "a2", *expected[1:]]


def test_only_matching_identifier_bucket_can_move(run):
    seen = []
    rows = [row("a", "OPS-17"), row("b", body="OPS-17"), row("c", body="OPS-17"), row("d")]
    with SelectiveReranker(reverse, {2: 1}, observe=lambda reason, *_: seen.append(reason)) as w:
        assert run(w, [], []) == []
        assert run(w, rows[:1]) == ["a"]
        assert run(w, rows, rows, "OPS-17") == list("abcd")
        assert run(w, rows[1:], query="OPS-17") == list("cbd")
        assert run(w, [row("a", "OPS-17"), row("b", "OPS-17"), *rows[2:]],
                   query="OPS-17") == list("bacd")
        assert run(w, [row("a", body="OPS-17 QA-2"), row("b", body="OPS-17")],
                   query="OPS-17 QA-2 HR-3") == list("ab")
        assert run(w, rows, rows) == list("abcd")
    assert seen == ["too_few", "too_few", "unique_title", "applied", "applied", "priority", "agreement"]
    with SelectiveReranker(reverse, {4: 1}, always=True) as w:
        assert run(w, rows, rows) == list("dcba")
        assert run(w, rows, rows, "OPS-17") == list("abcd")


def test_leg_agreement_must_include_fused_winner_and_ties_are_stable(run):
    a, b, c = [row(k) for k in ("a", "b", "c")]
    # Distinct chunks from document c head both lists, but a wins fusion.
    with SelectiveReranker(reverse, {3: 1}) as w:
        assert run(w, [c, a, b], [row("c2"), a, b]) == ["c", "b", "a"]
    with SelectiveReranker(lambda q, p: [1, 1, 1], {3: 1}) as w:
        assert run(w, [c, a, b]) == ["c", "a", "b"]


@pytest.mark.parametrize("model,p95,elapsed,why", [
    (None, {2: 1}, 0, "unready"), (reverse, {}, 0, "unready"),
    (reverse, {2: 110}, 0, "budget"), (reverse, {2: 70}, .400, "budget"),
    (reverse, {2: 0}, .500, "budget"), (lambda *_: 1/0, {2: 1}, 0, "error"),
    (lambda *_: [0], {2: 1}, 0, "error"), (lambda *_: [1, float("nan")], {2: 1}, 0, "error"),
])
def test_fallback(run, model, p95, elapsed, why):
    seen = []
    with SelectiveReranker(model, p95, observe=lambda reason, *_: seen.append(reason)) as w:
        assert run(w, [row("a"), row("b")], received=perf_counter() - elapsed) == ["a", "b"]
    assert seen == [why]


def test_timeout_holds_slot_and_discards_late_result(run):
    release = Event()
    seen = []
    calls = []

    def blocked(query, passages):
        calls.append(query)
        release.wait(3)
        return [0, 1]

    rows = [row("a"), row("b")]
    with SelectiveReranker(blocked, {2: 1}, observe=lambda reason, *_: seen.append(reason)) as w:
        try:
            first = run(w, rows)
            assert run(w, rows) == ["a", "b"]
            assert seen == ["timeout", "busy"]
        finally:
            release.set()
    assert first == ["a", "b"]
    assert calls == ["배포"]


@pytest.mark.db
@pytest.mark.parametrize("mode", ["applied", "budget", "error", "timeout"])
def test_reranking_never_bypasses_revocation(db, seeded_corpus, mode):
    release = Event()
    events, audited = [], []

    def score(query, passages):
        if mode == "error":
            raise RuntimeError
        if mode == "timeout":
            release.wait(3)
        return reverse(query, passages)

    def revoke():
        db.execute(text("DELETE FROM document_acl WHERE document_id = 'gdd_boss_x'"))

    with SelectiveReranker(score, {n: 200 if mode == "budget" else 1 for n in (2, 3, 4)},
                           always=True, observe=lambda reason, *_: events.append(reason)) as w:
        try:
            hits = search.hybrid_search(db, DEV1, "보스 X 기획", EMB, k=2, reranker=w,
                                        _before_reauth=revoke, audit_hook=lambda _, docs: audited.extend(docs))
        finally:
            release.set()
    assert events == [mode]
    assert len(hits) == 2 and "gdd_boss_x" not in ids(hits)
    assert "gdd_boss_x" in audited


def test_reauthorization_error_propagates(run, monkeypatch):
    def fail(*args):
        raise RuntimeError("reauth unavailable")

    monkeypatch.setattr(search, "_reauthorize_hits", fail)
    with SelectiveReranker(reverse, {2: 1}) as w, pytest.raises(RuntimeError, match="reauth"):
        run(w, [row("a"), row("b")])
