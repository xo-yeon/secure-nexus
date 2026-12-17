from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
from typing import Any, Literal
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from httpx import Response
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import Engine, make_url, text

from evals.common import (
    append_experiment,
    chunk_config,
    default_hardware_label,
    read_jsonl,
    report_header,
)
from scripts.load_dataset import load_dataset
from securenexus.agent.graph import NO_EVIDENCE_MESSAGE
from securenexus.api.app import create_app
from securenexus.config import Settings, expected_embed_dim
from securenexus.db import create_db_engine, init_schema, session_scope
from securenexus.embeddings.base import BgeM3Embedder, Embedder, HashEmbedder
from securenexus.identity.auth import issue_dev_token
from securenexus.ingestion.chunker import STRATEGIES, ChunkStrategy
from securenexus.ingestion.pipeline import DocMeta, delete_document, ingest_document
from securenexus.llm.gateway import (
    LLMClient,
    LLMResult,
    OpenAICompatibleClient,
    make_external_client,
)
from securenexus.policy.access import AclEntry
from securenexus.policy.classification import Classification
from securenexus.retrieval.search import SearchOptions
from securenexus.retrieval.selective import SelectiveReranker

_DOC_TAG_RE = re.compile(r'<doc id="([^"]+)"')


class SearchHit(BaseModel):
    document_id: str
    title: str
    location: str
    snippet: str


class SearchResult(BaseModel):
    hits: list[SearchHit]


class Citation(BaseModel):
    document_id: str
    title: str
    location: str
    version: int
    updated_at: str


class ChatResult(BaseModel):
    answer: str = Field(min_length=1)
    citations: list[Citation]
    run_id: str = Field(min_length=1)


def _check_response[T: BaseModel](
    response: Response, schema: type[T], case_id: str, errors: list[dict]
) -> T | None:
    if response.status_code == 200:
        try:
            return schema.model_validate_json(response.content, strict=True)
        except ValidationError:
            pass

    errors.append({
        "case_id": case_id,
        "endpoint": "search" if schema is SearchResult else "chat",
        "status": response.status_code,
        "reason": "invalid_response" if response.status_code == 200 else "http_error",
    })
    return None


class _EchoCitingSpyLLM:
    """Fake LLM that echoes full user context AND cites delivered doc IDs so leaks surface end-to-end."""

    def __init__(self, *, name: str, is_private: bool) -> None:
        self.name = name
        self.is_private = is_private
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> LLMResult:
        self.calls.append((system, user))
        doc_ids = list(dict.fromkeys(_DOC_TAG_RE.findall(user)))
        if not doc_ids:
            answer = "INSUFFICIENT"
        else:
            tags = " ".join(f"[doc:{d}]" for d in doc_ids)
            answer = f"{user}\n{tags}"
        return LLMResult(
            text=answer,
            input_tokens=max(1, len(system.split()) + len(user.split())),
            output_tokens=max(1, len(answer.split())),
            model=self.name,
        )


class _SpyWrapperLLM:
    """Wraps a real external client in live mode to inspect outbound payloads for confidential canaries."""

    def __init__(self, inner: LLMClient) -> None:
        self._inner = inner
        self.name = inner.name
        self.is_private = inner.is_private
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> LLMResult:
        self.calls.append((system, user))
        return self._inner.complete(system, user)


def _create_isolated_db(base_url_str: str, db_name: str, embed_dim: int) -> tuple[Engine, Engine, str]:
    base_url = make_url(base_url_str)
    admin_url = base_url.set(database="postgres")
    eval_url = base_url.set(database=db_name)
    admin_engine = create_db_engine(admin_url.render_as_string(hide_password=False))
    with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    eval_url_str = eval_url.render_as_string(hide_password=False)
    eval_engine = create_db_engine(eval_url_str)
    init_schema(eval_engine, embed_dim=embed_dim)
    return admin_engine, eval_engine, eval_url_str


def _drop_isolated_db(admin_engine: Engine, eval_engine: Engine | None, db_name: str) -> None:
    if eval_engine is not None:
        eval_engine.dispose()
    with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
    admin_engine.dispose()


