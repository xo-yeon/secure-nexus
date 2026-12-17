from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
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
    reindex_ids: tuple[str, ...] = ()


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
    duplicate_of: str | None,
) -> None:
    result = session.execute(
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
                :author, :updated_at, :family_id, :version, :duplicate_of, CAST(:pii_counts AS jsonb),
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
                duplicate_of = EXCLUDED.duplicate_of,
                pii_counts = EXCLUDED.pii_counts,
                source_ref = EXCLUDED.source_ref,
                deleted_at = NULL
            WHERE documents.tenant_id = EXCLUDED.tenant_id
            RETURNING id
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
            "duplicate_of": duplicate_of,
        },
    )
    if result.scalar_one_or_none() is None:
        raise PolicyViolation("Cannot overwrite document belonging to another tenant")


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


def lock_tenant(session: Session, tenant_id: str) -> None:
    # Serialize group changes, including two simultaneous first inserts.
    # Ordinary reads and FK checks can still proceed.
    session.execute(text("SELECT id FROM tenants WHERE id=:tenant FOR NO KEY UPDATE"),
                    {"tenant": tenant_id}).scalar_one()


def current_acl(session: Session, doc_id: str) -> list[AclEntry]:
    rows = session.execute(text("""
        SELECT principal_type, principal_id, effect FROM document_acl WHERE document_id=:id
    """), {"id": doc_id})
    return [AclEntry(*row) for row in rows]


def _promote(session: Session, doc_id: str, tenant_id: str) -> list[str]:
    # Copies have no source text. Promote one deterministically, never clone the
    # departing document's chunks, headings or vectors under a different ID.
    first = session.execute(text("""
        SELECT id, classification FROM documents
        WHERE tenant_id=:tenant AND duplicate_of=:id AND deleted_at IS NULL
        ORDER BY updated_at ASC NULLS LAST, id LIMIT 1
    """), {"tenant": tenant_id, "id": doc_id}).one_or_none()
    if first is None:
        return []
    session.execute(text("""
        UPDATE documents SET duplicate_of=CASE WHEN id=:first THEN NULL ELSE :first END
        WHERE tenant_id=:tenant AND duplicate_of=:id AND deleted_at IS NULL
    """), {"tenant": tenant_id, "id": doc_id, "first": first.id})
    return [] if first.classification == "restricted" else [first.id]


@dataclass(frozen=True)
class _GroupChange:
    target: str | None = None
    adopt: str | None = None
    departing: bool = False


def _group_change(
    session: Session, existing: Mapping[str, Any] | None, *, doc_id: str, tenant_id: str, ready: bool,
    norm_hash: str, acl_fp: str, classification: Classification,
) -> _GroupChange:
    """Plan before embedding. Apply links only after the document write succeeds."""
    departing = bool(existing and existing["duplicate_of"] is None and (
        existing["normalized_hash"], existing["acl_fingerprint"], existing["classification"]
    ) != (norm_hash, acl_fp, classification.value))
    candidates = session.execute(text("""
        SELECT id, embedding_fingerprint IS NOT NULL AS indexed
        FROM documents
        WHERE tenant_id=:tenant AND normalized_hash=:norm AND acl_fingerprint=:acl
          AND classification=:level AND deleted_at IS NULL AND duplicate_of IS NULL AND id<>:id
        ORDER BY indexed DESC, id
    """), {"tenant": tenant_id, "norm": norm_hash, "acl": acl_fp,
           "level": classification.value, "id": doc_id})
    for candidate in candidates:
        if _acl_fingerprint(current_acl(session, candidate.id)) != acl_fp:
            continue
        # Pre-B4 data can have multiple indexed roots. Break that tie by ID,
        # without displacing an established root when inserting a new copy.
        legacy_root = (
            existing is not None and not departing and existing["deleted_at"] is None
            and existing["duplicate_of"] is None and existing["embedding_fingerprint"] is not None
            and doc_id < candidate.id
        )
        if ready and (not candidate.indexed or legacy_root):
            return _GroupChange(adopt=candidate.id, departing=departing)
        return _GroupChange(target=candidate.id, departing=departing)
    return _GroupChange(departing=departing)


