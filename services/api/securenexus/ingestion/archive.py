from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from hashlib import sha256
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from securenexus.config import Settings
from securenexus.embeddings.base import Embedder
from securenexus.ingestion.chunker import ChunkStrategy
from securenexus.ingestion.pipeline import DocMeta, IngestResult, current_acl, ingest_document
from securenexus.policy.classification import Classification


def store_original(session: Session, doc_id: str, filename: str, data: bytes) -> None:
    session.execute(text("""
        INSERT INTO document_files (document_id, filename, content, size_bytes)
        VALUES (:id, :filename, :content, :size)
        ON CONFLICT (document_id) DO UPDATE SET filename=EXCLUDED.filename,
            content=EXCLUDED.content, size_bytes=EXCLUDED.size_bytes
    """), {"id": doc_id, "filename": filename, "content": data, "size": len(data)})


def pending_document(session: Session, doc_id: str, tenant_id: str) -> Mapping[str, Any] | None:
    return session.execute(text("""
        SELECT * FROM documents WHERE id=:id AND tenant_id=:tenant
          AND deleted_at IS NULL AND duplicate_of IS NULL
          AND classification <> 'restricted' AND embedding_fingerprint IS NULL
    """), {"id": doc_id, "tenant": tenant_id}).mappings().one_or_none()


def restore_original(
    session: Session, document: Mapping[str, Any], data: bytes, embedder: Embedder, settings: Settings,
    *, strategy: ChunkStrategy | None = None, max_chars: int = 800, overlap: int = 150,
) -> IngestResult:
    if sha256(data).hexdigest() != document["content_hash"]:
        raise ValueError(f"Original content hash mismatch for {document['id']}")
    return ingest_document(
        session, doc_id=document["id"], tenant_id=document["tenant_id"], title=document["title"],
        classification=Classification(document["classification"]), acl=current_acl(session, document["id"]),
        source_type=document["source_type"], data=data, embedder=embedder, settings=settings,
        meta=DocMeta(document["author"], document["updated_at"], document["family_id"], document["version"],
                     document["category"], document["source_ref"]),
        strategy=strategy, max_chars=max_chars, overlap=overlap,
    )


def reindex_archived_documents(
    session: Session, tenant_id: str, doc_ids: list[str], embedder: Embedder, settings: Settings,
) -> list[str]:
    """Restore promoted documents within the caller's locked tenant transaction."""
    if not embedder.is_private:
        return doc_ids
    remaining = []
    queue = deque(dict.fromkeys(doc_ids))
    seen = set()
    while queue:
        doc_id = queue.popleft()
        if doc_id in seen:
            continue
        seen.add(doc_id)
        document = pending_document(session, doc_id, tenant_id)
        if document is None:
            continue
        data = session.scalar(text("SELECT content FROM document_files WHERE document_id=:id"), {"id": doc_id})
        if data is None:
            remaining.append(doc_id)
            continue
        result = restore_original(session, document, data, embedder, settings)
        queue.extend(result.reindex_ids)
        if result.needs_reindex:
            remaining.append(doc_id)
    return remaining
