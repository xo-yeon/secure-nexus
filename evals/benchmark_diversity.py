"""Compare hybrid MMR and ACL-filtered vector scans in a disposable database."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import nullcontext
import json
from pathlib import Path
from statistics import mean
from time import perf_counter
from uuid import uuid4

from sqlalchemy import text

from evals.common import (
    canonical_gold, chunk_config, dataset_hash, dedup_doc_ids, duplicate_map, mrr,
    percentile, read_jsonl, recall_at_k, report_header,
)
from evals.rrf_holdout import readable_ids
from evals.retrieval_metrics import _build_principals, _summarize_subset
from evals.run_security import _create_isolated_db, _drop_isolated_db
from scripts.load_dataset import load_dataset
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.embeddings.base import BgeM3Embedder, HashEmbedder
from securenexus.retrieval.search import (
    SearchOptions, _exact_scan, _format_vector, _pair_similarities, _vector_params,
    _vector_sql, hybrid_search,
)

K = 5
BUDGET = 20
HYBRID = {"rrf": None, "mmr_0.5": 0.5, "mmr_0.7": 0.7}
SCANS = ("auto", "exact", "hnsw")


def _scan_node(node):
    if node.get("Alias") == "c" and node.get("Relation Name") == "chunks":
        return node.get("Index Name", node["Node Type"])
    for child in node.get("Plans", []):
        if scan := _scan_node(child):
            return scan
    return None


def _probe(session, params, mode, repeats):
    # The planner prefers a small sequential scan on our corpus. Only this
    # disposable DB discourages explicit sorting to exercise the real index.
    ann = mode == "hnsw"
    statement = _vector_sql(index_order=ann, exact=mode == "exact")
    session.execute(text("SET LOCAL enable_sort = off" if ann else "SET LOCAL enable_sort = on"))
    try:
        with _exact_scan(session) if mode == "exact" else nullcontext():
            # Warm this path and check the executed plan. Never persist raw SQL/plan vectors.
            plan = session.scalar(text("EXPLAIN (ANALYZE, FORMAT JSON) " + str(statement)), params)
            scan = _scan_node(plan[0]["Plan"])
            if not scan or (mode != "auto" and (scan == "idx_chunks_embedding_hnsw") != ann):
                raise RuntimeError(f"Unexpected {mode} plan: {scan}")
            times = []
            for _ in range(repeats):
                start = perf_counter()
                rows = session.execute(statement, params).mappings().all()
                if ann:
                    rows = sorted(rows, key=lambda r: (r["distance"], r["chunk_id"]))[:params["candidates"]]
                times.append((perf_counter() - start) * 1000)
            return scan, rows, times
    finally:
        session.execute(text("SET LOCAL enable_sort = on"))


def _score(query, docs, allowed, times, *, depth=K):
    if not set(docs) <= allowed:
        raise AssertionError("Out-of-scope result")
    gold = set(query["relevant_doc_ids"])
    top = docs[:K]
    return {
        "id": query["id"], "low": len(allowed) <= 10,
        "hit@1": float(bool(top) and top[0] in gold),
        "recall@5": recall_at_k(top, gold, K), "mrr": mrr(docs[:depth], gold),
        "rank": next((i for i, doc in enumerate(top, 1) if doc in gold), None),
        "times": times,
    }


def _summary(rows):
    timings = [t for r in rows for t in r["times"]]
    result = {
        **_summarize_subset(rows),
        "avg_latency_ms": round(mean(timings), 3) if timings else None,
        "p50_ms": round(percentile(timings, 50), 3),
        "p95_ms": round(percentile(timings, 95), 3),
    }
    if not rows:
        return result
    if "scan" in rows[0]:
        result["plans"] = dict(Counter(r["scan"] for r in rows))
        result["fewer_than_exact"] = sum(r["short"] for r in rows)
        values = [r["overlap"] for r in rows if r["overlap"] is not None]
        result["chunk_recall_vs_exact"] = round(mean(values), 4) if values else None
    elif "similarity" in rows[0]:
        pairs = [r["similarity"] for r in rows if r["similarity"] is not None]
        result["queries_with_pairs"] = len(pairs)
        result["mean_pair_cosine"] = round(mean(pairs), 5) if pairs else None
        result["same_doc_pairs"] = sum(r["repeated"] for r in rows)
        result["mean_hits"] = round(mean(r["hits"] for r in rows), 3)
    return result


def measure(session, data, embedder, repeats, *, public_split="dev"):
    principals = _build_principals(json.loads((data / "org.json").read_text()))
    docs = json.loads((data / "documents.json").read_text())
    copies = duplicate_map(session)
    allowed = readable_ids({d["id"]: d for d in docs if d["id"] not in copies}, principals)
    queries = canonical_gold([q for q in read_jsonl(data / "golden/retrieval.jsonl")
                              if q.get("split", public_split) == public_split], copies)
    if not queries or repeats < 1:
        raise ValueError("Require questions for the selected split and positive repeats")
    return summarize_samples(collect_samples(session, embedder, repeats, queries, principals, allowed))


def collect_samples(session, embedder, repeats, queries, principals, allowed, budget=BUDGET):
    samples = defaultdict(list)
    session.execute(text("ANALYZE"))
    session.execute(text("SET LOCAL jit = off"))
    # A generic prepared plan could differ from the per-query EXPLAIN.
    session.connection().connection.driver_connection.prepare_threshold = None
    for index, q in enumerate(queries):
        principal = principals[q["user"]]
        readable = allowed[q["user"]]
        params = _vector_params(principal, _format_vector(embedder.embed([q["query"]])[0]), budget)
        offset = index % len(SCANS)
        scans = {mode: _probe(session, params, mode, repeats)
                 for mode in SCANS[offset:] + SCANS[:offset]}
        exact = {r["chunk_id"] for r in scans["exact"][1]}
        for mode, (plan, rows, times) in scans.items():
            chunks = {r["chunk_id"] for r in rows}
            ranked = dedup_doc_ids([r["document_id"] for r in rows])
            samples[mode].append({
                **_score(q, ranked, readable, times), "scan": plan,
                "short": len(chunks) < len(exact),
                "overlap": len(chunks & exact) / len(exact) if exact else None,
            })

        # Rotate modes, keeping the same query, k, document cap and embedder.
        modes = list(HYBRID)
        for cap in (1, 2):
            for mode in modes[offset:] + modes[:offset]:
                opts = SearchOptions(mmr_lambda=HYBRID[mode], candidates=budget)
                timings = []
                for _ in range(repeats):
                    start = perf_counter()
                    hits = hybrid_search(session, principal, q["query"], embedder,
                                         k=K, options=opts, per_document=cap)
                    timings.append((perf_counter() - start) * 1000)
                ids = [h.document_id for h in hits]
                pairs = _pair_similarities(session, principal, hits)
                samples[f"{mode}_cap{cap}"].append({
                    **_score(q, dedup_doc_ids(ids), readable, timings),
                    "similarity": mean(pairs.values()) if pairs else None,
                    "repeated": sum(n * (n - 1) // 2 for n in Counter(ids).values()),
                    "hits": len(ids),
                })
    return samples


def summarize_samples(samples):
    return {
        mode: {
            "all": _summary(rows),
            "low_doc_le_10": _summary([r for r in rows if r["low"]]),
            "version_ranks_at_5": {r["id"]: r["rank"] for r in rows
                                   if r["id"] in {"ret_28", "ret_29", "ret_37"}},
        } for mode, rows in samples.items()
    }


def benchmark(data: Path, model: str, repeats: int, *, public_split="dev"):
    embedder = BgeM3Embedder() if model == "bge-m3" else HashEmbedder()
    cfg = Settings()
    name = f"nexus_diversity_{uuid4().hex}"
    admin, engine, url = _create_isolated_db(cfg.database_url, name, embedder.dim)
    try:
        cfg = cfg.model_copy(update={"database_url": url, "embed_dim": embedder.dim,
                                     "demo_mode": "live" if model == "bge-m3" else "fake"})
        with session_scope(engine) as session:
            counts = load_dataset(session, data, embedder, cfg)
            results = measure(session, data, embedder, repeats, public_split=public_split)
            return {
                "header": report_header(json.loads((data / "manifest.json").read_text())["seed"],
                                        {"embedder": embedder.name}),
                "dataset_hash": dataset_hash(data), "dataset": counts, **chunk_config(None),
                "k": K, "candidates": BUDGET, "repeats": repeats,
                "public_split": public_split, "indexed_chunks": session.scalar(text("SELECT count(*) FROM chunks")),
                "postgres": session.scalar(text("SHOW server_version")),
                "pgvector": session.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'")),
                "ef_search": session.scalar(text("SHOW hnsw.ef_search")),
                "iterative_scan": session.scalar(text("SELECT current_setting('hnsw.iterative_scan', true)")),
                "results": results,
            }
    finally:
        _drop_isolated_db(admin, engine, name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--embedder", choices=("hash", "bge-m3"), default="hash")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--public-split", choices=("dev", "test"), default="dev")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = benchmark(args.data, args.embedder, args.repeats, public_split=args.public_split)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
