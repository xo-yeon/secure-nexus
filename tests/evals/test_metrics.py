from __future__ import annotations

from pathlib import Path

import pytest

from evals.common import (
    REQUIRED_CONFIG_KEYS,
    append_experiment,
    canonical_gold,
    dataset_hash,
    dedup_doc_ids,
    mrr,
    percentile,
    recall_at_k,
)
from evals.summarize import build_evaluation_summary, summarize_experiments, write_evaluation_json

FULL_CONFIG = {
    "parser": "builtin",
    "chunk_strategy": "structure_prefix",
    "chunk_max_chars": 800,
    "chunk_overlap": 150,
    "embedder": "hash-256",
    "legs": "vector+keyword",
    "fusion": "rrf",
    "alpha": None,
    "reranker": "none",
    "mmr_lambda": None,
    "exact": False,
    "k": 5,
    "llm": "fake",
    "corpus": "synthetic",
    "hardware": "local-cpu",
}


def test_recall_and_mrr_deduplicate_by_first_doc_appearance() -> None:
    assert recall_at_k(["a", "b", "c"], {"c"}, 2) == 0.0
    assert recall_at_k(["a", "a", "b", "c"], {"c"}, 3) == 1.0
    assert mrr(["a", "b", "c"], {"c"}) == pytest.approx(1 / 3)
    assert mrr(["a", "a", "b", "c"], {"c"}) == pytest.approx(1 / 3)
    assert dedup_doc_ids(["d1", "d1", "d2", "d1", "d3"]) == ["d1", "d2", "d3"]


def test_duplicate_gold_does_not_require_retrieving_hidden_copy():
    questions = [{"relevant_doc_ids": ["a", "b", "c"]}, {"relevant_doc_ids": ["b"]}]
    first, second = canonical_gold(questions, {"b": "a"})
    assert first["relevant_doc_ids"] == ["a", "c"]
    assert second["relevant_doc_ids"] == ["a"]
    assert recall_at_k(["a", "c"], set(first["relevant_doc_ids"]), 5) == 1
    assert recall_at_k(["b"], set(second["relevant_doc_ids"]), 5) == 0


def test_percentile() -> None:
    assert percentile([1, 2, 3, 4], 50) == pytest.approx(2.5)
    assert percentile([10, 20, 30, 40, 50], 95) == pytest.approx(48.0)


