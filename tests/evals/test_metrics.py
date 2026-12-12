from __future__ import annotations

from pathlib import Path

import pytest

from evals.common import (
    REQUIRED_CONFIG_KEYS,
    append_experiment,
    dataset_hash,
    dedup_doc_ids,
    mrr,
    percentile,
    recall_at_k,
)
from evals.summarize import summarize_experiments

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