def _apply_links(session: Session, doc_id: str, tenant_id: str, change: _GroupChange) -> list[str]:
    pending = _promote(session, doc_id, tenant_id) if change.departing else []
    if change.adopt is not None:
        _clear_search_data(session, change.adopt)
        session.execute(text("""
            UPDATE documents SET duplicate_of=:id, embedding_fingerprint=NULL
            WHERE tenant_id=:tenant AND deleted_at IS NULL AND id<>:id
              AND (id=:old OR duplicate_of=:old)
        """), {"id": doc_id, "old": change.adopt, "tenant": tenant_id})
    elif change.target is not None and not change.departing:
        # Flatten existing groups when migrating pre-deduplication data.
        session.execute(text("""
            UPDATE documents SET duplicate_of=:target
            WHERE tenant_id=:tenant AND duplicate_of=:id AND deleted_at IS NULL
        """), {"target": change.target, "id": doc_id, "tenant": tenant_id})
    return pending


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

    lock_tenant(session, tenant_id)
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

    allowed = embedding_allowed(effective_classification)
    blocked = allowed and not embedder.is_private and not external_embedding_allowed(
        effective_classification, settings
    )
    if blocked and existing is None:
        raise PolicyViolation(
            f"External embedder {embedder.name!r} is disallowed for {effective_classification.value}"
        )
    if allowed and not blocked:
        validate_embed_dimensions(session, settings=settings, embedder=embedder, require_db_initialized=True)

    change = _group_change(
        session, existing, doc_id=doc_id, tenant_id=tenant_id, norm_hash=norm_hash,
        acl_fp=acl_fp, classification=effective_classification, ready=allowed and not blocked,
    )
    duplicate_of = change.target
    index = allowed and not blocked and duplicate_of is None
    can_reuse = (
        index and existing is not None and existing["deleted_at"] is None
        and existing["duplicate_of"] is None
        and existing["content_hash"] == content_hash
        and existing["embedding_fingerprint"] == target_fp
        and _existing_embedding_allowed(target_fp, effective_classification, settings)
        and session.scalar(text("SELECT EXISTS (SELECT FROM chunks WHERE document_id=:id)"),
                           {"id": doc_id})
    )
    result = IngestResult(
        chunks=0, effective_classification=effective_classification,
        duplicate_of=duplicate_of, pii_counts=pii_counts,
        needs_reindex=blocked and duplicate_of is None,
    )
    unchanged_copy = (
        duplicate_of is not None and existing is not None and existing["deleted_at"] is None
        and existing["duplicate_of"] == duplicate_of and existing["content_hash"] == content_hash
    )
    if (can_reuse or unchanged_copy) and change.adopt is None and _metadata_unchanged(
        existing, title=title, classification=effective_classification,
        source_type=source_type, category=meta.category, acl_fp=acl_fp,
        meta=meta, pii_counts=pii_counts,
    ) and set(current_acl(session, doc_id)) == set(acl):
        return result

    if index and not can_reuse:
        chunks = chunk_document(sections, resolved_strategy, title=title,
                                max_chars=max_chars, overlap=overlap)
        vectors = embedder.embed([c.embed_text for c in chunks]) if chunks else []
        if len(vectors) != len(chunks):
            raise ValueError(f"Embedder returned {len(vectors)} vectors for {len(chunks)} chunks")
        for vec in vectors:
            if len(vec) != embedder.dim:
                raise ValueError(
                    f"Embedder {embedder.name!r} returned vector of length {len(vec)}, expected {embedder.dim}"
                )

    _upsert_document(
        session, doc_id=doc_id, tenant_id=tenant_id, title=title,
        classification=effective_classification, source_type=source_type, category=meta.category,
        content_hash=content_hash, embedding_fingerprint=target_fp if index else None,
        normalized_hash=norm_hash, acl_fingerprint=acl_fp, meta=meta, pii_counts=pii_counts,
        duplicate_of=duplicate_of,
    )
    _sync_acl(session, doc_id, acl)
    result = replace(result, reindex_ids=tuple(_apply_links(session, doc_id, tenant_id, change)))
    if can_reuse:
        session.execute(
            text("UPDATE chunks SET classification = :cls WHERE document_id = :id"),
            {"cls": effective_classification.value, "id": doc_id},
        )
        return result
    _clear_search_data(session, doc_id)
    if not index:
        return result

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
    return replace(result, chunks=len(chunks))


def update_document_acl(session: Session, doc_id: str, tenant_id: str, acl: list[AclEntry]) -> list[str]:
    lock_tenant(session, tenant_id)
    doc = session.execute(text("""
        SELECT * FROM documents WHERE id=:id AND tenant_id=:tenant AND deleted_at IS NULL
    """), {"id": doc_id, "tenant": tenant_id}).mappings().one_or_none()
    if doc is None:
        raise LookupError(doc_id)
    fp = _acl_fingerprint(acl)
    level = Classification(doc["classification"])
    change = _group_change(
        session, doc, doc_id=doc_id, tenant_id=tenant_id, norm_hash=doc["normalized_hash"],
        acl_fp=fp, classification=level, ready=doc["embedding_fingerprint"] is not None,
    )
    target = change.target
    _sync_acl(session, doc_id, acl)
    session.execute(text("""
        UPDATE documents SET acl_fingerprint=:fp, duplicate_of=:target,
            embedding_fingerprint=CASE WHEN :merged THEN NULL ELSE embedding_fingerprint END
        WHERE id=:id
    """), {"fp": fp, "target": target, "merged": target is not None, "id": doc_id})
    pending = _apply_links(session, doc_id, tenant_id, change)
    if target is not None:
        _clear_search_data(session, doc_id)
    elif doc["embedding_fingerprint"] is None and embedding_allowed(level):
        pending.append(doc_id)
    return pending


def delete_document(session: Session, doc_id: str) -> list[str]:
    tenant = session.scalar(text("SELECT tenant_id FROM documents WHERE id=:id"), {"id": doc_id})
    if tenant is None:
        return []
    lock_tenant(session, tenant)
    session.execute(text("""
        UPDATE documents SET deleted_at=now(), duplicate_of=NULL, embedding_fingerprint=NULL
        WHERE id=:id AND deleted_at IS NULL
    """), {"id": doc_id})
    _clear_search_data(session, doc_id)
    return _promote(session, doc_id, tenant)
