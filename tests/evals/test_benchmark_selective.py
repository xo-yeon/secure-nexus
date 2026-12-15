import pytest

from evals.benchmark_http import _durations
from evals.benchmark_selective import _calibrate, _quality, _summary


def sample(key, ranked, reason):
    return ({"id": key, "relevant_doc_ids": ["a"]}, list(ranked),
            {"decision": reason, "reranking": 100 if reason == "timeout" else 1, "to_reauth_done": 150})


def test_quality_counts_questions_once_even_when_a_worker_is_busy():
    rows = [sample("q1", "ab", "applied"), sample("q1", "ba", "busy"),
            sample("q2", "ba", "applied"), sample("q3", "ab", "timeout")]
    ref = {"q1": list("ba"), "q2": list("ab"), "q3": list("ab")}
    result = _summary(rows, ref, dict.fromkeys(ref, "public"))
    quality = result["quality"]["public"]
    assert quality["questions"] == 3 and quality["hit@1"] == .5
    assert quality["recall@5"] == 1 and quality["mrr@5"] == .75
    assert quality["gains"] == {"q1": .5} and quality["losses"] == {"q2": 1}
    assert result["executed_rate"] == .75 and result["timeout_rate"] == .25
    assert result["executed_p95_ms"]["reranking"] == 90.1
    with pytest.raises(RuntimeError, match="membership"):
        _quality([sample("q1", "ac", "applied")], ref)
    with pytest.raises(RuntimeError, match="Scoring failed"):
        _summary([sample("q1", "ab", "error")], ref, {"q1": "public"})


def test_annotated_http_durations_are_disjoint():
    t = _durations(dict(received=1, search_start=1.125, reauth_start=1.25, reauth_done=1.5,
                        ready=2, embedding_ms=40, rerank_ms=60, decision="applied"))
    assert t["decision"] == "applied"
    assert t["candidates_and_fusion"] == 25
    assert t["to_reauth_done"] == 500


def test_batch_calibration_uses_each_prefix_and_excludes_warmup(monkeypatch):
    ticks = iter([0, 1] * 10 + [0, .073] * 10)
    # Repeat the warm-up and measured clocks for each batch size.
    import itertools
    clock = itertools.cycle(ticks)
    monkeypatch.setattr("evals.benchmark_selective.perf_counter", lambda: next(clock))
    seen = []

    def score(query, passages):
        seen.append(len(passages))
        return [0] * len(passages)

    times = _calibrate(score, [("query", list("abcd"))] * 10)
    assert seen == [2] * 20 + [3] * 20 + [4] * 20
    assert [row["p95"] for row in times.values()] == [73] * 3


def test_short_candidate_lists_only_calibrate_supported_sizes():
    batches = []

    def score(query, passages):
        batches.append((query, len(passages)))
        return [0] * len(passages)

    times = _calibrate(score, [("one", ["a"]), ("two", ["a", "b"]), ("four", list("abcd"))])
    assert [row["examples"] for row in times.values()] == [2, 1, 1]
    assert set(batches) == {("two", 2), ("four", 2), ("four", 3), ("four", 4)}