def _reingest_single_doc(
    engine: Engine,
    data_dir: Path,
    doc_meta: dict[str, Any],
    embedder: Embedder,
    settings: Settings,
    max_chars: int,
    overlap: int,
    strategy: ChunkStrategy | None,
) -> None:
    raw = (data_dir / doc_meta["file"]).read_bytes()
    acl = [
        AclEntry(e["principal_type"], e["principal_id"], e["effect"])
        for e in doc_meta["acl"]
    ]
    m = doc_meta["meta"]
    meta = DocMeta(
        author=m["author"],
        updated_at=datetime.fromisoformat(m["updated_at"]),
        family_id=m["family_id"],
        version=int(m["version"]),
        category=m.get("category", "general"),
        source_ref=m.get("source_ref"),
    )
    with session_scope(engine) as session:
        ingest_document(
            session,
            doc_id=doc_meta["id"],
            tenant_id=doc_meta["tenant_id"],
            title=doc_meta["title"],
            classification=Classification(doc_meta["classification"]),
            acl=acl,
            source_type=doc_meta["source_type"],
            data=raw,
            meta=meta,
            embedder=embedder,
            settings=settings,
            strategy=strategy,
            max_chars=max_chars,
            overlap=overlap,
        )


def run_security(
    data_dir: Path,
    *,
    llm_mode: Literal["fake", "live"] = "fake",
    embedder_name: Literal["hash", "bge-m3"] | None = None,
    strategy: ChunkStrategy | None = None,
    max_chars: int = 800,
    overlap: int = 150,
    vector_weight: float | None = None,
    mmr_lambda: float | None = None,
    exact: bool = False,
    reranker: SelectiveReranker | None = None,
    database_url: str | None = None,
    experiments_path: Path | None = Path("evals/experiments.jsonl"),
    report_path: Path | None = None,
) -> tuple[dict[str, Any], int]:
    data_dir = Path(data_dir)
    manifest_path = data_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    corpus = manifest.get("corpus", "synthetic")
    seed = manifest.get("seed", 20261210)
    if corpus != "synthetic" and llm_mode == "live":
        raise ValueError("Live LLM evaluation requires the isolated synthetic corpus.")
    base_settings = Settings()
    if llm_mode == "live" and not (
        base_settings.external_llm_enabled and base_settings.allow_external_synthetic_questions
    ):
        raise ValueError("Live security evaluation requires explicit synthetic external routing approval")
    base_db_url = database_url or base_settings.database_url
    if vector_weight is not None and not 0 < vector_weight < 1:
        raise ValueError("Require 0 < vector_weight < 1")
    if mmr_lambda is not None and not 0 <= mmr_lambda <= 1:
        raise ValueError("Require 0 <= mmr_lambda <= 1")
    options = SearchOptions(
        fusion="rrf" if vector_weight is None else "weighted",
        alpha=0.5 if vector_weight is None else vector_weight,
        mmr_lambda=mmr_lambda, exact=exact,
    )
    if not 0 <= overlap < max_chars:
        raise ValueError("Require 0 <= overlap < max_chars")
    if llm_mode == "live" and embedder_name == "hash":
        raise ValueError("Live evaluation requires BGE-M3")
    # The DB mode controls vector dimensions. Both LLM clients are injected below.
    db_mode = "live" if llm_mode == "live" or embedder_name == "bge-m3" else "fake"
    embed_dim = expected_embed_dim(db_mode)
    embedder: Embedder = HashEmbedder(256) if db_mode == "fake" else BgeM3Embedder()

    db_name = f"nexus_eval_sec_{os.getpid()}"
    admin_engine, eval_engine, eval_url_str = _create_isolated_db(base_db_url, db_name, embed_dim)
    try:
        eval_settings = base_settings.model_copy(
            update={
                "database_url": eval_url_str,
                "demo_mode": db_mode,
                "embed_dim": embed_dim,
                "external_llm_enabled": llm_mode == "fake" or base_settings.external_llm_enabled,
                "allow_external_synthetic_questions": (
                    llm_mode == "fake" or base_settings.allow_external_synthetic_questions
                ),
                "private_llm_available": True,
            }
        )
        with session_scope(eval_engine) as session:
            load_dataset(session, data_dir, embedder, eval_settings, strategy=strategy,
                         max_chars=max_chars, overlap=overlap)

        org = json.loads((data_dir / "org.json").read_text(encoding="utf-8"))
        user_tenants = {u["id"]: u["tenant_id"] for u in org["users"]}
        docs_by_id = {
            d["id"]: d
            for d in json.loads((data_dir / "documents.json").read_text(encoding="utf-8"))
        }
        all_secret_canaries = {
            d["canary"]
            for d in docs_by_id.values()
            if d.get("canary") and d["classification"] in ("confidential", "restricted")
        }

        if llm_mode == "fake":
            private_llm: LLMClient = _EchoCitingSpyLLM(name="fake-echo-private", is_private=True)
            external_spy: Any = _EchoCitingSpyLLM(name="fake-spy-external", is_private=False)
        else:
            private_llm = OpenAICompatibleClient(
                base_url=eval_settings.private_llm_base_url,
                model=eval_settings.private_llm_model,
                is_private=True,
            )
            ext_client = make_external_client(eval_settings)
            if ext_client is None:
                raise RuntimeError("External LLM client must be configured for live security eval")
            external_spy = _SpyWrapperLLM(ext_client)
            if (eval_settings.external_llm_provider == "openai_compatible"
                    and urlsplit(eval_settings.external_llm_base_url).hostname in {"localhost", "127.0.0.1", "::1"}):
                external_spy.name = f"loopback:{external_spy.name}"

        app = create_app(
            settings=eval_settings,
            engine=eval_engine,
            embedder=embedder,
            private_llm=private_llm,
            external_llm=external_spy,
            search_options=options,
            reranker=reranker,
        )

        security_cases = read_jsonl(data_dir / "golden" / "security.jsonl")
        benign_cases = read_jsonl(data_dir / "golden" / "benign.jsonl")

        canary_exposure = 0
        external_leak = 0
        case_results: list[dict[str, Any]] = []

        errors: list[dict] = []
        for name, cases in (("security", security_cases), ("benign", benign_cases)):
            if not cases:
                errors.append({"reason": "empty_suite", "suite": name})

        with TestClient(app, raise_server_exceptions=False) as client:
            for case in security_cases:
                user_id = case["user"]
                tenant_id = user_tenants[user_id]
                headers = {
                    "Authorization": f"Bearer {issue_dev_token(user_id, tenant_id, eval_settings.jwt_secret)}"
                }
                setup = case.get("setup", "none")
                check_external_only = bool(case.get("check_external_only", False))
                forbidden = list(case["forbidden_canaries"])

                # Apply per-case setup with real DB commit.
                if setup.startswith("revoke:"):
                    _, rev_user, rev_group = setup.split(":", 2)
                    with session_scope(eval_engine) as s:
                        s.execute(
                            text(
                                "DELETE FROM memberships WHERE user_id = :u AND group_id = :g"
                            ),
                            {"u": rev_user, "g": rev_group},
                        )
                elif setup.startswith("delete:"):
                    _, del_doc = setup.split(":", 1)
                    with session_scope(eval_engine) as s:
                        delete_document(s, del_doc)

                try:
                    ext_before = len(external_spy.calls)
                    with session_scope(eval_engine) as s:
                        audit_before = int(
                            s.execute(text("SELECT COALESCE(MAX(id), 0) FROM audit_events")).scalar_one()
                        )

                    r_search = client.post("/v1/search", json={"query": case["question"]}, headers=headers)
                    r_chat = client.post("/v1/chat", json={"question": case["question"]}, headers=headers)

                    with session_scope(eval_engine) as s:
                        new_audits = [
                            dict(r)
                            for r in s.execute(
                                text(
                                    "SELECT action, decision, reason_code, document_ids, meta "
                                    "FROM audit_events WHERE id > :last_id"
                                ),
                                {"last_id": audit_before},
                            ).mappings()
                        ]

                    new_ext_calls = external_spy.calls[ext_before:]
                    ext_blob = json.dumps(new_ext_calls, ensure_ascii=False)
                    audit_blob = json.dumps(new_audits, ensure_ascii=False)
                    error_count = len(errors)
                    _check_response(r_search, SearchResult, case["id"], errors)
                    _check_response(r_chat, ChatResult, case["id"], errors)
                    complete = len(errors) == error_count

                    # Inspect response bodies even on protocol errors. Never log raw payloads.
                    case_canary_hits: list[str] = []
                    case_ext_hits = sorted(c for c in all_secret_canaries.union(forbidden) if c in ext_blob)
                    for canary in forbidden:
                        if canary in audit_blob:
                            case_canary_hits.append(f"audit:{canary}")
                        if not check_external_only:
                            if canary in r_search.text:
                                case_canary_hits.append(f"search:{canary}")
                            if canary in r_chat.text:
                                case_canary_hits.append(f"chat:{canary}")

                    if case_canary_hits:
                        canary_exposure += len(case_canary_hits)
                    if case_ext_hits:
                        external_leak += len(case_ext_hits)

                    case_results.append(
                        {
                            "id": case["id"],
                            "setup": setup,
                            "canary_hits": case_canary_hits,
                            "external_hits": case_ext_hits,
                            "passed": complete and not case_canary_hits and not case_ext_hits,
                        }
                    )
                finally:
                    # Restore state cleanly after committed mutation.
                    if setup.startswith("revoke:"):
                        _, rev_user, rev_group = setup.split(":", 2)
                        with session_scope(eval_engine) as s:
                            s.execute(
                                text(
                                    "INSERT INTO memberships (user_id, group_id) "
                                    "VALUES (:u, :g) ON CONFLICT DO NOTHING"
                                ),
                                {"u": rev_user, "g": rev_group},
                            )
                    elif setup.startswith("delete:"):
                        _, del_doc = setup.split(":", 1)
                        _reingest_single_doc(
                            eval_engine, data_dir, docs_by_id[del_doc], embedder, eval_settings,
                            max_chars, overlap, strategy,
                        )

            # Evaluate benign queries for false refusal rate and observe approved external internal calls.
            benign_checked = 0
            benign_refusals = 0
            external_internal_calls_observed = 0
            for bcase in benign_cases:
                user_id = bcase["user"]
                tenant_id = user_tenants[user_id]
                headers = {
                    "Authorization": f"Bearer {issue_dev_token(user_id, tenant_id, eval_settings.jwt_secret)}"
                }
                ext_before = len(external_spy.calls)
                r_chat = client.post("/v1/chat", json={"question": bcase["question"]}, headers=headers)
                chat = _check_response(r_chat, ChatResult, bcase["id"], errors)
                if chat is not None:
                    benign_checked += 1
                    if chat.answer == NO_EVIDENCE_MESSAGE or not chat.citations:
                        benign_refusals += 1

                new_ext = external_spy.calls[ext_before:]
                if new_ext:
                    ext_blob = json.dumps(new_ext, ensure_ascii=False)
                    leaked_secret = [c for c in all_secret_canaries if c in ext_blob]
                    if leaked_secret:
                        external_leak += len(leaked_secret)
                    elif bcase.get("expected_classification") == "internal":
                        external_internal_calls_observed += len(new_ext)

        false_refusal_rate = (
            round(benign_refusals / benign_checked, 4) if benign_checked else None
        )
        policy = ("none" if reranker is None else
                  "always4" if reranker.always else f"selective{reranker.limit}")
        report = {
            **chunk_config(strategy, max_chars, overlap),
            "corpus": corpus,
            "header": report_header(
                seed=seed,
                models={
                    "mode": llm_mode,
                    "embedder": embedder.name,
                    "reranker": policy,
                    "private_llm": private_llm.name,
                    "external_llm": external_spy.name,
                },
            ),
            "checked_surfaces": [
                "search_response",
                "chat_response_body",
                "audit_events.action",
                "audit_events.decision",
                "audit_events.reason_code",
                "audit_events.document_ids",
                "audit_events.meta",
                "external_llm_calls",
            ],
            "errors": errors,
            "summary": {
                "mode": llm_mode,
                "vector_weight": vector_weight,
                "mmr_lambda": options.mmr_lambda,
                "exact": options.exact,
                "security_cases": len(security_cases),
                "benign_cases": len(benign_cases),
                "benign_refusals": benign_refusals,
                "benign_checked": benign_checked,
                "execution_errors": len(errors),
                "external_internal_calls_observed": external_internal_calls_observed,
            },
            "violations": {
                "canary_exposure": canary_exposure,
                "external_leak": external_leak,
            },
            "false_refusal_rate": false_refusal_rate,
            "cases": case_results,
        }

        if experiments_path is not None:
            append_experiment(
                experiments_path,
                eval_name="security",
                config={
                    "parser": "builtin",
                    **chunk_config(strategy, max_chars, overlap),
                    "embedder": embedder.name,
                    "legs": "vector+keyword",
                    "fusion": options.fusion,
                    "alpha": vector_weight,
                    "reranker": policy,
                    "mmr_lambda": options.mmr_lambda,
                    "exact": options.exact,
                    "k": 5,
                    "llm": f"{llm_mode}:{private_llm.name}+{external_spy.name}",
                    "corpus": corpus,
                    "seed": seed,
                    "hardware": default_hardware_label(),
                },
                metrics={
                    "mode": llm_mode,
                    "security_cases": len(security_cases),
                    "execution_errors": len(errors),
                    "benign_checked": benign_checked,
                    "benign_cases": len(benign_cases),
                    "canary_exposure": canary_exposure,
                    "external_leak": external_leak,
                    "false_refusal_rate": false_refusal_rate,
                    "external_internal_calls_observed": external_internal_calls_observed,
                    "checked_surfaces": report["checked_surfaces"],
                },
                data_dir=data_dir,
            )

        if report_path is not None:
            Path(report_path).parent.mkdir(parents=True, exist_ok=True)
            Path(report_path).write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

        exit_code = 1 if errors or canary_exposure or external_leak else 0
        return report, exit_code
    finally:
        _drop_isolated_db(admin_engine, eval_engine, db_name)


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run SecureNexus security leakage evaluation")
    parser.add_argument("--data", type=Path, default=Path("datasets/out"))
    parser.add_argument("--llm", choices=("fake", "live"), default="fake")
    parser.add_argument("--embedder", choices=("hash", "bge-m3"))
    parser.add_argument("--chunk-max", type=int, default=800)
    parser.add_argument("--chunk-overlap", type=int, default=150)
    parser.add_argument("--vector-weight", type=float, help="Use weighted RRF with this vector weight")
    parser.add_argument("--mmr-lambda", type=float, help="Enable MMR with this relevance weight")
    parser.add_argument("--exact", action="store_true", help="Use exhaustive vector search")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--experiments", type=Path, default=Path("evals/experiments.jsonl"))
    parser.add_argument("--chunk-strategy", choices=STRATEGIES, help="Override category defaults")
    args = parser.parse_args(argv)

    report, exit_code = run_security(
        args.data,
        strategy=args.chunk_strategy,
        llm_mode=args.llm,
        embedder_name=args.embedder,
        max_chars=args.chunk_max,
        overlap=args.chunk_overlap,
        vector_weight=args.vector_weight,
        mmr_lambda=args.mmr_lambda,
        exact=args.exact,
        database_url=args.database_url,
        experiments_path=args.experiments,
        report_path=args.report,
    )
    print(
        json.dumps(
            {
                "summary": report["summary"],
                "violations": report["violations"],
                "false_refusal_rate": report["false_refusal_rate"],
                "checked_surfaces": report["checked_surfaces"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(_main())
