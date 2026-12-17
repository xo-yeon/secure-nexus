from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from securenexus.config import Settings
from securenexus.db import validate_embed_dimensions
from securenexus.embeddings.base import Embedder
from securenexus.ingestion.chunker import (
    CHUNKER_VERSION,
    DEFAULT_STRATEGY,
    ChunkStrategy,
    DocCategory,
    chunk_document,
)
from securenexus.ingestion.parsers import (
    Section,
    parse_docx,
    parse_markdown,
    parse_pdf,
)
from securenexus.ingestion.pii import scan_pii
from securenexus.policy.access import AclEntry
from securenexus.policy.classification import Classification, max_classification
from securenexus.policy.routing import embedding_allowed, external_embedding_allowed


class PolicyViolation(Exception):
    """Raised when ingestion violates classification, tenant, or embedding policy."""


@dataclass(frozen=True)
class DocMeta:
    author: str
    updated_at: datetime
    family_id: str
    version: int
    category: DocCategory = "general"
    source_ref: str | None = None


@dataclass(frozen=True)
class IngestResult:
    chunks: int
    effective_classification: Classification
    duplicate_of: str | None
    pii_counts: dict[str, int]
    needs_reindex: bool = False


def _parse_source(source_type: Literal["md", "pdf", "docx"], data: bytes) -> list[Section]:
    if source_type == "md":
        return parse_markdown(data.decode("utf-8"))
    if source_type == "pdf":
        return parse_pdf(data)
    if source_type == "docx":
        return parse_docx(data)
    raise ValueError(f"Unsupported source_type: {source_type!r}")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _normalized_hash(full_text: str) -> str:
    normalized = " ".join(full_text.lower().split())
    return _sha256_bytes(normalized.encode("utf-8"))


def _acl_fingerprint(acl: list[AclEntry]) -> str:
    canonical = sorted({(e.principal_type, e.principal_id, e.effect) for e in acl})
    payload = json.dumps(canonical, separators=(",", ":"), ensure_ascii=True)
    return _sha256_bytes(payload.encode("utf-8"))


def _embedding_fingerprint(
    *,
    source_type: str,
    strategy: ChunkStrategy,
    max_chars: int,
    overlap: int,
    embedder: Embedder,
    title: str,
) -> str:
    payload = {
        "chunker_version": CHUNKER_VERSION,
        "embedder_dim": embedder.dim,
        "embedder_is_private": embedder.is_private,
        "embedder_name": embedder.name,
        "max_chars": max_chars,
        "overlap": overlap,
        "parser": source_type,
        "strategy": strategy,
        "title": title,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _existing_embedding_allowed(
    existing_fp: str | None,
    effective_classification: Classification,
    settings: Settings,
) -> bool:
    if not existing_fp:
        return False
    try:
        parsed = json.loads(existing_fp)
    except (TypeError, ValueError):
        return False
    if not isinstance(parsed, dict):
        return False
    if parsed.get("embedder_is_private") is True:
        return True
    return external_embedding_allowed(effective_classification, settings)


def _format_vector(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.8f}" for x in vec) + "]"


