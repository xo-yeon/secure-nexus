from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

FORBIDDEN_AUDIT_KEYS: frozenset[str] = frozenset(
    {
        "query",
        "text",
        "content",
        "prompt",
        "answer",
        "question",
        "snippet",
        "token",
        "secret",
        "api_key",
        "password",
        "authorization",
        "raw",
        "error",
        "exception",
        "traceback",
        "response",
    }
)

# Schema spec per action:
#   "str" | "int" | "bool" | "list[str]" | "dict[str,int]"
AUDIT_META_ALLOWLIST: dict[str, dict[str, str]] = {
    "chat": {
        "run_id": "str",
        "route": "str",
        "status": "str",
        "hit_count": "int",
        "citation_count": "int",
        "reason_code": "str",
    },
    "search": {
        "k": "int",
        "hit_count": "int",
        "legs": "list[str]",
    },
    "reauth_drop": {
        "dropped_count": "int",
    },
    "ingest": {
        "pii_counts": "dict[str,int]",
        "effective_classification": "str",
        "chunks": "int",
        "needs_reindex": "bool",
    },
    "acl_update": {
        "entry_count": "int",
    },
    "delete": {
        "deleted_chunks": "int",
    },
    "routing_denied": {
        "classification": "str",
        "reason_code": "str",
        "run_id": "str",
    },
    "auth": {
        "reason_code": "str",
    },
}


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _validate_value(key: str, value: Any, schema_type: str) -> None:
    if schema_type == "str":
        if not isinstance(value, str):
            raise ValueError(f"Audit meta field {key!r} must be str")
        return
    if schema_type == "int":
        if not _is_strict_int(value):
            raise ValueError(f"Audit meta field {key!r} must be int")
        return
    if schema_type == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"Audit meta field {key!r} must be bool")
        return
    if schema_type == "list[str]":
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            raise ValueError(f"Audit meta field {key!r} must be list[str]")
        return
    if schema_type == "dict[str,int]":
        if not isinstance(value, dict):
            raise ValueError(f"Audit meta field {key!r} must be dict[str, int]")
        for sub_k, sub_v in value.items():
            if not isinstance(sub_k, str) or sub_k.lower() in FORBIDDEN_AUDIT_KEYS:
                raise ValueError(f"Forbidden or invalid nested audit key: {sub_k!r}")
            if not _is_strict_int(sub_v):
                raise ValueError(f"Nested audit field {key}.{sub_k} must be int")
        return
    raise ValueError(f"Unsupported audit meta schema type: {schema_type!r}")


def validate_audit_meta(action: str, meta: dict[str, Any] | None) -> dict[str, Any]:
    if action not in AUDIT_META_ALLOWLIST:
        raise ValueError(f"Unsupported audit action: {action!r}")

    if meta is None:
        return {}
    if not isinstance(meta, dict):
        raise ValueError("Audit meta must be a dict")

    allowed_fields = AUDIT_META_ALLOWLIST[action]
    clean: dict[str, Any] = {}
    for key, value in meta.items():
        if not isinstance(key, str):
            raise ValueError("Audit meta keys must be strings")
        if key.lower() in FORBIDDEN_AUDIT_KEYS:
            raise ValueError(f"Forbidden audit meta key: {key!r}")
        if key not in allowed_fields:
            raise ValueError(f"Audit meta key {key!r} is not allowed for action {action!r}")
        _validate_value(key, value, allowed_fields[key])
        clean[key] = value
    return clean


def record_audit(
    session: Session | None,
    *,
    tenant_id: str,
    actor_id: str,
    action: str,
    decision: str,
    reason_code: str,
    document_ids: list[str],
    meta: dict[str, Any] | None = None,
) -> None:
    clean_meta = validate_audit_meta(action, meta)
    if session is None:
        raise ValueError("Database session is required to persist audit event")

    session.execute(
        text(
            """
            INSERT INTO audit_events (
                tenant_id, actor_id, action, decision, reason_code, document_ids, meta
            ) VALUES (
                :tenant_id, :actor_id, :action, :decision, :reason_code,
                :document_ids, CAST(:meta AS jsonb)
            )
            """
        ),
        {
            "tenant_id": tenant_id,
            "actor_id": actor_id,
            "action": action,
            "decision": decision,
            "reason_code": reason_code,
            "document_ids": list(document_ids),
            "meta": json.dumps(clean_meta, sort_keys=True),
        },
    )


def record_usage(
    session: Session,
    *,
    tenant_id: str,
    run_id: str,
    model: str,
    route: str,
    input_tokens: int,
    output_tokens: int,
    latency_ms: float,
) -> None:
    session.execute(
        text(
            """
            INSERT INTO usage_events (
                tenant_id, run_id, model, route, input_tokens, output_tokens, latency_ms
            ) VALUES (
                :tenant_id, :run_id, :model, :route, :input_tokens, :output_tokens, :latency_ms
            )
            """
        ),
        {
            "tenant_id": tenant_id,
            "run_id": run_id,
            "model": model,
            "route": route,
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
            "latency_ms": float(latency_ms),
        },
    )
