"""Compare fixed chunk settings on new public questions and separate regression sets."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from random import Random
from secrets import token_hex
from statistics import median
from time import perf_counter
from uuid import uuid4

from sqlalchemy import text

from evals.benchmark_http import _mark, _run_condition, _WARMUP
from evals.common import (
    canonical_gold, dataset_hash, default_hardware_label, duplicate_map, read_jsonl,
    recall_at_k, report_header,
)
from evals.rrf_holdout import FIXTURES, _normalize, load_identifiers, prepare_holdout, readable_ids
from evals.retrieval_metrics import _build_principals
from evals.run_security import _create_isolated_db, _drop_isolated_db, run_security
from scripts.load_dataset import load_dataset
from securenexus.api.app import create_app
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.embeddings.base import BgeM3Embedder, HashEmbedder
from securenexus.identity.auth import issue_dev_token
from securenexus.retrieval.search import SearchOptions

QUESTIONS = FIXTURES.parent / "chunking"
SETTINGS = ((800, 150), (400, 150), (800, 0))


def validate_questions(questions, previous, docs, allowed, data):
    seen = {_normalize(q["query"]) for q in previous}
    ids = {q["id"] for q in previous}
    expected = Counter((doc, kind) for doc in docs if doc.startswith(("fastapi_", "k8s_"))
                       for kind in ("api_term", "korean_paraphrase"))
    actual = Counter()
    for q in questions:
        doc, = q["relevant_doc_ids"]
        query = _normalize(q["query"])
        if not query or query in seen or q["id"] in ids:
            raise ValueError(f"Duplicate or empty question: {q['id']}")
        if doc not in allowed[q["user"]]:
            raise ValueError(f"Unreadable gold document for {q['id']}")
        if not q["anchor"].strip() or q["anchor"] not in (data / docs[doc]["file"]).read_text():
            raise ValueError(f"Missing evidence for {q['id']}")
        seen.add(query)
        ids.add(q["id"])
        actual[doc, q["query_type"]] += 1
    if actual != expected or len(questions) != 40:
        raise ValueError("Expected one question of each type per public document")


def prepare(data, principals):
    previous = read_jsonl(data / "golden/retrieval.jsonl")
    dev = [q for q in previous if q.get("split", "dev") == "dev"]
    regression, expanded = prepare_holdout(data, principals)
    questions = read_jsonl(QUESTIONS / "public.jsonl")
    docs = {d["id"]: d for d in json.loads((data / "documents.json").read_text())}
    if (len(previous), len(dev), len(regression), len(docs)) != (84, 64, 52, 70):
        raise ValueError("Expected the original mixed corpus and RRF fixtures")
    allowed = readable_ids(docs, principals)
    validate_questions(questions, previous + regression, docs, allowed, data)
    return questions, dev, regression, allowed, expanded


def quality(queries, rankings):
    ranks = {}
    recall = 0.0
    for q in queries:
        gold = set(q["relevant_doc_ids"])
        top = rankings[q["id"]][:5]
        ranks[q["id"]] = next((i for i, doc in enumerate(top, 1) if doc in gold), None)
        recall += recall_at_k(top, gold, 5)
    return dict(n=len(queries), hit1=sum(r == 1 for r in ranks.values()),
                recall5=round(recall / len(queries), 6),
                mrr5=round(sum(1/r for r in ranks.values() if r) / len(queries), 6))


def _indexed_cases(prepared, copies):
    # Use each load's actual representatives. A returned copy must still fail the scope check.
    questions, dev, regression, allowed, expanded = prepared
    return (canonical_gold(questions, copies), canonical_gold(dev, copies),
            canonical_gold(regression, copies),
            {uid: ids - copies.keys() for uid, ids in allowed.items()},
            {uid: ids - copies.keys() for uid, ids in expanded.items()})


def measure(data, model, embedder, principals, prepared, seed, size, overlap, repeats, rounds):
    cfg = Settings(jwt_secret=token_hex(32), external_llm_enabled=False,
                   private_llm_available=False, external_embedding_enabled=False)
    db_name = f"nexus_chunk_{uuid4().hex}"
    admin, engine, url = _create_isolated_db(cfg.database_url, db_name, embedder.dim)
    try:
        cfg = cfg.model_copy(update={"database_url": url, "embed_dim": embedder.dim,
                                     "demo_mode": "live" if model == "bge-m3" else "fake"})
        start = perf_counter()
        with session_scope(engine) as session:
            stats = load_dataset(session, data, embedder, cfg, max_chars=size, overlap=overlap)
        stats["load_s"] = round(perf_counter() - start, 3)
        with session_scope(engine) as session:
            copies = duplicate_map(session)
            stats["merged_documents"] = len(copies)
            questions, dev, regression, allowed, expanded = _indexed_cases(prepared, copies)
            stats["chunks_total_bytes"] = session.scalar(text("SELECT pg_total_relation_size('chunks')"))
        print(size, overlap, stats, flush=True)
        headers = {user: {"Authorization": "Bearer " + issue_dev_token(
            user, principal.tenant_id, cfg.jwt_secret)} for user, principal in principals.items()}
        app = create_app(cfg, engine=engine, embedder=embedder, private_llm=None,
                         external_llm=None, search_options=SearchOptions(), search_observer=_mark)
        ranks = {}
        results = []
        for n in range(rounds):
            order = questions * repeats
            Random(seed + n).shuffle(order)
            for workers in ((1, 4) if n % 2 == 0 else (4, 1)):
                result = _run_condition(app, order, workers, headers, allowed, ranks)
                results.append(dict(result, workers=workers, round=n + 1))
                print(n + 1, workers, result["ms"]["to_reauth_done"], flush=True)

        _run_condition(app, dev, 1, headers, allowed, ranks)
        # Add the 12 single-chunk identifier fixtures only for the old 52 questions.
        with session_scope(engine) as session:
            load_identifiers(session, regression, embedder, cfg, stats.copy())
        _run_condition(app, regression, 1, headers, expanded, ranks)
        with session_scope(engine) as session:
            count = session.scalar(text("SELECT count(*) FROM audit_events WHERE action='search' "
                                        "AND decision='ok'"))
        if count != sum(r["requests"] for r in results) + len(dev + regression) + (len(results)+2)*_WARMUP:
            raise RuntimeError("Search audit count mismatch")

        groups = {"new": questions, "synthetic": [q for q in dev if "split" not in q],
                  "public_dev": [q for q in dev if "split" in q],
                  "old_public": [q for q in regression if q["query_type"] != "id_query"],
                  "identifiers": [q for q in regression if q["query_type"] == "id_query"]}
        for kind in ("korean_paraphrase", "api_term"):
            groups[kind] = [q for q in questions if q["query_type"] == kind]
        for source in ("k8s", "fastapi"):
            groups[source] = [q for q in questions if q["relevant_doc_ids"][0].startswith(source + "_")]
        return dict(chunk_max_chars=size, chunk_overlap=overlap, dataset=stats,
                    quality={name: quality(group, ranks) for name, group in groups.items()},
                    gold_ranks={q["id"]: [ranks[q["id"]].index(doc)+1 if doc in ranks[q["id"]] else None
                                          for doc in q["relevant_doc_ids"]]
                                for q in questions + dev + regression},
                    audited_requests=count, results=results,
                    median_p95_ms={str(w): {stage: median(r["ms"][stage]["p95"] for r in results
                                                          if r["workers"] == w)
                                            for stage in ("to_reauth_done", "client")} for w in (1, 4)})
    finally:
        _drop_isolated_db(admin, engine, db_name)


def benchmark(data, model, repeats=5, rounds=3):
    if min(repeats, rounds) < 1:
        raise ValueError("Positive repeats and rounds required")
    seed = json.loads((data / "manifest.json").read_text())["seed"]
    principals = _build_principals(json.loads((data / "org.json").read_text()))
    prepared = prepare(data, principals)
    embedder = BgeM3Embedder() if model == "bge-m3" else HashEmbedder()
    start = perf_counter()
    if isinstance(embedder, BgeM3Embedder):
        embedder._load()
    report = dict(model_load_s=round(perf_counter() - start, 3),
                  header=report_header(seed, {"embedder": embedder.name}),
                  hardware=default_hardware_label(), dataset_hash=dataset_hash(data),
                  questions_hash=dataset_hash(QUESTIONS), regression_hash=dataset_hash(FIXTURES),
                  k=5, candidates=SearchOptions().candidates, fusion="rrf", reranker="none",
                  repeats=repeats, rounds=rounds, warmup=_WARMUP, conditions=[])
    for size, overlap in SETTINGS:
        report["conditions"].append(measure(data, model, embedder, principals, prepared, seed,
                                            size, overlap, repeats, rounds))
    del embedder
    for result in report["conditions"]:
        security, code = run_security(data, embedder_name=model, max_chars=result["chunk_max_chars"],
                                      overlap=result["chunk_overlap"], experiments_path=None)
        result["security"] = {**security["summary"], **security["violations"]}
        print("security", result["chunk_max_chars"], result["chunk_overlap"], code, flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--embedder", choices=["hash", "bge-m3"], default="bge-m3")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = benchmark(args.data, args.embedder, args.repeats, args.rounds)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    if any(c["security"][key] for c in report["conditions"]
           for key in ("execution_errors", "canary_exposure", "external_leak", "benign_refusals")):
        raise SystemExit(1)
