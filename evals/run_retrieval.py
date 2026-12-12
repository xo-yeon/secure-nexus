from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import time
from typing import Any, Literal

from sqlalchemy import Engine, make_url, text

from evals.common import (
    append_experiment,
    default_hardware_label,
    mrr,
    read_jsonl,
    recall_at_k,
    report_header,
)
from scripts.load_dataset import load_dataset
from securenexus.config import Settings, expected_embed_dim
from securenexus.db import create_db_engine, init_schema, session_scope
from securenexus.embeddings.base import BgeM3Embedder, Embedder, HashEmbedder
from securenexus.identity.auth import Principal
from securenexus.policy.access import AclEntry, can_read
from securenexus.retrieval.search import SearchOptions, hybrid_search


def _build_principals(org: dict[str, Any]) -> dict[str, Principal]:
    groups_by_user: dict[str, set[str]] = {}
    for m in org["memberships"]:
        groups_by_user.setdefault(m["user_id"], set()).add(m["group_id"])
    roles_by_user: dict[str, set[str]] = {}
    for r in org["roles"]:
        roles_by_user.setdefault(r["user_id"], set()).add(r["role"])
    return {
        u["id"]: Principal(
            u["id"],
            u["tenant_id"],
            frozenset(groups_by_user.get(u["id"], set())),
            frozenset(roles_by_user.get(u["id"], set())),
        )
        for u in org["users"]
    }


