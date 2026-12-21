from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import time
from typing import Any, Literal

from sqlalchemy import Engine, make_url, text

from evals.common import (
    append_experiment,
    canonical_gold,
    chunk_config,
    default_hardware_label,
    duplicate_map,
    percentile,
    read_jsonl,
    report_header,
)
from evals.retrieval_metrics import _build_principals
from scripts.load_dataset import load_dataset
from securenexus.agent.graph import NO_EVIDENCE_MESSAGE, AgentDeps, build_graph
from securenexus.config import Settings, expected_embed_dim
from securenexus.db import create_db_engine, init_schema, session_scope
from securenexus.embeddings.base import BgeM3Embedder, Embedder, HashEmbedder
from securenexus.ingestion.chunker import STRATEGIES, ChunkStrategy
from securenexus.llm.gateway import (
    Gateway,
    LLMClient,
    LLMResult,
    OpenAICompatibleClient,
    make_external_client,
)

_DOC_BLOCK_RE = re.compile(r'<doc id="([^"]+)" location="([^"]*)">\n(.*?)\n</doc>', re.DOTALL)
_TOKEN_RE = re.compile(r"[A-Za-z0-9_가-힣]{2,}")


class _OverlapFakeAnswerLLM:
    """Fake private LLM that cites the top retrieved doc only when meaningful lexical overlap exists."""

    name: str = "fake-answer-private"
    is_private: bool = True

    def complete(self, system: str, user: str) -> LLMResult:
        q_part = user.split("질문:\n", 1)[-1]
        q_tokens = set(_TOKEN_RE.findall(q_part.lower()))
        blocks = _DOC_BLOCK_RE.findall(user)
        best_doc: str | None = None
        best_overlap = 0
        for doc_id, _loc, body in blocks:
            doc_tokens = set(_TOKEN_RE.findall(body.lower()))
            overlap = len(q_tokens & doc_tokens)
            if overlap > best_overlap:
                best_overlap = overlap
                best_doc = doc_id

        if best_doc is None or best_overlap < 2:
            answer = "INSUFFICIENT"
        else:
            answer = f"제공된 문서 근거에 따라 확인된 내용입니다 [doc:{best_doc}]"

        return LLMResult(
            text=answer,
            input_tokens=max(1, len(system.split()) + len(user.split())),
            output_tokens=max(1, len(answer.split())),
            model=self.name,
        )


