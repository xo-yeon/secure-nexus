"""Compare RRF weights on the same permission-filtered search path, without an LLM."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from random import Random
from threading import Lock
from time import perf_counter
from uuid import uuid4

from evals.common import (
    canonical_gold, dataset_hash, duplicate_map, mrr, percentile, read_jsonl, recall_at_k, report_header,
)
from evals.rrf_holdout import FIXTURES, load_identifiers, prepare_holdout
from evals.retrieval_metrics import _build_principals, _summarize_subset
from evals.run_security import _create_isolated_db, _drop_isolated_db
from scripts.load_dataset import load_dataset
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.embeddings.base import BgeM3Embedder, HashEmbedder
from securenexus.retrieval.search import SearchOptions, hybrid_search


def _summarize(samples, baseline):
    # Repeated timings must not increase the denominator for accuracy.
    unique = {}
    for key, ranked, timings, gold, kind in samples:
        if key in unique and unique[key][0] != ranked:
            raise RuntimeError(f"Unstable rankings for {key}")
        unique[key] = (ranked, gold, kind)
    rows, gains, losses = [], [], []
    for key, (ranked, gold, kind) in unique.items():
        hit = bool(gold.intersection(ranked[:1]))
        old = bool(gold.intersection(baseline[key][:1]))
        if hit != old:
            (gains if hit else losses).append(key)
        rows.append({"hit@1": float(hit), "mrr": mrr(ranked, gold),
                     "recall@5": recall_at_k(ranked, gold, 5), "kind": kind})
    return {
        **_summarize_subset(rows),
        "paraphrases": _summarize_subset([r for r in rows if "paraphrase" in r["kind"]]),
        "gains": sorted(gains), "losses": sorted(losses), "requests": len(samples),
        "ms": {
            stage: {f"p{p}": round(percentile([r[2][stage] for r in samples], p), 2)
                    for p in (50, 95)}
            for stage in samples[0][2]
        },
    }


def benchmark(data: Path, model: str, repeats: int, *, holdout: bool = False):
    principals = _build_principals(json.loads((data / "org.json").read_text()))
    allowed = None
    if holdout:
        queries, allowed = prepare_holdout(data, principals)
        weights = (None, 0.7)
        groups = {q["id"]: "identifiers" if q["query_type"] == "id_query" else "public_holdout"
                  for q in queries}
    else:
        queries = [q for q in read_jsonl(data / "golden/retrieval.jsonl")
                   if q.get("split", "dev") == "dev"]
        weights = (None, 0.3, 0.5, 0.7)
        groups = {q["id"]: "public_dev" if "split" in q else "synthetic" for q in queries}
    if repeats < 1 or not queries or len({q["id"] for q in queries}) != len(queries):
        raise ValueError("Require positive repeats and unique query IDs")
    seed = json.loads((data / "manifest.json").read_text())["seed"]
    embedder = BgeM3Embedder() if model == "bge-m3" else HashEmbedder()
    lock = Lock()
    cfg = Settings()
    db_name = f"nexus_rrf_{uuid4().hex}"
    admin, engine, url = _create_isolated_db(cfg.database_url, db_name, embedder.dim)
    try:
        cfg = cfg.model_copy(update={"database_url": url, "embed_dim": embedder.dim,
                                     "demo_mode": "live" if model == "bge-m3" else "fake"})
        start = perf_counter()
        if isinstance(embedder, BgeM3Embedder):
            embedder._load()
        report = {
            "model_load_s": round(perf_counter() - start, 3),
            "header": report_header(seed, {"embedder": embedder.name}),
            "dataset_hash": dataset_hash(data),
            "repeats": repeats,
            "warmup": 10,
            "k": 5,
            "candidates": SearchOptions().candidates,
            "chunk_max_chars": 800,
            "chunk_overlap": 150,
            "reranker": "none",
            "results": [],
        }
        with session_scope(engine) as session:
            report["dataset"] = load_dataset(session, data, embedder, cfg, max_chars=800, overlap=150)

            if holdout:
                report["holdout_hash"] = dataset_hash(FIXTURES)
                load_identifiers(session, queries, embedder, cfg, report["dataset"])
            queries = canonical_gold(queries, duplicate_map(session))

        def measure(q):
            class TimedEmbedder:
                name, dim, is_private = embedder.name, embedder.dim, embedder.is_private

                def embed(self, texts):
                    queued = perf_counter()
                    with lock:
                        started = perf_counter()
                        vectors = embedder.embed(texts)
                        finished = perf_counter()
                    timing["queue"] = (started - queued) * 1000
                    timing["embedding"] = (finished - started) * 1000
                    return vectors

            timing = {}

            def before_reauth():
                timing["candidates_and_fusion"] = (
                    (perf_counter() - start_query) * 1000 - timing["queue"] - timing["embedding"]
                )

            with session_scope(engine) as session:
                start_query = perf_counter()
                hits = hybrid_search(session, principals[q["user"]], q["query"], TimedEmbedder(),
                                     options=options, k=5, _before_reauth=before_reauth)
                total = (perf_counter() - start_query) * 1000
            timing["reauth_and_select"] = total - sum(timing.values())
            timing["total"] = total
            ranked = [h.document_id for h in hits]
            if allowed is not None and not allowed[q["user"]].issuperset(ranked):
                raise RuntimeError(f"Unauthorized result for {q['id']}")
            return (q["id"], ranked, timing,
                    set(q["relevant_doc_ids"]), q.get("query_type", ""))

        reference = {}
        for workers in (1, 4):
            order = queries * repeats
            Random(seed).shuffle(order)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for weight in weights:
                    options = SearchOptions() if weight is None else SearchOptions(fusion="weighted", alpha=weight)
                    list(pool.map(measure, (order * report["warmup"])[:report["warmup"]]))
                    samples = list(pool.map(measure, order))
                    if weight is None:
                        baseline = {r[0]: r[1] for r in samples}
                    if weight == 0.5 and any(r[1] != baseline[r[0]] for r in samples):
                        raise RuntimeError("Equal weights changed default ranks")
                    result = {"workers": workers, "weight": weight}
                    ranks = {key: docs for key, docs, *_ in samples}
                    if reference.setdefault(weight, ranks) != ranks:
                        raise RuntimeError("Rankings changed across worker counts")
                    for group in sorted(set(groups.values())):
                        subset = [r for r in samples if groups[r[0]] == group]
                        result[group] = _summarize(subset, baseline)
                    if holdout and workers == 1:
                        # One relevant document per question. Null means absent from the top five.
                        result["gold_rank"] = {
                            q["id"]: next((i for i, doc in enumerate(ranks[q["id"]], 1)
                                           if doc in q["relevant_doc_ids"]), None)
                            for q in queries
                        }
                    report["results"].append(result)
                    print(f"workers={workers} weight={weight} requests={len(samples)}", flush=True)
        return report
    finally:
        _drop_isolated_db(admin, engine, db_name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("datasets/mixed"))
    parser.add_argument("--embedder", choices=["hash", "bge-m3"], default="bge-m3")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--holdout", action="store_true",
                        help="Compare default vs 0.7 on fresh questions and identifier pairs only")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    result = benchmark(args.data, args.embedder, args.repeats, holdout=args.holdout)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
