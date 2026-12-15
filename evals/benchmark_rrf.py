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

from evals.common import dataset_hash, mrr, percentile, read_jsonl, recall_at_k, report_header
from evals.run_retrieval import _build_principals, _summarize_subset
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


def benchmark(data: Path, model: str, repeats: int):
    queries = [q for q in read_jsonl(data / "golden/retrieval.jsonl") if q.get("split", "dev") == "dev"]
    if repeats < 1 or not queries or len({q["id"] for q in queries}) != len(queries):
        raise ValueError("Require positive repeats and unique query IDs")
    seed = json.loads((data / "manifest.json").read_text())["seed"]
    principals = _build_principals(json.loads((data / "org.json").read_text()))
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
            return (q["id"], [h.document_id for h in hits], timing,
                    set(q["relevant_doc_ids"]), q.get("query_type", ""))

        for workers in (1, 4):
            order = queries * repeats
            Random(seed).shuffle(order)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for weight in (None, 0.3, 0.5, 0.7):
                    options = SearchOptions() if weight is None else SearchOptions(fusion="weighted", alpha=weight)
                    list(pool.map(measure, (order * report["warmup"])[:report["warmup"]]))
                    samples = list(pool.map(measure, order))
                    if weight is None:
                        baseline = {r[0]: r[1] for r in samples}
                    if weight == 0.5 and any(r[1] != baseline[r[0]] for r in samples):
                        raise RuntimeError("Equal weights changed default ranks")
                    result = {"workers": workers, "weight": weight}
                    for group, public in (("synthetic", False), ("public_dev", True)):
                        subset = [row for row, q in zip(samples, order, strict=True) if ("split" in q) == public]
                        if subset:
                            result[group] = _summarize(subset, baseline)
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
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    result = benchmark(args.data, args.embedder, args.repeats)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
