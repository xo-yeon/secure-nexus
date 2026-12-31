from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
import re
from time import perf_counter
from typing import Any, Literal
import uuid

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from securenexus.agent.graph import AgentDeps, build_graph
from securenexus.api.documents import documents_router, group_allow_rules, require_doc_admin
from securenexus.api.module_web import serve_module
from securenexus.api.oidc import auth_router
from securenexus.audit.log import record_audit, record_usage
from securenexus.config import Settings, get_settings
from securenexus.db import get_engine, session_scope, validate_embed_dimensions
from securenexus.embeddings.base import BgeM3Embedder, Embedder, HashEmbedder
from securenexus.identity.auth import AuthError, Principal, resolve_principal
from securenexus.ingestion.archive import reindex_archived_documents
from securenexus.ingestion.pipeline import current_acl, delete_document, lock_tenant, update_document_acl
from securenexus.policy.access import AclEntry
from securenexus.llm.gateway import (
    Gateway,
    LLMClient,
    LLMResult,
    OpenAICompatibleClient,
    make_external_client,
)
from securenexus.retrieval.selective import SelectiveReranker
from securenexus.retrieval.search import SearchObserver, SearchOptions, hybrid_search
from securenexus.retrieval.temporal import asked_day, transition

_DOC_BLOCK_RE = re.compile(r'<doc id="([^"]+)" location="([^"]*)">\n(.*?)\n</doc>', re.DOTALL)


class _DemoFakeLLM:
    """Default private fake LLM used when DEMO_MODE=fake without an injected LLMClient."""

    name: str = "fake-demo-private"
    is_private: bool = True

    def complete(self, system: str, user: str) -> LLMResult:
        context, _, question = user.partition("\n\n질문:\n")
        terms = set(re.findall(r"[a-z0-9_가-힣]{2,}", question.lower()))
        codes = {word for word in terms if "_" in word}
        answer = "INSUFFICIENT"
        best_overlap = 0
        # Search already ordered evidence by when it applied; word counts must not undo that.
        timed = asked_day(question, date.today()) is not None or transition(question) is not None
        for doc_id, location, snippet in _DOC_BLOCK_RE.findall(context):
            words = set(re.findall(r"[a-z0-9_가-힣]{2,}", f"{location} {snippet}".lower()))
            # Explicit reference codes must be present, even when generic keywords match.
            # Korean particles stay attached to question words, so match those by prefix.
            overlap = sum(any(term.startswith(word) for word in words) for term in terms) if timed else len(terms & words)
            if not codes.issubset(words) or (not codes and overlap < 2):
                continue
            if overlap > best_overlap:
                excerpt = snippet.strip()[:180].replace("\n", " ")
                answer = f"{excerpt} [doc:{doc_id}]"
                best_overlap = overlap
                if timed:
                    break
        return LLMResult(
            text=answer,
            input_tokens=max(1, len(system.split()) + len(user.split())),
            output_tokens=max(1, len(answer.split())),
            model=self.name,
        )


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    query: str
    k: int = Field(default=5, ge=1, le=50)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    question: str


class AclEntryPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    principal_type: Literal["user", "group"]
    principal_id: str
    effect: Literal["allow", "deny"]


class AclPatchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    acl: list[AclEntryPayload]


class GroupAclPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    groups: list[str] = Field(max_length=128)


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(status_code=401, detail="unauthorized")
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(status_code=401, detail="unauthorized")
    return parts[1].strip()


def _default_embedder(settings: Settings) -> Embedder:
    if settings.demo_mode == "fake":
        return HashEmbedder(settings.embed_dim)
    return BgeM3Embedder()


def _default_private_llm(settings: Settings) -> LLMClient | None:
    if not settings.private_llm_available:
        return None
    if settings.demo_mode == "fake":
        return _DemoFakeLLM()
    if not settings.private_llm_model:
        return None
    return OpenAICompatibleClient(
        base_url=settings.private_llm_base_url,
        model=settings.private_llm_model,
        is_private=True,
    )


_UNSET: Any = object()


