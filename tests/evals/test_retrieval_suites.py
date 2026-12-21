import json

import pytest

from datasets.synthetic.generate import generate
from evals import run_retrieval as runner
from evals.benchmark_diversity import _score
from evals.common import read_jsonl
from evals.summarize import build_evaluation_summary, summarize_experiments


def test_all_grid_shares_exactly_one_anchor():
    layouts = runner._layouts("all", None, None, 150)
    assert len(layouts) == 15
    assert [key for key, anchor in layouts.items() if anchor] == [(None, 800)]
    assert runner._layouts("chunking", "fixed", "400,800,400", 50) == {
        ("fixed", 400): False, ("fixed", 800): False,
    }
    assert runner._layouts("basic", None, None, 150) == {(None, 800): True}
    assert runner._layouts("ranking", "structure", 400, 150) == {("structure", 400): True}


@pytest.mark.parametrize("suite,sizes", [
    ("unknown", 800), ("all", "800,100"), ("basic", "400,800"), ("ranking", "800,"),
])
def test_invalid_suite_fails_before_loading(suite, sizes, tmp_path):
    with pytest.raises(ValueError):
        runner.run_retrieval(tmp_path, suite=suite, max_chars=sizes)


def test_full_mrr_and_top_five_do_not_share_depth():
    docs = list("abcdef")
    q = {"id": "example", "relevant_doc_ids": ["f"]}
    full = _score(q, docs, set(docs), [1], depth=20)
    top = _score(q, docs, set(docs), [1])
    assert full["recall@5"] == top["recall@5"] == top["mrr"] == 0
    assert full["mrr"] == 1 / 6


@pytest.mark.db
def test_all_includes_real_scans_and_publishes_distinct_rows(tmp_path, settings):
    data = tmp_path / "data"
    generate(data)
    path = data / "golden/retrieval.jsonl"
    queries = read_jsonl(path)
    # One synthetic and one test question. A dev question must not enter any mode.
    cases = [queries[0], dict(queries[1], split="dev"), dict(queries[2], split="test")]
    path.write_text("".join(json.dumps(q) + "\n" for q in cases))
    log = tmp_path / "runs.jsonl"
    report = runner.run_retrieval(
        data, suite="all", max_chars="400,800", strategy="fixed", candidates=5,
        public_split="test", database_url=settings.database_url,
        experiments_path=log, report_path=tmp_path / "report.json",
    )
    assert json.loads((tmp_path / "report.json").read_text()) == report
    results = report["results"]
    assert len(results) == len(read_jsonl(log)) == 17
    assert results["fixed-800/sql-hnsw"]["plans"] == {"idx_chunks_embedding_hnsw": 2}
    assert "idx_chunks_embedding_hnsw" not in results["fixed-800/sql-exact"]["plans"]
    assert all(r["public"]["count"] == r["synthetic"]["count"] == 1 for r in results.values())
    assert all(r["count"] == 2 and r["chunk_count"] > 0 for r in results.values())
    assert not any("selective" in key for key in results)
    assert report["configs"]["fixed-800/vector-exact"]["exact"]
    assert report["configs"]["fixed-800/mmr_0.5_cap2"]["per_document"] == 2
    assert report["configs"]["fixed-800/weighted-0.7"]["alpha"] == 0.7

    # Repeating the same config replaces its summary only for the same dataset.
    row = read_jsonl(log)[0]
    row["metrics"].update({"hit@1": 0.125, "secret": "PRIVATE_RAW_CASE"})
    with log.open("a") as fh:
        for digest in (row["dataset_hash"], "different"):
            fh.write(json.dumps({**row, "dataset_hash": digest}) + "\n")
    summary = build_evaluation_summary(log)
    assert len(summary["retrieval"]) == 18
    assert summary["retrieval"][0]["hit_at_1"] == .125
    assert "PRIVATE_RAW_CASE" not in json.dumps(summary)
    md = summarize_experiments(log, tmp_path / "results.md")
    for term in ("후보 SQL · hnsw", "MRR@5", "MMR λ=0.7", "문서당 2", "α=0.3", "fixed 400/150"):
        assert term in md


@pytest.mark.db
def test_failed_layout_does_not_publish_partial_suite(tmp_path, settings, monkeypatch):
    data = tmp_path / "data"
    generate(data)
    log = tmp_path / "log.jsonl"
    log.write_text("existing\n")
    original = runner.load_dataset

    def load(*args, **kwargs):
        if kwargs["max_chars"] == 800:
            raise RuntimeError("second layout")
        return original(*args, **kwargs)

    monkeypatch.setattr(runner, "load_dataset", load)
    with pytest.raises(RuntimeError, match="second layout"):
        runner.run_retrieval(data, suite="chunking", strategy="fixed", max_chars="400,800",
                             experiments_path=log, database_url=settings.database_url)
    assert log.read_text() == "existing\n"


def test_report_never_overwrites_experiment_log(tmp_path):
    log = tmp_path / "experiment.jsonl"
    log.write_text("keep\n")
    with pytest.raises(ValueError, match="separate paths"):
        runner.run_retrieval(tmp_path, experiments_path=log, report_path=log)
    assert log.read_text() == "keep\n"


def test_live_reranker_observes_all_decisions_and_uses_only_calibration_questions(monkeypatch):
    from types import SimpleNamespace

    calibrated = []

    class Local:
        def __call__(self, query, passages, *, max_tokens):
            calibrated.append((query, max_tokens))
            return [1] * len(passages)

    def lookup(session, user, query, embedder, *, k, options, reranker=None):
        hits = [SimpleNamespace(title="example", text="text", document_id=i) for i in range(4)]
        if reranker is not None:
            return reranker.reorder(query, hits, received=runner.perf_counter(), agreed=True,
                                    priority=lambda h: (1, 0))
        return hits

    monkeypatch.setattr(runner, "BgeScorer", Local)
    monkeypatch.setattr(runner, "hybrid_search", lookup)
    query = {"id": "q", "query": "test", "user": "u", "relevant_doc_ids": [0]}
    rows, info = runner._reranked(None, None, [dict(query, query="dev")], [query], {"u": None},
                                  {"u": set(range(4))}, 20, 5)
    assert rows[0]["hit@1"] == 1
    assert info["rerank_decisions"] == {"agreement": 1}
    assert set(calibrated) == {("dev", 128)}
