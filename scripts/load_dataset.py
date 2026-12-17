from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from securenexus.audit.log import record_audit
from securenexus.config import Settings, expected_embed_dim
from securenexus.db import create_db_engine, session_scope, validate_embed_dimensions
from securenexus.embeddings.base import BgeM3Embedder, Embedder, HashEmbedder
from securenexus.ingestion.chunker import STRATEGIES, ChunkStrategy
from securenexus.ingestion.pipeline import DocMeta, current_acl, ingest_document
from securenexus.policy.access import AclEntry
from securenexus.policy.classification import Classification


def load_org(session: Session, out_dir: Path) -> dict[str, Any]:
    org = json.loads((Path(out_dir) / "org.json").read_text(encoding="utf-8"))
    for tenant_id in org["tenants"]:
        session.execute(
            text("INSERT INTO tenants (id) VALUES (:id) ON CONFLICT DO NOTHING"),
            {"id": tenant_id},
        )
    for user in org["users"]:
        session.execute(
            text(
                "INSERT INTO users (id, tenant_id) VALUES (:id, :tenant_id) "
                "ON CONFLICT DO NOTHING"
            ),
            user,
        )
    for group in org["groups"]:
        session.execute(
            text(
                "INSERT INTO groups (id, tenant_id) VALUES (:id, :tenant_id) "
                "ON CONFLICT DO NOTHING"
            ),
            group,
        )
    for m in org["memberships"]:
        session.execute(
            text(
                "INSERT INTO memberships (user_id, group_id) VALUES (:user_id, :group_id) "
                "ON CONFLICT DO NOTHING"
            ),
            m,
        )
    for r in org["roles"]:
        session.execute(
            text(
                "INSERT INTO roles (user_id, tenant_id, role) "
                "VALUES (:user_id, :tenant_id, :role) ON CONFLICT DO NOTHING"
            ),
            r,
        )
    session.flush()
    return org


def _lock_source_tenants(session: Session, sources: list[dict]) -> None:
    # Acquire all affected locks in the same order across batch jobs.
    session.execute(text("""
        SELECT id FROM tenants WHERE id=ANY(:tenants) ORDER BY id FOR NO KEY UPDATE
    """), {"tenants": sorted({s["tenant_id"] for s in sources})}).all()


def load_dataset(
    session: Session,
    out_dir: Path,
    embedder: Embedder,
    settings: Settings,
    *,
    strategy: ChunkStrategy | None = None,
    max_chars: int = 800,
    overlap: int = 150,
) -> dict[str, int]:
    out_dir = Path(out_dir)
    validate_embed_dimensions(
        session,
        settings=settings,
        embedder=embedder,
        require_db_initialized=True,
    )
    load_org(session, out_dir)

    docs = json.loads((out_dir / "documents.json").read_text(encoding="utf-8"))
    _lock_source_tenants(session, docs)
    total_chunks = 0
    promoted = set()
    for d in docs:
        raw = (out_dir / d["file"]).read_bytes()
        acl = [
            AclEntry(e["principal_type"], e["principal_id"], e["effect"])
            for e in d["acl"]
        ]
        meta_raw = d["meta"]
        meta = DocMeta(
            author=meta_raw["author"],
            updated_at=datetime.fromisoformat(meta_raw["updated_at"]),
            family_id=meta_raw["family_id"],
            version=int(meta_raw["version"]),
            category=meta_raw.get("category", "general"),
            source_ref=meta_raw.get("source_ref"),
        )
        res = ingest_document(
            session,
            doc_id=d["id"],
            tenant_id=d["tenant_id"],
            title=d["title"],
            classification=Classification(d["classification"]),
            acl=acl,
            source_type=d["source_type"],
            data=raw,
            meta=meta,
            embedder=embedder,
            settings=settings,
            strategy=strategy,
            max_chars=max_chars,
            overlap=overlap,
            audit_hook=lambda **kw: record_audit(
                session,
                tenant_id=d["tenant_id"],
                actor_id="loader",
                action=kw["action"],
                decision="upgrade",
                reason_code=kw["reason_code"],
                document_ids=[d["id"]],
                meta=kw["meta"],
            ),
        )
        total_chunks += res.chunks
        promoted.update(res.reindex_ids)

    # A later change to the representative can invalidate an earlier copy's
    # no-op in this same batch. Retry only promoted sources still awaiting work.
    if promoted and embedder.is_private:
        retry = [d for d in docs if d["id"] in promoted]
        total_chunks += _restore_sources(
            session, out_dir, retry, embedder, settings, strategy, max_chars, overlap,
        )["chunks_written"]
    session.flush()
    return {"documents": len(docs), "chunks_written": total_chunks}