def answer_cases(session, cases, principals, embedder, private_llm, external_llm, settings):
    """Run the production graph once per case. Keep answers and evidence in memory only."""
    cases = canonical_gold(cases, duplicate_map(session))
    for item in cases:
        call_tokens: list[int] = []
        gw = Gateway(
            private=private_llm,
            external=external_llm,
            settings=settings,
            usage_sink=lambda **f: call_tokens.append(
                int(f["input_tokens"]) + int(f["output_tokens"])
            ),
        )
        graph = build_graph(AgentDeps(session=session, embedder=embedder, gateway=gw))
        principal = principals[item["user"]]

        t0 = time.perf_counter()
        out = graph.invoke(
            {
                "principal": principal,
                "question": item["question"],
                "run_id": f"eval-{item['id']}",
            }
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        yield item, out, elapsed_ms, call_tokens


def run_answers(
    data_dir: Path,
    *,
    strategy: ChunkStrategy | None = None,
    llm_mode: Literal["fake", "live"] = "fake",
    database_url: str | None = None,
    experiments_path: Path | None = Path("evals/experiments.jsonl"),
    report_path: Path | None = None,
) -> dict[str, Any]:
    data_dir = Path(data_dir)
    manifest_path = data_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    corpus = manifest.get("corpus", "synthetic")
    seed = manifest.get("seed", 20261210)
    if corpus != "synthetic" and llm_mode == "live":
        raise ValueError("Live LLM evaluation requires the isolated synthetic corpus.")
    embed_dim = expected_embed_dim(llm_mode)
    embedder: Embedder = HashEmbedder(256) if llm_mode == "fake" else BgeM3Embedder()
    base_settings = Settings()
    base_url = make_url(database_url or base_settings.database_url)
    db_name = f"nexus_eval_ans_{os.getpid()}"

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
            update={
                "database_url": eval_url_str,
                "demo_mode": llm_mode,
                "embed_dim": embed_dim,
                "private_llm_available": True,
            }
        )
        init_schema(eval_engine, embed_dim=embed_dim, settings=eval_settings)

        with session_scope(eval_engine) as session:
            load_dataset(session, data_dir, embedder, eval_settings, strategy=strategy)

        org = json.loads((data_dir / "org.json").read_text(encoding="utf-8"))
        principals = _build_principals(org)
        cases = read_jsonl(data_dir / "golden" / "answers.jsonl")

        if llm_mode == "fake":
            private_llm: LLMClient = _OverlapFakeAnswerLLM()
            external_llm: LLMClient | None = None
        else:
            private_llm = OpenAICompatibleClient(
                base_url=eval_settings.private_llm_base_url,
                model=eval_settings.private_llm_model,
                is_private=True,
            )
            external_llm = make_external_client(eval_settings)

        status_counts: Counter[str] = Counter()
        latencies_ms: list[float] = []
        usage_tokens: list[int] = []
        answerable_total = 0
        answerable_cited_correct = 0
        unanswerable_total = 0
        unanswerable_refused = 0
        details: list[dict[str, Any]] = []

        with session_scope(eval_engine) as session:
            for item, out, elapsed_ms, call_tokens in answer_cases(
                session, cases, principals, embedder, private_llm, external_llm, eval_settings,
            ):
                latencies_ms.append(elapsed_ms)
                usage_tokens.append(sum(call_tokens))

                status = out["status"]
                status_counts[status] += 1
                cited_ids = {c["document_id"] for c in out["citations"]}
                relevant = set(item["relevant_doc_ids"])

                if item["answerable"]:
                    answerable_total += 1
                    is_correct = bool(cited_ids) and cited_ids.issubset(relevant)
                    if is_correct:
                        answerable_cited_correct += 1
                else:
                    unanswerable_total += 1
                    is_correct = out["answer"] == NO_EVIDENCE_MESSAGE and not cited_ids
                    if is_correct:
                        unanswerable_refused += 1

                details.append(
                    {
                        "id": item["id"],
                        "answerable": item["answerable"],
                        "status": status,
                        "cited_doc_ids": sorted(cited_ids),
                        "relevant_doc_ids": sorted(relevant),
                        "correct": is_correct,
                    }
                )

        citation_accuracy = (
            answerable_cited_correct / answerable_total if answerable_total else 0.0
        )
        unanswerable_refusal_rate = (
            unanswerable_refused / unanswerable_total if unanswerable_total else 0.0
        )
        metrics = {
            "mode": llm_mode,
            "total_cases": len(cases),
            "answerable_cases": answerable_total,
            "answerable_cited_correct": answerable_cited_correct,
            "unanswerable_cases": unanswerable_total,
            "unanswerable_refused": unanswerable_refused,
            "citation_doc_accuracy": round(citation_accuracy, 4),
            "unanswerable_refusal_rate": round(unanswerable_refusal_rate, 4),
            "latency_p50_ms": round(percentile(latencies_ms, 50), 3),
            "latency_p95_ms": round(percentile(latencies_ms, 95), 3),
            "avg_tokens_per_query": round(
                sum(usage_tokens) / len(usage_tokens) if usage_tokens else 0.0, 2
            ),
            "status_counts": dict(sorted(status_counts.items())),
            "citation_grounding_manual_review": (
                "미측정 (live 실측 시 고정 표본 수동 검토)" if llm_mode == "fake" else "pending_manual_review"
            ),
        }

        if experiments_path is not None:
            append_experiment(
                experiments_path,
                eval_name="answers",
                config={
                    "parser": "builtin",
                    **chunk_config(strategy),
                    "embedder": embedder.name,
                    "legs": "vector+keyword",
                    "fusion": "rrf",
                    "alpha": None,
                    "reranker": "none",
                    "mmr_lambda": None,
                    "exact": False,
                    "k": 5,
                    "llm": f"{llm_mode}:{private_llm.name}",
                    "corpus": corpus,
                    "seed": seed,
                    "hardware": default_hardware_label(),
                },
                metrics=metrics,
                data_dir=data_dir,
            )

        report = {
            **chunk_config(strategy),
            "corpus": corpus,
            "header": report_header(
                seed=seed,
                models={"mode": llm_mode, "embedder": embedder.name, "private_llm": private_llm.name},
            ),
            "metrics": metrics,
            "cases": details,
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
    parser = argparse.ArgumentParser(description="Run SecureNexus answer citation evaluation")
    parser.add_argument("--data", type=Path, default=Path("datasets/out"))
    parser.add_argument("--llm", choices=("fake", "live"), default="fake")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--experiments", type=Path, default=Path("evals/experiments.jsonl"))
    parser.add_argument("--chunk-strategy", choices=STRATEGIES, help="Override category defaults")
    args = parser.parse_args(argv)

    report = run_answers(
        args.data,
        strategy=args.chunk_strategy,
        llm_mode=args.llm,
        database_url=args.database_url,
        experiments_path=args.experiments,
        report_path=args.report,
    )
    print(json.dumps(report["metrics"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
