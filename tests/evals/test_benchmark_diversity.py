import pytest

from evals.benchmark_diversity import _scan_node, _score, _summary


def test_plan_checks_candidate_scan_only():
    plan = {"Plans": [
        {"Relation Name": "chunks", "Alias": "indexed", "Node Type": "Seq Scan"},
        {"Plans": [{"Relation Name": "chunks", "Alias": "c", "Node Type": "Index Scan",
                    "Index Name": "idx_chunks_embedding_hnsw"}]},
    ]}
    assert _scan_node(plan) == "idx_chunks_embedding_hnsw"
    assert _scan_node(plan["Plans"][0]) is None


def test_short_results_and_repeats_use_separate_denominators():
    query = {"id": "q", "relevant_doc_ids": ["a", "b"]}
    row = _score(query, ["a"], {"a", "b"}, [1, 2, 3])
    summary = _summary([{**row, "scan": "Seq Scan", "short": True, "overlap": .25}])
    assert summary["count"] == summary["fewer_than_exact"] == 1
    assert summary["p50_ms"] == 2 and summary["recall@5"] == .5
    assert summary["chunk_recall_vs_exact"] == .25
    assert _summary([{**row, "similarity": None, "repeated": 0, "hits": 1}])["mean_pair_cosine"] is None


def test_score_rejects_even_out_of_scope_candidates_beyond_k():
    with pytest.raises(AssertionError):
        _score({"id": "q", "relevant_doc_ids": ["a"]}, list("abcdef"), set("abcde"), [1])