def create_app(
    settings: Settings | None = None,
    *,
    engine: Engine | None = None,
    embedder: Embedder | None = None,
    private_llm: LLMClient | None = _UNSET,
    external_llm: LLMClient | None = _UNSET,
    search_options: SearchOptions = SearchOptions(),
    search_observer: SearchObserver | None = None,
    reranker: SelectiveReranker | None = None,
    validate_db: bool = True,
    module_dir: Path | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    eng = engine or get_engine(cfg)
    resolved_embedder = embedder or _default_embedder(cfg)
    resolved_private = _default_private_llm(cfg) if private_llm is _UNSET else private_llm
    resolved_external = make_external_client(cfg) if external_llm is _UNSET else external_llm

    if validate_db:
        validate_embed_dimensions(
            eng,
            settings=cfg,
            embedder=resolved_embedder,
            require_db_initialized=True,
        )

    app = FastAPI(title="SecureNexus API", version="0.1.0")
    app.include_router(auth_router(cfg, eng))

    if cfg.auth_mode == "oidc":
        @app.middleware("http")
        async def protect_api_responses(request: Request, call_next):
            response = await call_next(request)
            if request.url.path.startswith("/v1/"):
                response.headers["Cache-Control"] = "no-store"
                response.headers["Referrer-Policy"] = "no-referrer"
                response.headers["X-Content-Type-Options"] = "nosniff"
            return response

    if reranker is not None:
        @app.middleware("http")
        async def mark_received(request: Request, call_next):
            request.state.received = perf_counter()
            return await call_next(request)

    def get_token(authorization: str | None = Header(default=None)) -> str:
        return _extract_bearer_token(authorization)

    def _authenticate(session: Session, token: str) -> Principal:
        try:
            return resolve_principal(session, token, cfg)
        except AuthError as exc:
            raise HTTPException(status_code=401, detail="unauthorized") from exc

    app.include_router(documents_router(cfg, eng, resolved_embedder, get_token, _authenticate))

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "demo_mode": cfg.demo_mode}

    @app.get("/v1/me")
    def current_user(response: Response, token: str = Depends(get_token)) -> dict[str, Any]:
        with session_scope(eng) as session:
            principal = _authenticate(session, token)
            response.headers["Cache-Control"] = "no-store"
            return {"user_id": principal.user_id, "tenant_id": principal.tenant_id, "roles": sorted(principal.roles)}

    @app.post("/v1/search")
    def search_endpoint(
        request: Request,
        body: SearchRequest,
        token: str = Depends(get_token),
    ) -> dict[str, Any]:
        with session_scope(eng) as session:
            principal = _authenticate(session, token)
            hits = hybrid_search(
                session,
                principal,
                body.query,
                resolved_embedder,
                k=body.k,
                options=search_options,
                on_stage=search_observer,
                reranker=reranker,
                received=getattr(request.state, "received", None),
                audit_hook=lambda reason, doc_ids: record_audit(
                    session,
                    tenant_id=principal.tenant_id,
                    actor_id=principal.user_id,
                    action="reauth_drop",
                    decision="drop",
                    reason_code=reason,
                    document_ids=doc_ids,
                    meta={"dropped_count": len(doc_ids)},
                ),
            )
            record_audit(
                session,
                tenant_id=principal.tenant_id,
                actor_id=principal.user_id,
                action="search",
                decision="ok",
                reason_code="ok",
                document_ids=[h.document_id for h in hits],
                meta={"k": body.k, "hit_count": len(hits), "legs": ["keyword", "vector"]},
            )
            return {
                "hits": [
                    {
                        "document_id": h.document_id,
                        "title": h.title,
                        "location": h.location,
                        "snippet": h.text[:200],
                    }
                    for h in hits
                ]
            }

    @app.post("/v1/chat")
    def chat_endpoint(
        request: Request,
        body: ChatRequest,
        token: str = Depends(get_token),
    ) -> dict[str, Any]:
        run_id = uuid.uuid4().hex
        with session_scope(eng) as session:
            principal = _authenticate(session, token)
            gateway = Gateway(
                private=resolved_private,
                external=resolved_external,
                settings=cfg,
                usage_sink=lambda **fields: record_usage(session, **fields),
                audit_sink=lambda **fields: record_audit(
                    session,
                    actor_id=principal.user_id,
                    **fields,
                ),
            )
            graph = build_graph(
                AgentDeps(
                    session=session,
                    embedder=resolved_embedder,
                    gateway=gateway,
                    search_options=search_options,
                    reranker=reranker,
                    received=getattr(request.state, "received", None),
                )
            )
            out = graph.invoke(
                {
                    "principal": principal,
                    "question": body.question,
                    "run_id": run_id,
                }
            )
            return {
                "answer": out["answer"],
                "citations": out["citations"],
                "run_id": run_id,
            }

    @app.patch("/v1/documents/{doc_id}/acl")
    def patch_acl_endpoint(
        doc_id: str,
        body: AclPatchRequest | GroupAclPatchRequest,
        token: str = Depends(get_token),
    ) -> dict[str, Any]:
        with session_scope(eng) as session:
            principal = require_doc_admin(_authenticate(session, token))

            if isinstance(body, GroupAclPatchRequest):
                lock_tenant(session, principal.tenant_id)
                if not session.scalar(text("""
                    SELECT 1 FROM documents WHERE id=:id AND tenant_id=:tenant AND deleted_at IS NULL
                """), {"id": doc_id, "tenant": principal.tenant_id}):
                    raise HTTPException(404, "not found")
                acl = group_allow_rules(session, principal.tenant_id, body.groups)
                acl.extend(entry for entry in current_acl(session, doc_id)
                           if entry.principal_type != "group" or entry.effect != "allow")
            else:
                acl = [AclEntry(e.principal_type, e.principal_id, e.effect) for e in body.acl]
            try:
                pending = update_document_acl(session, doc_id, principal.tenant_id, acl)
            except LookupError:
                raise HTTPException(status_code=404, detail="not found") from None
            pending = reindex_archived_documents(session, principal.tenant_id, pending, resolved_embedder, cfg)
            record_audit(
                session,
                tenant_id=principal.tenant_id,
                actor_id=principal.user_id,
                action="acl_update",
                decision="ok",
                reason_code="ok",
                document_ids=[doc_id],
                meta={"entry_count": len(set(acl))},
            )
            return {"status": "updated", "document_id": doc_id, "reindex_ids": pending}

    @app.delete("/v1/documents/{doc_id}")
    def delete_document_endpoint(
        doc_id: str,
        token: str = Depends(get_token),
    ) -> dict[str, Any]:
        with session_scope(eng) as session:
            principal = require_doc_admin(_authenticate(session, token))

            lock_tenant(session, principal.tenant_id)
            found = session.execute(
                text(
                    "SELECT id FROM documents "
                    "WHERE id = :id AND tenant_id = :tenant_id AND deleted_at IS NULL"
                ),
                {"id": doc_id, "tenant_id": principal.tenant_id},
            ).scalar_one_or_none()
            if found is None:
                raise HTTPException(status_code=404, detail="not found")

            chunk_count = int(
                session.execute(
                    text("SELECT count(*) FROM chunks WHERE document_id = :id"),
                    {"id": doc_id},
                ).scalar_one()
            )
            pending = delete_document(session, doc_id)
            pending = reindex_archived_documents(session, principal.tenant_id, pending, resolved_embedder, cfg)
            record_audit(
                session,
                tenant_id=principal.tenant_id,
                actor_id=principal.user_id,
                action="delete",
                decision="ok",
                reason_code="ok",
                document_ids=[doc_id],
                meta={"deleted_chunks": chunk_count},
            )
            return {"status": "deleted", "document_id": doc_id, "reindex_ids": pending}

    @app.get("/v1/admin/audit-events")
    def list_audit_events(
        limit: int = Query(default=50, ge=1, le=500),
        token: str = Depends(get_token),
    ) -> dict[str, Any]:
        with session_scope(eng) as session:
            principal = _authenticate(session, token)
            if "auditor" not in principal.roles:
                raise HTTPException(status_code=403, detail="forbidden")

            rows = (
                session.execute(
                    text(
                        """
                        SELECT id, tenant_id, actor_id, action, decision, reason_code,
                               document_ids, meta, at
                        FROM audit_events
                        WHERE tenant_id = :tenant_id
                        ORDER BY at DESC, id DESC
                        LIMIT :limit
                        """
                    ),
                    {"tenant_id": principal.tenant_id, "limit": limit},
                )
                .mappings()
                .all()
            )
            return {
                "events": [
                    {
                        "id": int(r["id"]),
                        "tenant_id": r["tenant_id"],
                        "actor_id": r["actor_id"],
                        "action": r["action"],
                        "decision": r["decision"],
                        "reason_code": r["reason_code"],
                        "document_ids": list(r["document_ids"]),
                        "meta": dict(r["meta"]),
                        "at": r["at"].isoformat(),
                    }
                    for r in rows
                ]
            }

    @app.get("/v1/admin/usage")
    def list_usage(
        since: datetime | None = Query(default=None),
        token: str = Depends(get_token),
    ) -> dict[str, Any]:
        with session_scope(eng) as session:
            principal = _authenticate(session, token)
            if "auditor" not in principal.roles:
                raise HTTPException(status_code=403, detail="forbidden")

            if since is not None:
                rows = (
                    session.execute(
                        text(
                            """
                            SELECT id, tenant_id, run_id, model, route,
                                   input_tokens, output_tokens, latency_ms, at
                            FROM usage_events
                            WHERE tenant_id = :tenant_id
                              AND at >= :since
                            ORDER BY at DESC, id DESC
                            """
                        ),
                        {"tenant_id": principal.tenant_id, "since": since},
                    )
                    .mappings()
                    .all()
                )
            else:
                rows = (
                    session.execute(
                        text(
                            """
                            SELECT id, tenant_id, run_id, model, route,
                                   input_tokens, output_tokens, latency_ms, at
                            FROM usage_events
                            WHERE tenant_id = :tenant_id
                            ORDER BY at DESC, id DESC
                            """
                        ),
                        {"tenant_id": principal.tenant_id},
                    )
                    .mappings()
                    .all()
                )
            return {
                "usage": [
                    {
                        "id": int(r["id"]),
                        "tenant_id": r["tenant_id"],
                        "run_id": r["run_id"],
                        "model": r["model"],
                        "route": r["route"],
                        "input_tokens": int(r["input_tokens"]),
                        "output_tokens": int(r["output_tokens"]),
                        "latency_ms": float(r["latency_ms"]),
                        "at": r["at"].isoformat(),
                    }
                    for r in rows
                ]
            }

    directory = module_dir or (Path(cfg.module_web_dir) if cfg.module_web_dir else None)
    if directory is not None:
        app.include_router(serve_module(cfg, directory))
        assets = directory / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="module-assets")
    return app
