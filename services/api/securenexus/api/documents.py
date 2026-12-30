from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import PurePosixPath
import re
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from securenexus.audit.log import record_audit
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.embeddings.base import Embedder
from securenexus.identity.auth import Principal
from securenexus.ingestion.archive import store_original
from securenexus.ingestion.parsers import SourceType, UploadParseError
from securenexus.ingestion.pipeline import DocMeta, PolicyViolation, ingest_document
from securenexus.policy.access import AclEntry
from securenexus.policy.classification import Classification

FILE_LIMIT = 10 * 1024 * 1024
REQUEST_LIMIT = FILE_LIMIT + 64 * 1024
FILE_TYPES: dict[str, SourceType] = {".md": "md", ".markdown": "md", ".pdf": "pdf", ".docx": "docx"}
CONTROL = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True)
class Upload:
    filename: str
    title: str
    classification: Classification
    source_type: SourceType
    groups: list[str]
    data: bytes


class UploadTooLarge(MultiPartException):
    pass


def require_doc_admin(principal: Principal) -> Principal:
    if "doc_admin" not in principal.roles:
        raise HTTPException(403, "forbidden")
    return principal


def group_allow_rules(session: Session, tenant_id: str, groups: list[str]) -> list[AclEntry]:
    selected = set(groups)
    if not selected or "" in selected:
        raise HTTPException(422, "groups_required")
    if any(CONTROL.search(group) or len(group) > 255 for group in selected):
        raise HTTPException(422, "unknown_group")
    valid = set(session.scalars(text("SELECT id FROM groups WHERE tenant_id=:tenant AND id=ANY(:groups)"),
                                {"tenant": tenant_id, "groups": sorted(selected)}))
    if valid != selected:
        raise HTTPException(422, "unknown_group")
    return [AclEntry("group", group, "allow") for group in sorted(valid)]


async def _read_upload(request: Request) -> Upload:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise HTTPException(415, "multipart_required")
    length = request.headers.get("content-length", "")
    if length.isdigit() and (len(length) > 12 or int(length) > REQUEST_LIMIT):
        raise HTTPException(413, "file_too_large")

    async def bounded_stream():
        total = 0
        async for part in request.stream():
            total += len(part)
            if total > REQUEST_LIMIT:
                raise UploadTooLarge("file_too_large")
            yield part

    try:
        form = await MultiPartParser(request.headers, bounded_stream(), max_files=1,
                                     max_fields=128, max_part_size=16 * 1024).parse()
    except UploadTooLarge:
        raise HTTPException(413, "file_too_large") from None
    except MultiPartException:
        raise HTTPException(422, "invalid_upload") from None

    try:
        file = form.get("file")
        if not isinstance(file, UploadFile) or not file.filename or CONTROL.search(file.filename):
            raise HTTPException(422, "invalid_upload")
        filename = PurePosixPath(file.filename.replace("\\", "/")).name
        source_type = FILE_TYPES.get(PurePosixPath(filename).suffix.lower())
        if not source_type or len(filename) > 255:
            raise HTTPException(422, "unsupported_file_type")
        title = str(form.get("title", "")).strip() or PurePosixPath(filename).stem
        if len(title) > 200 or CONTROL.search(title):
            raise HTTPException(422, "invalid_title")
        try:
            classification = Classification(form.get("classification"))
        except ValueError:
            raise HTTPException(422, "invalid_classification") from None
        groups = form.getlist("groups")
        if any(not isinstance(group, str) or CONTROL.search(group) or len(group) > 255 for group in groups):
            raise HTTPException(422, "unknown_group")
        if file.size is not None and file.size > FILE_LIMIT:
            raise HTTPException(413, "file_too_large")
        data = await file.read(FILE_LIMIT + 1)
        if len(data) > FILE_LIMIT:
            raise HTTPException(413, "file_too_large")
        return Upload(filename, title, classification, source_type, groups, data)
    finally:
        await form.close()


