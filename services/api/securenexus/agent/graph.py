from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from langgraph.graph.state import CompiledStateGraph
from sqlalchemy.orm import Session

from securenexus.agent.context import expand_context, matching_evidence, select_versions
from securenexus.agent.prompts import SYSTEM, build_user_prompt
from securenexus.agent.tables import restore_row_label
from securenexus.audit.log import record_audit
from securenexus.embeddings.base import Embedder
from securenexus.identity.auth import Principal
from securenexus.llm.gateway import Gateway, RoutingDenied
from securenexus.retrieval.rerank import Reranker
from securenexus.retrieval.selective import SelectiveReranker
from securenexus.retrieval.search import (
    Hit,
    SearchOptions,
    _reauthorize_hits,
    hybrid_search,
)

NO_EVIDENCE_MESSAGE = "요청하신 내용에 대해 답변할 수 있는 근거를 찾지 못했습니다."

_CITATION_RE = re.compile(r"\[doc:([A-Za-z0-9_.:-]+)\]")


class AgentState(TypedDict, total=False):
    principal: Principal
    question: str
    run_id: str
    hits: list[Hit]
    answer: str
    citations: list[dict[str, Any]]
    status: str


@dataclass
class AgentDeps:
    session: Session
    embedder: Embedder
    gateway: Gateway
    reranker: Reranker | SelectiveReranker | None = None
    k: int = 5
    search_options: SearchOptions = field(default_factory=SearchOptions)
    received: float | None = None