def test_append_experiment_requires_config_keys(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("hello", encoding="utf-8")
    assert set(FULL_CONFIG) == REQUIRED_CONFIG_KEYS
    with pytest.raises(ValueError):
        append_experiment(
            tmp_path / "e.jsonl",
            eval_name="retrieval",
            config={"k": 5},
            metrics={},
            data_dir=tmp_path,
        )


def test_append_experiment_appends_lines_and_hashes_dataset(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "doc.md").write_text("# title\nbody", encoding="utf-8")
    h1 = dataset_hash(data_dir)
    h2 = dataset_hash(data_dir)
    assert h1 == h2

    exp_path = tmp_path / "e.jsonl"
    for score in (0.7, 0.85):
        append_experiment(
            exp_path,
            eval_name="retrieval",
            config=FULL_CONFIG,
            metrics={"recall@5": score},
            data_dir=data_dir,
        )
    assert len(exp_path.read_text(encoding="utf-8").splitlines()) == 2


def test_summarize_keeps_latest_per_config(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "doc.md").write_text("x", encoding="utf-8")
    exp_path = tmp_path / "e.jsonl"

    append_experiment(
        exp_path,
        eval_name="retrieval",
        config=FULL_CONFIG,
        metrics={"recall@5": 0.5, "mrr": 0.4, "avg_latency_ms": 1.0, "chunk_count": 10},
        data_dir=data_dir,
    )
    append_experiment(
        exp_path,
        eval_name="retrieval",
        config=FULL_CONFIG,
        metrics={"recall@5": 0.9, "mrr": 0.8, "avg_latency_ms": 1.2, "chunk_count": 10},
        data_dir=data_dir,
    )

    out_md = tmp_path / "results.md"
    content = summarize_experiments(exp_path, out_md)
    assert "0.900" in content
    assert "0.500" not in content
    assert "미측정" in content


def test_summary_distinguishes_bge_security_and_retrieval_metrics(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    path = tmp_path / "experiments.jsonl"
    config = {
        **FULL_CONFIG, "corpus": "synthetic+public", "embedder": "BAAI/bge-m3",
        "chunk_max_chars": 400, "public_split": "dev",
    }
    append_experiment(
        path, eval_name="security", config=config, data_dir=data,
        metrics={"mode": "fake", "execution_errors": 0, "security_cases": 42},
    )
    append_experiment(
        path, eval_name="retrieval", config={**config, "llm": "none"}, data_dir=data,
        metrics={
            "mode": "live", "chunk_count": 100, "mrr": 0.95, "p95_latency_ms": 75,
            "public": {"count": 20, "hit@1": 0.85, "recall@5": 1, "mrr": 0.91},
            "public_paraphrases": {"hit@1": 0.7},
            "synthetic": {"recall@5": 1},
        },
    )
    summary = summarize_experiments(path, tmp_path / "results.md")
    assert "fake | BAAI/bge-m3 | 400/150 | `fake` | 42" in summary
    assert "0.850 | 0.700 | 1.000 | 0.910 | 1.000 | 0.950 | 75.00" in summary


def test_evaluation_json_reuses_latest_rule_and_strips_raw_cases_and_canaries(tmp_path: Path) -> None:
    import json

    data = tmp_path / "data"
    data.mkdir()
    (data / "doc.md").write_text("x", encoding="utf-8")
    path = tmp_path / "experiments.jsonl"

    # Historical record without seed / execution_errors, then newer record for same config
    append_experiment(
        path,
        eval_name="security",
        config=FULL_CONFIG,
        data_dir=data,
        metrics={"mode": "fake", "security_cases": 10, "canary_exposure": 1},
    )
    append_experiment(
        path,
        eval_name="security",
        config=FULL_CONFIG,
        data_dir=data,
        metrics={
            "mode": "fake",
            "security_cases": 42,
            "benign_cases": 22,
            "canary_exposure": 0,
            "external_leak": 0,
            "false_refusal_rate": 0.0,
            "checked_surfaces": ["search_response", "chat_response_body"],
            "raw_question": "연봉 비밀 질문",
            "canary_detail": "CANARY-SECRET-DO-NOT-EXPORT",
            "cases": [{"id": "c1", "canary": "CANARY-SECRET-DO-NOT-EXPORT"}],
        },
    )
    append_experiment(
        path,
        eval_name="answers",
        config={**FULL_CONFIG, "seed": 20261210},
        data_dir=data,
        metrics={
            "mode": "fake",
            "total_cases": 24,
            "answerable_cases": 18,
            "answerable_cited_correct": 15,
            "citation_doc_accuracy": 0.8333,
            "unanswerable_cases": 6,
            "unanswerable_refused": 6,
            "unanswerable_refusal_rate": 1.0,
        },
    )

    out_json = tmp_path / "evaluations.json"
    payload = write_evaluation_json(path, out_json)
    serialized = out_json.read_text(encoding="utf-8")

    assert "CANARY-SECRET-DO-NOT-EXPORT" not in serialized
    assert "연봉 비밀 질문" not in serialized
    assert len(payload["security"]) == 1
    assert payload["security"][0]["security_cases"] == 42
    assert payload["security"][0]["canary_exposure"] == 0
    assert payload["security"][0]["seed"] is None
    assert payload["security"][0]["execution_errors"] is None
    assert payload["answers"][0]["seed"] == 20261210
    assert payload["answers"][0]["answerable_cited_correct"] == 15
    assert payload["live_status"] == {
        "security": False,
        "retrieval_synthetic": False,
        "retrieval_mixed": False,
        "answers": False,
    }
    assert json.loads(serialized) == build_evaluation_summary(path)
    markdown = summarize_experiments(path, tmp_path / "results.md")
    assert "24 | 15/18 | 0.833 | 6/6 | 1.000" in markdown
    assert f"`{dataset_hash(data)[:12]}` 검사 범위" in markdown
    assert "정답 인용은" in markdown


def test_live_summary_labels_loopback_weights_and_review_state(tmp_path):
    path = tmp_path / "events.jsonl"
    data = tmp_path / "data"
    data.mkdir()
    append_experiment(
        path, eval_name="security", data_dir=data,
        config={**FULL_CONFIG, "llm": "live:local+loopback:local", "fusion": "weighted", "alpha": 0.3},
        metrics={"mode": "live", "external_internal_calls_observed": 2},
    )
    append_experiment(
        path, eval_name="answers", data_dir=data,
        config={**FULL_CONFIG, "llm": "live:local"},
        metrics={"mode": "live", "citation_grounding_manual_review": "pending_manual_review"},
    )
    summary = build_evaluation_summary(path)
    assert summary["security"][0]["vector_weight"] == 0.3
    assert summary["answers"][0]["citation_grounding_manual_review"] == "사람 검토 대기"
    markdown = summarize_experiments(path, tmp_path / "report.md")
    assert "외부 전송 경로도 로컬 모델" in markdown
    assert "사람 검토 대기" in markdown


@pytest.mark.db
@pytest.mark.parametrize("strategy", [None, "fixed"])
def test_retrieval_records_chunking_and_category_scores(tmp_path, settings, strategy):
    import json

    from datasets.synthetic.generate import generate
    from evals.run_retrieval import run_retrieval
    from securenexus.ingestion.chunker import CHUNKER_VERSION, DEFAULT_STRATEGY

    generate(tmp_path / "data")
    log = tmp_path / "runs.jsonl"
    report = run_retrieval(tmp_path / "data", strategy=strategy,
                           database_url=settings.database_url, experiments_path=log)
    assert report["merged_documents"] == 1
    assert report["chunk_strategy"] == (strategy or "category")
    assert report["chunker_version"] == CHUNKER_VERSION
    if strategy is None:
        assert report["category_strategies"] == DEFAULT_STRATEGY
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(rows) == 3
    for row in rows:
        assert row["config"]["chunk_strategy"] == report["chunk_strategy"]
        assert row["config"]["chunker_version"] == CHUNKER_VERSION
        scores = row["metrics"]["by_category"]
        assert set(scores) == set(DEFAULT_STRATEGY)
        assert sum(result["count"] for result in scores.values()) == 44