def documents_router(
    cfg: Settings, engine: Engine, embedder: Embedder,
    get_token: Callable[..., str], authenticate: Callable[[Session, str], Principal],
) -> APIRouter:
    router = APIRouter(prefix="/v1/admin")

    @router.get("/groups")
    def groups(token: str = Depends(get_token)) -> dict:
        with session_scope(engine) as session:
            principal = require_doc_admin(authenticate(session, token))
            ids = session.scalars(text("SELECT id FROM groups WHERE tenant_id=:id ORDER BY id"), {"id": principal.tenant_id})
            return {"groups": list(ids)}

    @router.get("/documents")
    def documents(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=2_147_483_647),
                  token: str = Depends(get_token)) -> dict:
        with session_scope(engine) as session:
            principal = require_doc_admin(authenticate(session, token))
            rows = session.execute(text("""
                SELECT d.id AS document_id, d.title, d.classification, f.document_id IS NOT NULL AS has_original,
                    ARRAY(SELECT a.principal_id FROM document_acl a WHERE a.document_id=d.id
                          AND a.principal_type='group' AND a.effect='allow' ORDER BY a.principal_id) AS groups,
                    CASE WHEN d.classification='restricted' THEN 'excluded'
                         WHEN d.duplicate_of IS NOT NULL THEN 'duplicate'
                         WHEN EXISTS (SELECT FROM chunks c WHERE c.document_id=d.id) THEN 'indexed'
                         ELSE 'needs_reindex' END AS status
                FROM documents d LEFT JOIN document_files f ON f.document_id=d.id
                WHERE d.tenant_id=:tenant AND d.deleted_at IS NULL
                ORDER BY d.updated_at DESC NULLS LAST, d.title, d.id LIMIT :limit OFFSET :offset
            """), {"tenant": principal.tenant_id, "limit": limit + 1, "offset": offset}).mappings().all()
            return {"documents": [dict(row) for row in rows[:limit]],
                    "next_offset": offset + limit if len(rows) > limit else None}

    def check_admin(token: str) -> None:
        with session_scope(engine) as session:
            require_doc_admin(authenticate(session, token))

    def store_upload(token: str, upload: Upload) -> dict:
        doc_id = "doc_" + uuid4().hex
        try:
            with session_scope(engine) as session:
                principal = require_doc_admin(authenticate(session, token))
                acl = group_allow_rules(session, principal.tenant_id, upload.groups)
                result = ingest_document(
                    session, doc_id=doc_id, tenant_id=principal.tenant_id, title=upload.title,
                    classification=upload.classification, acl=acl, source_type=upload.source_type,
                    data=upload.data, meta=DocMeta(principal.user_id, datetime.now(timezone.utc), doc_id, 1),
                    embedder=embedder, settings=cfg, validate_upload=True,
                )
                store_original(session, doc_id, upload.filename, upload.data)
                record_audit(session, tenant_id=principal.tenant_id, actor_id=principal.user_id, action="ingest",
                             decision="ok", reason_code="uploaded", document_ids=[doc_id], meta={
                                 "effective_classification": result.effective_classification.value,
                                 "pii_counts": result.pii_counts, "chunks": result.chunks,
                             })
        except UploadParseError as exc:
            raise HTTPException(422, str(exc)) from None
        except PolicyViolation:
            raise HTTPException(422, "ingest_policy_denied") from None
        except SQLAlchemyError:
            raise HTTPException(503, "storage_unavailable") from None

        if result.effective_classification is Classification.RESTRICTED:
            status = "excluded"
        elif result.duplicate_of:
            status = "duplicate"
        else:
            status = "indexed"
        return {"document_id": doc_id, "classification": result.effective_classification,
                "classification_upgraded": result.effective_classification != upload.classification,
                "status": status}

    @router.post("/documents", status_code=201)
    async def upload(request: Request, token: str = Depends(get_token)) -> dict:
        await run_in_threadpool(check_admin, token)
        submission = await _read_upload(request)
        return await run_in_threadpool(store_upload, token, submission)

    return router
