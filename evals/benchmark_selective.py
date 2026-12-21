"""Compare bounded local reranking policies via authenticated loopback HTTP."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from functools import partial
import json
from pathlib import Path
from random import Random
from secrets import token_hex
from statistics import mean
from time import perf_counter
from uuid import uuid4

from sqlalchemy import text

from evals.benchmark_http import _WARMUP, _mark, _marks, _measure, _serve, _summarize
from evals.common import (
    canonical_gold, duplicate_map,
    dataset_hash, default_hardware_label, mrr, percentile, read_jsonl, recall_at_k, report_header,
)
from evals.rrf_holdout import FIXTURES, load_identifiers, prepare_holdout, readable_ids
from evals.retrieval_metrics import _build_principals
from evals.run_security import _create_isolated_db, _drop_isolated_db, run_security
from scripts.load_dataset import load_dataset
from securenexus.api.app import create_app
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.embeddings.base import BgeM3Embedder
from securenexus.identity.auth import issue_dev_token
from securenexus.retrieval.search import SearchOptions, hybrid_search
from securenexus.retrieval.selective import BgeScorer, SelectiveReranker

_POLICIES = ("off", "selective2", "selective3", "selective4", "always4")
_OPTIONS = SearchOptions(fusion="weighted", alpha=0.7)


class _Timed:
    def __init__(self, embedder):
        self.model = embedder
        self.name, self.dim, self.is_private = embedder.name, embedder.dim, embedder.is_private

    def embed(self, texts):
        start = perf_counter()
        result = self.model.embed(texts)
        _marks.get()["embedding_ms"] = (perf_counter() - start) * 1000
        return result


def _observe(reason, size, ms):
    _marks.get().update(decision=reason, rerank_ms=ms)


def _worker(policy, score, p95, observe):
    if policy == "off":
        return nullcontext(None)
    return SelectiveReranker(score, p95, limit=int(policy[-1]), always=policy == "always4",
                             observe=observe)


def _calibrate(score, examples):
    result = {}
    for size in (2, 3, 4):
        times = []
        eligible = [(q, p) for q, p in examples if len(p) >= size]
        if not eligible:
            raise RuntimeError(f"No calibration examples for batch size {size}")
        for query, passages in (eligible * _WARMUP)[:_WARMUP] + eligible:
            start = perf_counter()
            scores = score(query, passages[:size])
            times.append((perf_counter() - start) * 1000)
            if len(scores) != size:
                raise RuntimeError("Invalid calibration batch")
        result[size] = {f"p{p}": round(percentile(times[_WARMUP:], p), 3) for p in (50, 95)}
        result[size]["examples"] = len(eligible)
    return result


def _quality(samples, reference):
    # Each question has weight one. Busy/timeout fallbacks may vary across repeats.
    rows = defaultdict(list)
    for q, ranked, _ in samples:
        key, gold = q["id"], set(q["relevant_doc_ids"])
        old = reference[key]
        if set(ranked) != set(old):
            raise RuntimeError(f"Reranking changed top-five membership for {key}")
        hit = int(bool(gold.intersection(ranked[:1])))
        delta = hit - int(bool(gold.intersection(old[:1])))
        rows[key].append((hit, recall_at_k(ranked, gold, 5), mrr(ranked, gold), delta, ranked != old))
    averages = {key: list(map(mean, zip(*values))) for key, values in rows.items()}
    return {
        "questions": len(rows),
        **{label: round(mean(v[i] for v in averages.values()), 5)
           for i, label in enumerate(("hit@1", "recall@5", "mrr@5", "delta_hit", "changed"))},
        "gains": {k: v[3] for k, v in averages.items() if v[3] > 0},
        "losses": {k: -v[3] for k, v in averages.items() if v[3] < 0},
    }


def _summary(samples, reference, groups):
    times = [{k: v for k, v in t.items() if k != "decision"} for _, _, t in samples]
    decisions = Counter(t["decision"] for _, _, t in samples)
    executed = [t for _, _, t in samples if t["decision"] in {"applied", "timeout", "error"}]
    if decisions["error"] or decisions["unready"]:
        raise RuntimeError("Scoring failed or model unavailable")
    return {
        **_summarize(times),
        "decisions": dict(decisions),
        "executed_rate": round(len(executed) / len(samples), 5),
        "timeout_rate": round(decisions["timeout"] / len(samples), 5),
        "executed_p95_ms": {
            stage: round(percentile([t[stage] for t in executed], 95), 2) if executed else None
            for stage in ("reranking", "to_reauth_done")
        },
        "quality": {
            group: _quality([s for s in samples if groups[s[0]["id"]] == group], reference)
            for group in sorted(set(groups.values()))
        },
    }


def _requests(app, order, workers, allowed, headers):
    with _serve(app) as client, ThreadPoolExecutor(max_workers=workers) as pool:
        def measure(q):
            return (q, *_measure(client, q, headers[q["user"]], allowed[q["user"]]))

        list(pool.map(measure, order[:_WARMUP]))
        return list(pool.map(measure, order))


def benchmark(data: Path, *, holdout=False, repeats=5, tokens=512, security=False):
    if repeats < 1:
        raise ValueError("Positive repeats required")
    seed = json.loads((data / "manifest.json").read_text())["seed"]
    principals = _build_principals(json.loads((data / "org.json").read_text()))
    dev = [q for q in read_jsonl(data / "golden/retrieval.jsonl") if q.get("split", "dev") == "dev"]
    public = [q for q in dev if "split" in q]
    if len(public) != 20 or len(dev) != 64:
        raise ValueError("Expected mixed corpus with 20 public dev and 44 synthetic questions")
    if holdout:
        queries, allowed = prepare_holdout(data, principals)
        groups = {q["id"]: "identifiers" if q["query_type"] == "id_query" else "public_holdout"
                  for q in queries}
    else:
        queries = dev
        docs = {d["id"]: d for d in json.loads((data / "documents.json").read_text())}
        allowed = readable_ids(docs, principals)
        groups = {q["id"]: "public_dev" if "split" in q else "synthetic" for q in queries}

    cfg = Settings(jwt_secret=token_hex(32), external_llm_enabled=False, private_llm_available=False)
    embedder = BgeM3Embedder()
    start = perf_counter()
    embedder._load()
    loaded = perf_counter()
    model = BgeScorer()
    report = {
        "load_s": {"embedding": round(loaded - start, 3), "reranker": round(perf_counter() - loaded, 3)},
        "header": report_header(seed, {"embedder": embedder.name, "reranker": model.name,
                                        "revision": model.revision, "device": model.device}),
        "hardware": default_hardware_label(), "dataset_hash": dataset_hash(data),
        "tokens": tokens, "weight": _OPTIONS.alpha, "k": 5, "candidates": _OPTIONS.candidates,
        "chunk_max_chars": 800, "chunk_overlap": 150, "warmup": _WARMUP, "repeats": repeats,
        "results": [],
    }
    score = partial(model, max_tokens=tokens)
    db_name = f"nexus_selective_{uuid4().hex}"
    admin, engine, url = _create_isolated_db(cfg.database_url, db_name, embedder.dim)
    try:
        cfg = cfg.model_copy(update={"database_url": url, "embed_dim": embedder.dim, "demo_mode": "live"})
        with session_scope(engine) as session:
            report["dataset"] = load_dataset(session, data, embedder, cfg, max_chars=800, overlap=150)
            examples = []
            for q in public:
                hits = hybrid_search(session, principals[q["user"]], q["query"], embedder, k=4,
                                     options=_OPTIONS)
                examples.append((q["query"], [f"{h.title}\n{h.text}" for h in hits]))
            if holdout:
                report["holdout_hash"] = dataset_hash(FIXTURES)
                load_identifiers(session, queries, embedder, cfg, report["dataset"])
            queries = canonical_gold(queries, duplicate_map(session))
        calibration = report["calibration_ms"] = _calibrate(score, examples)
        p95 = {n: t["p95"] for n, t in calibration.items()}
        print("Batch p95 (ms)", p95, flush=True)
        headers = {u: {"Authorization": "Bearer " + issue_dev_token(u, principals[u].tenant_id,
                                                                    cfg.jwt_secret)} for u in allowed}
        order = queries * repeats
        Random(seed).shuffle(order)
        reference = {}
        for workers in (1, 4):
            for policy in (_POLICIES if workers == 1 else reversed(_POLICIES)):
                with _worker(policy, score, p95, _observe) as worker:
                    app = create_app(cfg, engine=engine, embedder=_Timed(embedder), private_llm=None,
                                     external_llm=None, search_options=_OPTIONS, search_observer=_mark,
                                     reranker=worker)
                    samples = _requests(app, order, workers, allowed, headers)
                for q, ranked, t in samples:
                    if (policy == "off") != (t["decision"] == "off"):
                        raise RuntimeError("Missing or unexpected decision")
                    if policy == "off" and reference.setdefault(q["id"], ranked) != ranked:
                        raise RuntimeError("Unstable baseline ranking")
                    if t["decision"] != "applied" and reference[q["id"]] != ranked:
                        raise RuntimeError("Unexpected fallback ranking")
                result = _summary(samples, reference, groups)
                result.update(policy=policy, workers=workers)
                report["results"].append(result)
                print(workers, policy, result["decisions"], result["ms"]["to_reauth_done"], flush=True)
        with session_scope(engine) as session:
            count = session.scalar(text("SELECT count(*) FROM audit_events WHERE action='search' "
                                        "AND decision='ok'"))
        if count != sum(r["requests"] + _WARMUP for r in report["results"]):
            raise RuntimeError("Search audit count mismatch")
        report["audited_requests"] = count
    finally:
        _drop_isolated_db(admin, engine, db_name)

    if security:
        report["security"] = {}
        for policy in _POLICIES[1:]:
            decisions = Counter()

            def record(reason, *_):
                decisions[reason] += 1

            with _worker(policy, score, p95, record) as worker:
                result, code = run_security(data, embedder_name="bge-m3", vector_weight=_OPTIONS.alpha,
                                            reranker=worker, experiments_path=None)
            if code or decisions["error"] or decisions["unready"] or not decisions:
                raise RuntimeError(f"Security regression or model failure for {policy}")
            report["security"][policy] = {**result["summary"], **result["violations"],
                                          "decisions": dict(decisions)}
            print("security", policy, decisions, flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("datasets/mixed"))
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--tokens", type=int, choices=[128, 512], default=512)
    parser.add_argument("--security", action="store_true")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    result = benchmark(args.data, holdout=args.holdout, repeats=args.repeats,
                       tokens=args.tokens, security=args.security)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
