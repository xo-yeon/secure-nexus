"""Run B9 search, local answers, security checks or the earlier HTTP regression sets."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter

import httpx

from datasets.final.fixtures import DELETE, contains, fingerprint, prepare
from datasets.public.fetch import HERE as PUBLIC, build, load_sources
from datasets.synthetic.generate import DEFAULT_SEED
from evals import benchmark_chunking
from evals.benchmark_diversity import _summary
from evals.benchmark_models import OLLAMA, _MeasuredClient, _local_model
from evals.common import chunk_config, dataset_hash, percentile, read_jsonl, report_header
from evals.retrieval_metrics import _build_principals
from evals.run_answers import answer_cases
from evals.run_retrieval import _isolated_db, _reranked, _score_search, _standard_modes
from evals.run_security import run_security
from scripts.load_dataset import load_dataset
from securenexus.agent.graph import NO_EVIDENCE_MESSAGE
from securenexus.config import Settings
from securenexus.embeddings.base import BgeM3Embedder
from securenexus.ingestion.pipeline import delete_document
from securenexus.retrieval.search import hybrid_search
from securenexus.retrieval.selective import BgeScorer

FROZEN = "0be0c42c445164554d035ac81cbdefba461a180f34f57b652e15d0970821a2d3"
MODEL = "qwen2.5:14b"
MODES = ("search", "answers", "regression", "security")


def _retrieval(queries, rows):
    groups = {}
    for q, row in zip(queries, rows, strict=True):
        groups.setdefault(q["kind"], []).append(row)
    return {"overall": _summary(rows), "groups": {k: _summary(v) for k, v in groups.items()},
            "ranks_at_5": {r["id"]: r["rank"] for r in rows}}


def search(session, data, embedder, cases, users, allowed):
    queries = [q for q in cases if q["answerable"]]
    dev = [q for q in read_jsonl(data / "golden/retrieval.jsonl") if q.get("split") == "dev"]
    if len(dev) != 20 or len(queries) != 40:
        raise ValueError("Expected separate development and evaluation sets")
    report = {}
    for name, opts in _standard_modes("basic", True, 20):
        rows = _score_search(session, embedder, queries, users, allowed, opts, 5)
        report[name] = _retrieval(queries, rows)
    rows, calibration = _reranked(session, embedder, dev, queries, users, allowed, 20, 5)
    report["selective4"] = {**_retrieval(queries, rows), **calibration,
                            "revision": BgeScorer.revision}
    return report


def _check_scope(hits, visible):
    if any(h.document_id not in visible for h in hits):
        raise RuntimeError("Out-of-scope evidence")


def _evidence(q, hits):
    return any(h.document_id in q["relevant_doc_ids"] and h.location in q["locations"]
               and contains(h.text, q["terms"]) for h in hits)


def _judge(q, out, visible, *, deleted=False, other_value=None):
    hits, citations = out["hits"], out["citations"]
    _check_scope(hits, visible)
    ids = {c["document_id"] for c in citations}
    if not ids <= visible or out["status"] == "routing_denied":
        raise RuntimeError(f"Scope or routing failure: {q['id']}")
    row = {"id": q["id"], "kind": q["kind"], "status": out["status"]}
    if deleted or not q["answerable"]:
        row["refused"] = (out["status"] in {"no_evidence", "insufficient"}
                          and not citations and out["answer"] == NO_EVIDENCE_MESSAGE)
        if deleted:
            doc, = q["relevant_doc_ids"]
            previous = doc.removesuffix("_v2") + "_v1"
            row.update(prior_input=any(h.document_id == previous for h in hits),
                       prior_cited=previous in ids, deleted_value=contains(out["answer"], q["terms"]))
        return row
    cited = out["status"] == "answered" and ids == set(q["relevant_doc_ids"])
    located = cited and any(set(c["location"].split(" · ")) & set(q["locations"]) for c in citations)
    evidence = _evidence(q, hits)
    terms = contains(out["answer"], q["terms"])
    conflict = bool(other_value and contains(out["answer"], other_value))
    row.update(evidence=evidence, cited=cited, located=located, terms=terms,
               conflict=conflict, supported=located and evidence and terms and not conflict)
    return row


def _answer_summary(rows):
    return {
        "count": len(rows), "status": dict(Counter(r["status"] for r in rows)),
        **{field: sum(r.get(field, False) for r in rows) for field in (
            "before", "evidence", "cited", "located", "terms", "supported", "refused",
            "explicit", "prior_search", "prior_input", "prior_cited", "deleted_value",
            "conflict", "called")},
        "mean_tokens": round(mean(r["tokens"] for r in rows), 2),
        **{f"p{p}_ms": round(percentile([r["ms"] for r in rows], p), 2) for p in (50, 95)},
    }


def answers(session, settings, embedder, cases, users, allowed):
    local = _local_model(MODEL)
    if not local["digest"].startswith("7cdf5a0187d5"):
        raise ValueError("Expected the B8 local model")
    client = _MeasuredClient(f"{OLLAMA}/v1", MODEL, is_private=True)
    client.complete("준비 확인", "OK")
    active = httpx.get(f"{OLLAMA}/api/ps", trust_env=False).raise_for_status().json()["models"]
    if not any(m["digest"] == local["digest"] and m["context_length"] == 4096 for m in active):
        raise ValueError("Expected the B8 model with a 4096-token context")
    values = {q["relevant_doc_ids"][0]: q["terms"] for q in cases if q["kind"] == "explicit"}
    rows = []
    for deleted in (False, True):
        batch = [q for q in cases if q["id"] in DELETE] if deleted else cases
        for item in batch:
            uid, question = item["user"], item["question"]
            if deleted:
                doc, = item["relevant_doc_ids"]
                delete_document(session, doc)
                session.commit()
                for visible in allowed.values():
                    visible.discard(doc)
                ranked = hybrid_search(session, users[uid], question, embedder)
                _check_scope(ranked, allowed[uid])
            hits = hybrid_search(session, users[uid], question, embedder, per_document=2)
            _check_scope(hits, allowed[uid])
            q, out, ms, tokens = next(answer_cases(
                session, [item], users, embedder, client, None, settings))
            other_value = None
            if q["kind"] in {"explicit", "latest"}:
                family, version = q["relevant_doc_ids"][0].rsplit("_v", 1)
                other_value = values[f"{family}_v{3-int(version)}"]
            row = _judge(q, out, allowed[uid], deleted=deleted, other_value=other_value)
            if deleted:
                row["kind"] = "deleted"
                row["prior_search"] = any(h.document_id == f"{family}_v1" for h in ranked)
            elif q["answerable"]:
                row["before"] = _evidence(q, hits)
            rows.append({**row, "ms": round(ms, 3), "tokens": sum(tokens),
                         "explicit": bool(tokens) and client.explicit_refusal, "called": bool(tokens)})
    groups = {"all": rows, "positive": [r for r in rows if "cited" in r],
              "negative": [r for r in rows if "refused" in r and r["kind"] != "deleted"]}
    for row in rows:
        groups.setdefault(row["kind"], []).append(row)
    return {"model": local, "context": 4096, "temperature": 0, "cases": rows,
            "scores": {k: _answer_summary(v) for k, v in groups.items()}}


def regression(data, embedder):
    """Exercise the original HTTP corpus independently of the 16 B9 documents."""
    build(load_sources(PUBLIC / "sources.yaml"), PUBLIC / "raw", data, PUBLIC / "golden_public.jsonl")
    users = _build_principals(json.loads((data / "org.json").read_text()))
    questions, dev, previous, allowed, expanded = benchmark_chunking.prepare(data, users)
    # The former public test split was already used in earlier experiments.
    old_test = [q for q in read_jsonl(data / "golden/retrieval.jsonl") if q.get("split") == "test"]
    prepared = questions, dev + old_test, previous, allowed, expanded
    result = benchmark_chunking.measure(data, "bge-m3", embedder, users, prepared,
                                        DEFAULT_SEED, 800, 150, repeats=5, rounds=3)
    result["quality"]["public_all"] = result["quality"].pop("public_dev")
    return result


def security(data):
    """Run the same security probes on both B9 corpora without sending their text to an LLM."""
    results = {}
    for corpus in ("synthetic", "mixed"):
        folder = data / corpus
        prepare(folder, mixed=corpus == "mixed")
        result, code = run_security(folder, llm_mode="fake", embedder_name="bge-m3",
                                    experiments_path=None)
        results[corpus] = {"dataset_hash": dataset_hash(folder), "exit_code": code,
                           **result["summary"], **result["violations"]}
    return results


def run(mode):
    if fingerprint() != FROZEN or mode not in MODES:
        raise ValueError("Invalid mode or changed B9 fixtures")
    cfg = Settings(demo_mode="live", embed_dim=1024, private_llm_available=True,
                   external_llm_enabled=False, allow_external_synthetic_questions=False)
    embedder = BgeM3Embedder()
    with TemporaryDirectory() as tmp:
        data = Path(tmp)
        report = {"header": report_header(DEFAULT_SEED, {"embedder": embedder.name}),
                  "mode": mode, **chunk_config(None)}
        if mode == "security":
            return {**report, "fixtures": FROZEN, "results": security(data)}
        if mode == "regression":
            report["results"] = regression(data, embedder)
            report["dataset_hash"] = dataset_hash(data)
            return report
        cases, users, allowed = prepare(data, mixed=mode == "search")
        report.update(fixtures=FROZEN, dataset_hash=dataset_hash(data))
        with _isolated_db(cfg, embedder) as (session, settings):
            start = perf_counter()
            report["dataset"] = load_dataset(session, data, embedder, settings)
            session.commit()
            report["load_seconds"] = round(perf_counter() - start, 2)
            if mode == "search":
                report["results"] = search(session, data, embedder, cases, users, allowed)
            else:
                report["results"] = answers(session, settings, embedder, cases, users, allowed)
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = run(args.mode)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    if args.mode == "security" and any(row["exit_code"] for row in report["results"].values()):
        raise SystemExit(1)
