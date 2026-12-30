"""Run retrieval suites, rebuilding an isolated database for each chunk layout."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from functools import partial
import hashlib
import json
from pathlib import Path
from time import perf_counter
from typing import Literal
from uuid import uuid4

from sqlalchemy import text

from evals import benchmark_diversity as diversity
from evals.benchmark_selective import _calibrate
from evals.common import (
    append_experiment, canonical_gold, chunk_config, dataset_hash, default_hardware_label,
    duplicate_map, read_jsonl, recall_at_k, report_header,
)
from evals.retrieval_metrics import _build_principals, breakdown
from evals.rrf_holdout import readable_ids
from evals.run_security import _create_isolated_db, _drop_isolated_db
from scripts.load_dataset import load_dataset
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.embeddings.base import BgeM3Embedder, HashEmbedder
from securenexus.ingestion.chunker import STRATEGIES, ChunkStrategy
from securenexus.retrieval import search
from securenexus.retrieval.search import SearchOptions, hybrid_search
from securenexus.retrieval.selective import BgeScorer, SelectiveReranker


def _layouts(suite, strategy, max_chars, overlap):
    if suite not in {"basic", "chunking", "ranking", "all"}:
        raise ValueError(f"Unknown retrieval suite: {suite}")
    grid = suite in {"chunking", "all"}
    if strategy is not None and strategy not in STRATEGIES:
        raise ValueError("Unknown chunk strategy")
    if max_chars is None:
        sizes = (400, 800, 1200) if grid else (800,)
    else:
        sizes = tuple(dict.fromkeys(int(n) for n in str(max_chars).split(",")))
    if not grid and len(sizes) != 1:
        raise ValueError("Use chunking or all for multiple chunk sizes")
    if any(not 0 <= overlap < size for size in sizes):
        raise ValueError("Require 0 <= overlap < every chunk size")
    strategies = (*STRATEGIES, None) if grid and strategy is None else (strategy,)
    # all shares its baseline with the grid, even for a user-specified layout.
    anchor = (strategy, 800 if 800 in sizes else sizes[0])
    return {(kind, size): (kind, size) == anchor and suite != "chunking"
            for kind in strategies for size in sizes}


def _standard_modes(suite, anchor, candidates):
    if anchor:
        yield "keyword", SearchOptions(legs=frozenset({"keyword"}), candidates=candidates)
        yield "vector", SearchOptions(legs=frozenset({"vector"}), candidates=candidates)
    yield "vector+keyword", SearchOptions(candidates=candidates)
    if anchor and suite in {"ranking", "all"}:
        for alpha in (0.3, 0.5, 0.7):
            yield f"weighted-{alpha}", SearchOptions(fusion="weighted", alpha=alpha, candidates=candidates)
        yield "vector-exact", SearchOptions(legs=frozenset({"vector"}), exact=True, candidates=candidates)


@contextmanager
def _isolated_db(cfg, embedder):
    name = f"nexus_eval_ret_{uuid4().hex}"
    admin, engine, url = _create_isolated_db(cfg.database_url, name, embedder.dim)
    try:
        with session_scope(engine) as session:
            yield session, cfg.model_copy(update={"database_url": url})
    finally:
        _drop_isolated_db(admin, engine, name)


def _score_search(session, embedder, queries, users, allowed, options, k, reranker=None):
    rows = []
    for q in queries:
        start = perf_counter()
        hits = hybrid_search(session, users[q["user"]], q["query"], embedder, k=options.candidates,
                             options=options, reranker=reranker)
        elapsed = (perf_counter() - start) * 1000
        docs = [h.document_id for h in hits]
        row = diversity._score(q, docs, allowed[q["user"]], [elapsed], depth=options.candidates)
        if k != 5:
            row[f"recall@{k}"] = recall_at_k(docs, set(q["relevant_doc_ids"]), k)
        rows.append(row)
    return rows


def _reranked(session, embedder, calibration, queries, users, allowed, candidates, k):
    scorer = BgeScorer()
    score = partial(scorer, max_tokens=128)
    opts = SearchOptions(candidates=candidates)
    examples = []
    for q in calibration:
        hits = hybrid_search(session, users[q["user"]], q["query"], embedder, k=4, options=opts)
        examples.append((q["query"], [f"{h.title}\n{h.text}" for h in hits]))
    calibrated = _calibrate(score, examples)
    p95 = {n: row["p95"] for n, row in calibrated.items()}
    decisions = Counter()

    def observe(reason, size, ms):
        decisions[reason] += 1

    with SelectiveReranker(score, p95, limit=4, observe=observe) as worker:
        rows = _score_search(session, embedder, queries, users, allowed, opts, k, worker)
    if decisions["error"] or sum(decisions.values()) != len(queries):
        raise RuntimeError("Incomplete selective reranking evaluation")
    return rows, {"rerank_decisions": dict(decisions), "calibration_ms": calibrated}


def run_retrieval(
    data_dir: Path,
    *,
    embedder_name: Literal["hash", "bge-m3"] = "hash",
    suite: str = "basic",
    k: int = 5,
    candidates: int = 20,
    strategy: ChunkStrategy | None = None,
    max_chars: int | str | None = None,
    overlap: int = 150,
    public_split: Literal["dev", "test"] = "dev",
    database_url: str | None = None,
    experiments_path: Path | None = Path("evals/experiments.jsonl"),
    report_path: Path | None = None,
) -> dict:
    if report_path and experiments_path and Path(report_path).resolve() == Path(experiments_path).resolve():
        raise ValueError("Use separate paths for the report and experiment log")
    layouts = _layouts(suite, strategy, max_chars, overlap)
    if not 0 < k <= candidates:
        raise ValueError("Require candidates >= k > 0")
    if suite in {"ranking", "all"} and k != 5:
        raise ValueError("The diversity comparison uses k=5")
    if embedder_name not in ("hash", "bge-m3"):
        raise ValueError("Unknown embedder")
    data_dir = Path(data_dir)
    manifest_path = data_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    corpus = manifest.get("corpus", "synthetic")
    seed = manifest.get("seed", 20261210)
    gold = read_jsonl(data_dir / "golden/retrieval.jsonl")
    selected = [q for q in gold if q.get("split", public_split) == public_split]
    has_public = any("split" in q for q in selected)
    if not selected or (corpus in {"synthetic+public", "synthetic+public-expanded"} and not has_public):
        raise ValueError("Missing questions for selected split")
    if len({q["id"] for q in selected}) != len(selected):
        raise ValueError("Duplicate retrieval question IDs")
    # Never calibrate on the public test split.
    calibration = [q for q in gold if q.get("split") == "dev"] or [q for q in gold if "split" not in q][:20]
    users = _build_principals(json.loads((data_dir / "org.json").read_text()))
    docs = json.loads((data_dir / "documents.json").read_text())
    categories = {d["id"]: d["meta"].get("category", "general") for d in docs}
    mode = "fake" if embedder_name == "hash" else "live"
    embedder = HashEmbedder() if mode == "fake" else BgeM3Embedder()
    base = Settings()
    cfg = base.model_copy(update={"database_url": database_url or base.database_url,
                                  "demo_mode": mode, "embed_dim": embedder.dim})
    search_hash = hashlib.sha256(Path(search.__file__).read_bytes()).hexdigest()[:12]
    shared = {
        "parser": "builtin", "embedder": embedder.name, "k": k, "llm": "none",
        "corpus": corpus, "public_split": public_split if has_public else None,
        "search_hash": search_hash, "seed": seed, "candidates": candidates,
        "hardware": default_hardware_label(),
    }
    report = {
        "header": report_header(seed, {"mode": mode, "embedder": embedder.name}),
        "suite": suite, "search_hash": search_hash, "corpus": corpus,
        "public_split": shared["public_split"], "dataset_hash": dataset_hash(data_dir),
        "k": k, "candidate_budget": candidates,
        "dedup_rule": "first_chunk_appearance_per_document",
        "short_result_policy": "evaluate_returned_without_padding",
        "results": {}, "configs": {},
    }
    for (kind, size), anchor in layouts.items():
        layout = chunk_config(kind, size, overlap)
        prefix = f"{kind or 'category'}-{size}/" if len(layouts) > 1 else ""
        with _isolated_db(cfg, embedder) as (session, settings):
            start = perf_counter()
            load_dataset(session, data_dir, embedder, settings, strategy=kind, max_chars=size, overlap=overlap)
            load_seconds = round(perf_counter() - start, 3)
            copies = duplicate_map(session)
            queries = canonical_gold(selected, copies)
            allowed = readable_ids({d["id"]: d for d in docs if d["id"] not in copies}, users)
            count = session.scalar(text("SELECT count(*) FROM chunks"))
            if len(layouts) == 1:
                report.update(layout, merged_documents=len(copies))

            def record(label, opts, rows, *, cap=1, probe=None, bounded=False, rerank=None):
                name = prefix + label
                config = {
                    **shared, **layout,
                    "legs": "vector+keyword" if len(opts.legs) == 2 else next(iter(opts.legs)),
                    "protocol": "diversity" if bounded else "standard",
                    "fusion": opts.fusion, "alpha": opts.alpha if opts.fusion == "weighted" else None,
                    "reranker": "selective4" if rerank else "none",
                    "mmr_lambda": opts.mmr_lambda, "exact": opts.exact,
                    "per_document": cap, "mrr_depth": 5 if bounded else candidates,
                    "latency_scope": "vector_sql" if probe else "search",
                    "vector_plan": (probe or ("exact" if opts.exact else "auto"))
                                   if "vector" in opts.legs else None,
                }
                if rerank:
                    config.update(reranker_model=BgeScorer.name, reranker_revision=BgeScorer.revision,
                                  reranker_tokens=128)
                summary = diversity._summary(rows)
                metrics = {
                    **summary, **breakdown(queries, rows, categories),
                    "low_doc_le_10": diversity._summary([row for row in rows if row["low"]]),
                    "mode": mode, "p95_latency_ms": summary["p95_ms"],
                    "chunk_count": count, "load_seconds": load_seconds, "candidate_budget": candidates,
                    "merged_documents": len(copies), "short_result_policy": report["short_result_policy"],
                    **(rerank or {}),
                }
                if k != 5:
                    metrics[f"recall@{k}"] = round(sum(row[f"recall@{k}"] for row in rows) / len(rows), 4)
                report["results"][name] = metrics
                report["configs"][name] = config

            for label, opts in _standard_modes(suite, anchor, candidates):
                rows = _score_search(session, embedder, queries, users, allowed, opts, k)
                record(label, opts, rows)
            if anchor and suite in {"ranking", "all"}:
                if mode == "live":
                    rows, info = _reranked(session, embedder, calibration, queries, users, allowed, candidates, k)
                    record("selective4", SearchOptions(candidates=candidates), rows, rerank=info)
                samples = diversity.collect_samples(session, embedder, 1, queries, users, allowed, candidates)
                for plan in diversity.SCANS:
                    opts = SearchOptions(legs=frozenset({"vector"}), exact=plan == "exact", candidates=candidates)
                    record(f"sql-{plan}", opts, samples[plan], probe=plan, bounded=True)
                for label, weight in diversity.HYBRID.items():
                    for cap in (1, 2):
                        key = f"{label}_cap{cap}"
                        record(key, SearchOptions(mmr_lambda=weight, candidates=candidates),
                               samples[key], cap=cap, bounded=True)

    # Publish only after every requested layout succeeded.
    if experiments_path is not None:
        for name, metrics in report["results"].items():
            append_experiment(experiments_path, eval_name="retrieval", config=report["configs"][name],
                              metrics=metrics, data_dir=data_dir, data_hash=report["dataset_hash"])
    if report_path is not None:
        report_path = Path(report_path)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run SecureNexus retrieval comparison evaluation")
    parser.add_argument("--data", type=Path, default=Path("datasets/out"))
    parser.add_argument("--embedder", choices=("hash", "bge-m3"), default="hash")
    parser.add_argument("--suite", choices=("basic", "chunking", "ranking", "all"), default="basic")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--candidates", type=int, default=20)
    parser.add_argument("--chunk-max", help="Single size or comma-separated grid for chunking and all")
    parser.add_argument("--chunk-overlap", type=int, default=150)
    parser.add_argument("--public-split", choices=("dev", "test"), default="dev")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--experiments", type=Path, default=Path("evals/experiments.jsonl"))
    parser.add_argument("--chunk-strategy", choices=STRATEGIES, help="Override category defaults")
    args = parser.parse_args(argv)

    report = run_retrieval(
        args.data,
        strategy=args.chunk_strategy,
        embedder_name=args.embedder,
        suite=args.suite,
        k=args.k,
        candidates=args.candidates,
        max_chars=args.chunk_max,
        overlap=args.chunk_overlap,
        public_split=args.public_split,
        database_url=args.database_url,
        experiments_path=args.experiments,
        report_path=args.report,
    )
    if args.suite == "basic":
        print(json.dumps(report["results"], ensure_ascii=False, indent=2))
    else:
        print("setting\tcount\tHit@1\tRecall@5\tMRR(depth)\t<=10 R@5\tavg_ms\tchunks")
        for name, row in report["results"].items():
            depth = report["configs"][name]["mrr_depth"]
            low = row["low_doc_le_10"]
            print(name, row["count"], row["hit@1"], row["recall@5"], f"{row['mrr']}({depth})",
                  low["recall@5"] if low["count"] else "-", row["avg_latency_ms"], row["chunk_count"], sep="\t")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