def reindex_pending(
    session: Session, out_dir: Path, embedder: Embedder, settings: Settings,
    *, strategy: ChunkStrategy | None = None,
) -> dict[str, int]:
    """Restore only active, unindexed roots from matching originals, using live permissions."""
    if not embedder.is_private:
        raise ValueError("Pending documents require a private embedder")
    sources = json.loads((out_dir / "documents.json").read_text(encoding="utf-8"))
    _lock_source_tenants(session, sources)
    return _restore_sources(session, out_dir, sources, embedder, settings, strategy, 800, 150)


def _restore_sources(
    session: Session, out_dir: Path, sources: list[dict], embedder: Embedder,
    settings: Settings, strategy: ChunkStrategy | None, max_chars: int, overlap: int,
) -> dict[str, int]:
    restored = chunks = 0
    for source in sources:
        tenant = source["tenant_id"]
        doc_id = source["id"]
        row = session.execute(text("""
            SELECT * FROM documents WHERE id=:id AND tenant_id=:tenant
              AND deleted_at IS NULL AND duplicate_of IS NULL
              AND classification <> 'restricted' AND embedding_fingerprint IS NULL
        """), {"id": doc_id, "tenant": tenant}).mappings().one_or_none()
        if row is None:
            continue
        data = (out_dir / source["file"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != row["content_hash"]:
            raise ValueError(f"Original content hash mismatch for {doc_id}")
        result = ingest_document(
            session, doc_id=doc_id, tenant_id=tenant, title=row["title"],
            classification=Classification(row["classification"]), acl=current_acl(session, doc_id),
            source_type=row["source_type"], data=data, embedder=embedder, settings=settings,
            meta=DocMeta(row["author"], row["updated_at"], row["family_id"], row["version"],
                         row["category"], row["source_ref"]),
            strategy=strategy, max_chars=max_chars, overlap=overlap,
        )
        restored += 1
        chunks += result.chunks
    return {"documents": restored, "chunks_written": chunks}


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load SecureNexus synthetic dataset into PostgreSQL")
    parser.add_argument("--data", type=Path, default=Path("datasets/out"))
    parser.add_argument("--embedder", choices=("hash", "bge-m3"), default="hash")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--chunk-strategy", choices=STRATEGIES, help="Override category defaults")
    parser.add_argument("--reindex-pending", action="store_true",
                        help="Only restore pending originals, preserving DB ACLs and deletions")
    args = parser.parse_args(argv)

    base = Settings()
    mode = "fake" if args.embedder == "hash" else "live"
    dim = expected_embed_dim(mode)
    cfg = base.model_copy(
        update={
            "demo_mode": mode,
            "embed_dim": dim,
            "database_url": args.database_url or base.database_url,
        }
    )
    embedder: Embedder = HashEmbedder(256) if args.embedder == "hash" else BgeM3Embedder()

    eng = create_db_engine(cfg.database_url)
    try:
        with session_scope(eng) as session:
            load = reindex_pending if args.reindex_pending else load_dataset
            stats = load(session, args.data, embedder, cfg, strategy=args.chunk_strategy)
        print(f"Loaded dataset from {args.data} (embedder={embedder.name}): {stats}")
    finally:
        eng.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
