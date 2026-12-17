from __future__ import annotations

import argparse
from datetime import datetime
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
from securenexus.ingestion.pipeline import DocMeta, ingest_document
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
    total_chunks = 0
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

    session.flush()
    return {"documents": len(docs), "chunks_written": total_chunks}


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load SecureNexus synthetic dataset into PostgreSQL")
    parser.add_argument("--data", type=Path, default=Path("datasets/out"))
    parser.add_argument("--embedder", choices=("hash", "bge-m3"), default="hash")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--chunk-strategy", choices=STRATEGIES, help="Override category defaults")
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
            stats = load_dataset(session, args.data, embedder, cfg, strategy=args.chunk_strategy)
        print(f"Loaded dataset from {args.data} (embedder={embedder.name}): {stats}")
    finally:
        eng.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