def _upsert_document(
    session: Session,
    *,
    doc_id: str,
    tenant_id: str,
    title: str,
    classification: Classification,
    source_type: str,
    category: str,
    content_hash: str,
    embedding_fingerprint: str | None,
    normalized_hash: str,
    acl_fingerprint: str,
    meta: DocMeta,
    pii_counts: dict[str, int],
) -> None:
    session.execute(
        text(
            """
            INSERT INTO documents (
                id, tenant_id, title, classification, source_type, category,
                content_hash, embedding_fingerprint, normalized_hash, acl_fingerprint,
                author, updated_at, family_id, version, duplicate_of, pii_counts,
                source_ref, deleted_at
            ) VALUES (
                :id, :tenant_id, :title, :classification, :source_type, :category,
                :content_hash, :embedding_fingerprint, :normalized_hash, :acl_fingerprint,
                :author, :updated_at, :family_id, :version, NULL, CAST(:pii_counts AS jsonb),
                :source_ref, NULL
            )
            ON CONFLICT (id) DO UPDATE SET
                title = EXCLUDED.title,
                classification = EXCLUDED.classification,
                source_type = EXCLUDED.source_type,
                category = EXCLUDED.category,
                content_hash = EXCLUDED.content_hash,
                embedding_fingerprint = EXCLUDED.embedding_fingerprint,
                normalized_hash = EXCLUDED.normalized_hash,
                acl_fingerprint = EXCLUDED.acl_fingerprint,
                author = EXCLUDED.author,
                updated_at = EXCLUDED.updated_at,
                family_id = EXCLUDED.family_id,
                version = EXCLUDED.version,
                duplicate_of = NULL,
                pii_counts = EXCLUDED.pii_counts,
                source_ref = EXCLUDED.source_ref,
                deleted_at = NULL
            """
        ),
        {
            "id": doc_id,
            "tenant_id": tenant_id,
            "title": title,
            "classification": classification.value,
            "source_type": source_type,
            "category": category,
            "content_hash": content_hash,
            "embedding_fingerprint": embedding_fingerprint,
            "normalized_hash": normalized_hash,
            "acl_fingerprint": acl_fingerprint,
            "author": meta.author,
            "updated_at": meta.updated_at,
            "family_id": meta.family_id,
            "version": meta.version,
            "pii_counts": json.dumps(pii_counts, sort_keys=True),
            "source_ref": meta.source_ref,
        },
    )


def _sync_acl(session: Session, doc_id: str, acl: list[AclEntry]) -> None:
    session.execute(text("DELETE FROM document_acl WHERE document_id = :id"), {"id": doc_id})
    deduped = sorted({(e.principal_type, e.principal_id, e.effect) for e in acl})
    for principal_type, principal_id, effect in deduped:
        session.execute(
            text(
                """
                INSERT INTO document_acl (document_id, principal_type, principal_id, effect)
                VALUES (:doc_id, :principal_type, :principal_id, :effect)
                """
            ),
            {
                "doc_id": doc_id,
                "principal_type": principal_type,
                "principal_id": principal_id,
                "effect": effect,
            },
        )


def _clear_search_data(session: Session, doc_id: str) -> None:
    session.execute(text("DELETE FROM chunks WHERE document_id = :id"), {"id": doc_id})
    session.execute(text("DELETE FROM sections WHERE document_id = :id"), {"id": doc_id})


def _metadata_unchanged(
    existing: dict[str, Any],
    *,
    title: str,
    classification: Classification,
    source_type: str,
    category: str,
    acl_fp: str,
    meta: DocMeta,
    pii_counts: dict[str, int],
) -> bool:
    existing_pii = existing.get("pii_counts") or {}
    return (
        existing["title"] == title
        and existing["classification"] == classification.value
        and existing["source_type"] == source_type
        and existing["category"] == category
        and existing["acl_fingerprint"] == acl_fp
        and existing["author"] == meta.author
        and existing["updated_at"] == meta.updated_at
        and existing["family_id"] == meta.family_id
        and existing["version"] == meta.version
        and existing["source_ref"] == meta.source_ref
        and dict(existing_pii) == pii_counts
    )