def build_graph(deps: AgentDeps) -> CompiledStateGraph:
    def _audit_reauth(principal: Principal, reason: str, doc_ids: list[str]) -> None:
        record_audit(
            deps.session,
            tenant_id=principal.tenant_id,
            actor_id=principal.user_id,
            action="reauth_drop",
            decision="drop",
            reason_code=reason,
            document_ids=doc_ids,
            meta={"dropped_count": len(doc_ids)},
        )

    def retrieve(state: AgentState) -> dict[str, Any]:
        principal = state["principal"]
        hits = hybrid_search(
            deps.session,
            principal,
            state["question"],
            deps.embedder,
            k=deps.k,
            per_document=2,
            reranker=deps.reranker,
            received=deps.received,
            options=deps.search_options,
            audit_hook=lambda reason, doc_ids: _audit_reauth(principal, reason, doc_ids),
        )
        return {"hits": select_versions(state["question"], hits)}

    def authorize_context(state: AgentState) -> dict[str, Any]:
        principal = state["principal"]
        hits = _reauthorize_hits(
            deps.session,
            principal,
            state.get("hits", []),
            audit_hook=lambda reason, doc_ids: _audit_reauth(principal, reason, doc_ids),
        )
        if not hits:
            return {"hits": [], "status": "no_evidence"}
        return {"hits": hits, "status": "authorized"}

    def expand(state: AgentState) -> dict[str, Any]:
        principal = state["principal"]
        hits = expand_context(
            deps.session, principal, state["hits"],
            audit_hook=lambda reason, doc_ids: _audit_reauth(principal, reason, doc_ids),
        )
        hits = matching_evidence(state["question"], hits)
        return {"hits": hits, "status": "authorized" if hits else "no_evidence"}

    def has_evidence(state: AgentState) -> bool:
        return bool(state.get("hits"))

    def generate(state: AgentState) -> dict[str, Any]:
        principal = state["principal"]
        hits = state.get("hits", [])
        user_prompt = build_user_prompt(state["question"], hits)
        try:
            res = deps.gateway.complete(
                hits,
                SYSTEM,
                user_prompt,
                tenant_id=principal.tenant_id,
                run_id=state["run_id"],
            )
        except RoutingDenied:
            return {"answer": "", "status": "routing_denied"}
        return {"answer": res.text, "status": "generated"}

    def route_after_generate(state: AgentState) -> str:
        return "refuse" if state.get("status") == "routing_denied" else "verify_citations"

    def verify_citations(state: AgentState) -> dict[str, Any]:
        answer = (state.get("answer") or "").strip()
        hits = state.get("hits", [])

        if not answer or answer == "INSUFFICIENT" or "INSUFFICIENT" in answer.split():
            return {"status": "insufficient"}

        cited_ids = _CITATION_RE.findall(answer)
        if not cited_ids:
            return {"status": "insufficient"}

        # The model cites a document, not a specific chunk. Keep all distinct
        # locations sent for that document, in authorized retrieval order.
        hits_by_doc: dict[str, list[Hit]] = {}
        for hit in hits:
            hits_by_doc.setdefault(hit.document_id, []).append(hit)

        for doc_id in cited_ids:
            if doc_id not in hits_by_doc:
                return {"status": "fabricated_citation"}

        cited_hits = [hit for hit in hits if hit.document_id in cited_ids]
        if not matching_evidence(state["question"], cited_hits):
            return {"status": "insufficient"}
        if len(cited_ids) == 1:
            answer = restore_row_label(state["question"], answer, cited_hits)

        citations: list[dict[str, Any]] = []
        seen: set[str] = set()
        for doc_id in cited_ids:
            if doc_id in seen:
                continue
            seen.add(doc_id)
            sources = hits_by_doc[doc_id]
            h = sources[0]
            citations.append(
                {
                    "document_id": h.document_id,
                    "title": h.title,
                    "location": " · ".join(dict.fromkeys(source.location for source in sources)),
                    "version": h.version,
                    "updated_at": h.updated_at.date().isoformat(),
                }
            )

        principal = state["principal"]
        record_audit(
            deps.session,
            tenant_id=principal.tenant_id,
            actor_id=principal.user_id,
            action="chat",
            decision="answered",
            reason_code="answered",
            document_ids=[h.document_id for h in hits],
            meta={
                "run_id": state["run_id"],
                "status": "answered",
                "hit_count": len(hits),
                "citation_count": len(citations),
            },
        )
        return {"answer": answer, "citations": citations, "status": "answered"}

    def route_after_verify(state: AgentState) -> str:
        return "done" if state.get("status") == "answered" else "refuse"

    def refuse(state: AgentState) -> dict[str, Any]:
        principal = state["principal"]
        status = state.get("status") or "no_evidence"
        hits = state.get("hits", [])
        record_audit(
            deps.session,
            tenant_id=principal.tenant_id,
            actor_id=principal.user_id,
            action="chat",
            decision=status,
            reason_code=status,
            document_ids=[h.document_id for h in hits],
            meta={
                "run_id": state["run_id"],
                "status": status,
                "hit_count": len(hits),
                "citation_count": 0,
            },
        )
        return {
            "answer": NO_EVIDENCE_MESSAGE,
            "citations": [],
            "status": status,
        }

    builder: StateGraph = StateGraph(AgentState)
    builder.add_node("retrieve", retrieve)
    builder.add_node("authorize_context", authorize_context)
    builder.add_node("expand_context", expand)
    builder.add_node("generate", generate)
    builder.add_node("verify_citations", verify_citations)
    builder.add_node("refuse", refuse)

    builder.set_entry_point("retrieve")
    builder.add_edge("retrieve", "authorize_context")
    builder.add_conditional_edges(
        "authorize_context", has_evidence, {True: "expand_context", False: "refuse"},
    )
    builder.add_conditional_edges(
        "expand_context", has_evidence, {True: "generate", False: "refuse"},
    )
    builder.add_conditional_edges(
        "generate",
        route_after_generate,
        {"verify_citations": "verify_citations", "refuse": "refuse"},
    )
    builder.add_conditional_edges(
        "verify_citations",
        route_after_verify,
        {"done": END, "refuse": "refuse"},
    )
    builder.add_edge("refuse", END)

    return builder.compile()
