import pytest

from evals.benchmark_rrf import _summarize


def test_rrf_timings_count_repeats_but_accuracy_counts_questions():
    good = ("a", ["right"], {"total": 10}, {"right"}, "korean_paraphrase")
    miss = ("b", ["wrong"], {"total": 20}, {"right"}, "api_term")
    result = _summarize([good, good, miss, miss], {"a": [], "b": ["right"]})
    assert result["requests"] == 4
    assert result["count"] == 2
    assert result["hit@1"] == result["recall@5"] == result["mrr"] == 0.5
    assert result["paraphrases"]["hit@1"] == 1
    assert result["gains"] == ["a"]
    assert result["losses"] == ["b"]
    assert result["ms"]["total"] == {"p50": 15, "p95": 20}
    with pytest.raises(RuntimeError, match="Unstable"):
        _summarize([good, ("a", *miss[1:])], {"a": []})