def ingest_document(
    session: Session,
    *,
    doc_id: str,
    tenant_id: str,
    title: str,
    classification: Classification,
    acl: list[AclEntry],
    source_type: Literal["md", "pdf", "docx"],
    data: bytes,
    meta: DocMeta,
    embedder: Embedder,
    settings: Settings,
    audit_hook: Callable[..., None] | None = None,
    strategy: ChunkStrategy | None = None,
    max_chars: int = 800,
    overlap: int = 150,
) -> IngestResult:
    # 1. Parse source into location-preserving sections.
    sections = _parse_source(source_type, data)
    full_text = "\n".join(s.text for s in sections)

    # 2. Scan for PII patterns and upgrade classification if any detected.
    pii_counts = scan_pii(full_text)
    if pii_counts:
        effective_classification = max_classification(
            [classification, Classification.CONFIDENTIAL]
        )
        if audit_hook is not None:
            audit_hook(
                action="ingest",
                reason_code="pii_upgrade",
                meta={"pii_counts": dict(pii_counts)},
            )
    else:
        effective_classification = classification

    # 3. Inspect existing document state.
    existing_row = (
        session.execute(
            text("SELECT * FROM documents WHERE id = :id"),
            {"id": doc_id},
        )
        .mappings()
        .first()
    )
    existing = dict(existing_row) if existing_row is not None else None
    if existing is not None and existing["tenant_id"] != tenant_id:
        raise PolicyViolation("Cannot overwrite document belonging to another tenant")

    resolved_strategy: ChunkStrategy = (
        strategy if strategy is not None else DEFAULT_STRATEGY[meta.category]
    )
    content_hash = _sha256_bytes(data)
    norm_hash = _normalized_hash(full_text)
    acl_fp = _acl_fingerprint(acl)
    target_fp = _embedding_fingerprint(
        source_type=source_type,
        strategy=resolved_strategy,
        max_chars=max_chars,
        overlap=overlap,
        embedder=embedder,
        title=title,
    )

    # 4. Phase 1 skips duplicate merging (duplicate_of is always None).

    # 5. Enforce classification and embedding policies BEFORE any embedding call.
    if not embedding_allowed(effective_classification):
        _upsert_document(
            session,
            doc_id=doc_id,
            tenant_id=tenant_id,
            title=title,
            classification=effective_classification,
            source_type=source_type,
            category=meta.category,
            content_hash=content_hash,
            embedding_fingerprint=None,
            normalized_hash=norm_hash,
            acl_fingerprint=acl_fp,
            meta=meta,
            pii_counts=pii_counts,
        )
        _sync_acl(session, doc_id, acl)
        _clear_search_data(session, doc_id)
        session.flush()
        return IngestResult(
            chunks=0,
            effective_classification=effective_classification,
            duplicate_of=None,
            pii_counts=pii_counts,
            needs_reindex=False,
        )

    if not embedder.is_private and not external_embedding_allowed(
        effective_classification, settings
    ):
        if existing is None:
            raise PolicyViolation(
                f"External embedder {embedder.name!r} is disallowed for {effective_classification.value}"
            )
        _upsert_document(
            session,
            doc_id=doc_id,
            tenant_id=tenant_id,
            title=title,
            classification=effective_classification,
            source_type=source_type,
            category=meta.category,
            content_hash=content_hash,
            embedding_fingerprint=None,
            normalized_hash=norm_hash,
            acl_fingerprint=acl_fp,
            meta=meta,
            pii_counts=pii_counts,
        )
        _sync_acl(session, doc_id, acl)
        _clear_search_data(session, doc_id)
        session.flush()
        return IngestResult(
            chunks=0,
            effective_classification=effective_classification,
            duplicate_of=None,
            pii_counts=pii_counts,
            needs_reindex=True,
        )

    # Fail fast on config / embedder / DB vector dimension mismatch.
    validate_embed_dimensions(
        session,
        settings=settings,
        embedder=embedder,
        require_db_initialized=True,
    )

    # 6. Decide whether existing embeddings can be reused safely.
    existing_chunk_count = 0
    if existing is not None:
        existing_chunk_count = int(
            session.execute(
                text("SELECT count(*) FROM chunks WHERE document_id = :id"),
                {"id": doc_id},
            ).scalar_one()
        )

    can_reuse = (
        existing is not None
        and existing["deleted_at"] is None
        and existing["content_hash"] == content_hash
        and existing["embedding_fingerprint"] == target_fp
        and existing_chunk_count > 0
        and _existing_embedding_allowed(
            existing["embedding_fingerprint"], effective_classification, settings
        )
    )

    if can_reuse:
        assert existing is not None
        if _metadata_unchanged(
            existing,
            title=title,
            classification=effective_classification,
            source_type=source_type,
            category=meta.category,
            acl_fp=acl_fp,
            meta=meta,
            pii_counts=pii_counts,
        ):
            return IngestResult(
                chunks=0,
                effective_classification=effective_classification,
                duplicate_of=None,
                pii_counts=pii_counts,
                needs_reindex=False,
            )

        _upsert_document(
            session,
            doc_id=doc_id,
            tenant_id=tenant_id,
            title=title,
            classification=effective_classification,
            source_type=source_type,
            category=meta.category,
            content_hash=content_hash,
            embedding_fingerprint=target_fp,
            normalized_hash=norm_hash,
            acl_fingerprint=acl_fp,
            meta=meta,
            pii_counts=pii_counts,
        )
        _sync_acl(session, doc_id, acl)
        session.execute(
            text("UPDATE chunks SET classification = :cls WHERE document_id = :id"),
            {"cls": effective_classification.value, "id": doc_id},
        )
        session.flush()
        return IngestResult(
            chunks=0,
            effective_classification=effective_classification,
            duplicate_of=None,
            pii_counts=pii_counts,
            needs_reindex=False,
        )

    # Re-chunk, embed, and atomically replace sections + chunks.
    chunks = chunk_document(
        sections,
        resolved_strategy,
        title=title,
        max_chars=max_chars,
        overlap=overlap,
    )
    vectors = embedder.embed([c.embed_text for c in chunks]) if chunks else []
    if len(vectors) != len(chunks):
        raise ValueError(
            f"Embedder returned {len(vectors)} vectors for {len(chunks)} chunks"
        )
    for vec in vectors:
        if len(vec) != embedder.dim:
            raise ValueError(
                f"Embedder {embedder.name!r} returned vector of length {len(vec)}, expected {embedder.dim}"
            )

    _upsert_document(
        session,
        doc_id=doc_id,
        tenant_id=tenant_id,
        title=title,
        classification=effective_classification,
        source_type=source_type,
        category=meta.category,
        content_hash=content_hash,
        embedding_fingerprint=target_fp,
        normalized_hash=norm_hash,
        acl_fingerprint=acl_fp,
        meta=meta,
        pii_counts=pii_counts,
    )
    _sync_acl(session, doc_id, acl)
    _clear_search_data(session, doc_id)

    for sec_ord, section in enumerate(sections):
        session.execute(
            text(
                """
                INSERT INTO sections (document_id, ord, location, text)
                VALUES (:doc_id, :ord, :location, :text)
                """
            ),
            {
                "doc_id": doc_id,
                "ord": sec_ord,
                "location": section.location,
                "text": section.text,
            },
        )

    for chunk, vec in zip(chunks, vectors, strict=True):
        session.execute(
            text(
                """
                INSERT INTO chunks (
                    id, document_id, tenant_id, ord, section_ord, location,
                    text, embed_text, strategy, classification, embedding
                ) VALUES (
                    :id, :doc_id, :tenant_id, :ord, :section_ord, :location,
                    :text, :embed_text, :strategy, :classification, CAST(:embedding AS vector)
                )
                """
            ),
            {
                "id": f"{doc_id}:{chunk.ord}",
                "doc_id": doc_id,
                "tenant_id": tenant_id,
                "ord": chunk.ord,
                "section_ord": chunk.section_ord,
                "location": chunk.location,
                "text": chunk.text,
                "embed_text": chunk.embed_text,
                "strategy": resolved_strategy,
                "classification": effective_classification.value,
                "embedding": _format_vector(vec),
            },
        )

    session.flush()
    return IngestResult(
        chunks=len(chunks),
        effective_classification=effective_classification,
        duplicate_of=None,
        pii_counts=pii_counts,
        needs_reindex=False,
    )


def delete_document(session: Session, doc_id: str) -> list[str]:
    """Soft-delete a document and immediately remove its searchable chunks."""
    session.execute(
        text("UPDATE documents SET deleted_at = now() WHERE id = :id"),
        {"id": doc_id},
    )
    session.execute(
        text("DELETE FROM chunks WHERE document_id = :id"),
        {"id": doc_id},
    )
    session.flush()
    # Phase 1: duplicate merging is deferred to Phase 2, so always return empty list.
    return []