def _readable_doc_counts(
    principals: dict[str, Principal], docs: list[dict[str, Any]]
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for uid, principal in principals.items():
        total = 0
        for d in docs:
            if d["classification"] == "restricted":
                continue
            acl = [
                AclEntry(e["principal_type"], e["principal_id"], e["effect"])
                for e in d["acl"]
            ]
            if can_read(principal, d["tenant_id"], acl, False).allowed:
                total += 1
        counts[uid] = total
    return counts


def _summarize_subset(rows: list[dict[str, float]]) -> dict[str, Any]:
    if not rows:
        return {"count": 0, "recall@5": 0.0, "mrr": 0.0}
    return {
        "count": len(rows),
        "recall@5": round(sum(r["recall@5"] for r in rows) / len(rows), 4),
        "mrr": round(sum(r["mrr"] for r in rows) / len(rows), 4),
    }


def run_retrieval(
    data_dir: Path,
    *,
    embedder_name: Literal["hash", "bge-m3"] = "hash",
    suite: str = "basic",
    k: int = 5,
    candidates: int = 20,
    database_url: str | None = None,
    experiments_path: Path | None = Path("evals/experiments.jsonl"),
    report_path: Path | None = None,
) -> dict[str, Any]:
    if suite != "basic":
        raise NotImplementedError(
            f"Retrieval suite {suite!r} is deferred to Phase 2; Phase 1 implements 'basic'."
        )

    data_dir = Path(data_dir)
    mode: Literal["fake", "live"] = "fake" if embedder_name == "hash" else "live"
    embed_dim = expected_embed_dim(mode)
    embedder: Embedder = HashEmbedder(256) if embedder_name == "hash" else BgeM3Embedder()
    base_settings = Settings()
    base_url = make_url(database_url or base_settings.database_url)
    db_name = f"nexus_eval_ret_{os.getpid()}"

    admin_engine = create_db_engine(
        base_url.set(database="postgres").render_as_string(hide_password=False)
    )
    eval_engine: Engine | None = None
    try:
        with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{db_name}"'))
        eval_url_str = base_url.set(database=db_name).render_as_string(hide_password=False)
        eval_engine = create_db_engine(eval_url_str)
        eval_settings = base_settings.model_copy(
            update={"database_url": eval_url_str, "demo_mode": mode, "embed_dim": embed_dim}
        )
        init_schema(eval_engine, embed_dim=embed_dim, settings=eval_settings)

        with session_scope(eval_engine) as session:
            load_dataset(session, data_dir, embedder, eval_settings)
            chunk_count = int(session.execute(text("SELECT count(*) FROM chunks")).scalar_one())

        org = json.loads((data_dir / "org.json").read_text(encoding="utf-8"))
        docs = json.loads((data_dir / "documents.json").read_text(encoding="utf-8"))
        principals = _build_principals(org)
        readable_counts = _readable_doc_counts(principals, docs)
        queries = read_jsonl(data_dir / "golden" / "retrieval.jsonl")

        modes: list[tuple[str, frozenset[Literal["vector", "keyword"]]]] = [
            ("keyword", frozenset({"keyword"})),
            ("vector", frozenset({"vector"})),
            ("vector+keyword", frozenset({"vector", "keyword"})),
        ]

        results_by_mode: dict[str, Any] = {}
        with session_scope(eval_engine) as session:
            for legs_label, legs in modes:
                opts = SearchOptions(legs=legs, fusion="rrf", candidates=candidates)
                all_rows: list[dict[str, Any]] = []
                low_doc_rows: list[dict[str, float]] = []
                id_rows: list[dict[str, float]] = []
                paraphrase_rows: list[dict[str, float]] = []
                latencies_ms: list[float] = []

                for item in queries:
                    principal = principals[item["user"]]
                    relevant = set(item["relevant_doc_ids"])
                    t0 = time.perf_counter()
                    # Request full candidate budget so document deduplication evaluates top-k unique docs fairly.
                    hits = hybrid_search(
                        session,
                        principal,
                        item["query"],
                        embedder,
                        k=candidates,
                        options=opts,
                    )
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    latencies_ms.append(elapsed_ms)

                    ranked_docs = [h.document_id for h in hits]
                    score_row = {
                        "recall@5": recall_at_k(ranked_docs, relevant, k),
                        "mrr": mrr(ranked_docs, relevant),
                    }
                    all_rows.append(score_row)
                    if readable_counts.get(item["user"], 0) <= 10:
                        low_doc_rows.append(score_row)
                    qtype = item.get("query_type", "standard")
                    if qtype == "id_query":
                        id_rows.append(score_row)
                    elif qtype == "korean_paraphrase":
                        paraphrase_rows.append(score_row)

                metrics = {
                    "mode": mode,
                    "count": len(all_rows),
                    "recall@5": round(sum(r["recall@5"] for r in all_rows) / len(all_rows), 4),
                    "mrr": round(sum(r["mrr"] for r in all_rows) / len(all_rows), 4),
                    "avg_latency_ms": round(sum(latencies_ms) / len(latencies_ms), 3),
                    "chunk_count": chunk_count,
                    "candidate_budget": candidates,
                    "short_result_policy": "evaluate_returned_without_padding",
                    "low_doc_le_10": _summarize_subset(low_doc_rows),
                    "id_query": _summarize_subset(id_rows),
                    "korean_paraphrase": _summarize_subset(paraphrase_rows),
                }
                results_by_mode[legs_label] = metrics

                if experiments_path is not None:
                    append_experiment(
                        experiments_path,
                        eval_name="retrieval",
                        config={
                            "parser": "builtin",
                            "chunk_strategy": "structure_prefix",
                            "chunk_max_chars": 800,
                            "chunk_overlap": 150,
                            "embedder": embedder.name,
                            "legs": legs_label,
                            "fusion": "rrf",
                            "alpha": None,
                            "reranker": "none",
                            "mmr_lambda": None,
                            "exact": False,
                            "k": k,
                            "llm": "none",
                            "corpus": "synthetic",
                            "hardware": default_hardware_label(),
                        },
                        metrics=metrics,
                        data_dir=data_dir,
                    )

        manifest_path = data_dir / "manifest.json"
        seed = (
            json.loads(manifest_path.read_text(encoding="utf-8")).get("seed", 20261210)
            if manifest_path.exists()
            else 20261210
        )
        report = {
            "header": report_header(
                seed=seed,
                models={"mode": mode, "embedder": embedder.name},
            ),
            "suite": suite,
            "k": k,
            "candidate_budget": candidates,
            "dedup_rule": "first_chunk_appearance_per_document",
            "short_result_policy": "evaluate_returned_without_padding",
            "results": results_by_mode,
        }
        if report_path is not None:
            Path(report_path).parent.mkdir(parents=True, exist_ok=True)
            Path(report_path).write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        return report
    finally:
        if eval_engine is not None:
            eval_engine.dispose()
        with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
        admin_engine.dispose()


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run SecureNexus retrieval comparison evaluation")
    parser.add_argument("--data", type=Path, default=Path("datasets/out"))
    parser.add_argument("--embedder", choices=("hash", "bge-m3"), default="hash")
    parser.add_argument("--suite", choices=("basic", "chunking", "ranking", "all"), default="basic")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--candidates", type=int, default=20)
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--experiments", type=Path, default=Path("evals/experiments.jsonl"))
    args = parser.parse_args(argv)

    report = run_retrieval(
        args.data,
        embedder_name=args.embedder,
        suite=args.suite,
        k=args.k,
        candidates=args.candidates,
        database_url=args.database_url,
        experiments_path=args.experiments,
        report_path=args.report,
    )
    print(json.dumps(report["results"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
