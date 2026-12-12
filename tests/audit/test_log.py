from __future__ import annotations

import pytest
from sqlalchemy import text

from securenexus.audit.log import record_audit, record_usage


@pytest.mark.parametrize(
    "bad_meta",
    [
        {"query": "연봉"},
        {"text": "본문"},
        {"content": "내용"},
        {"prompt": "지시"},
        {"answer": "답변"},
        {"token": "eyJhbGciOi..."},
        {"api_key": "sk-secret"},
        {"error": "raw stacktrace"},
    ],
)
def test_audit_rejects_raw_text_and_secrets(bad_meta: dict) -> None:
    with pytest.raises(ValueError):
        record_audit(
            None,
            tenant_id="acme_games",
            actor_id="u_dev1",
            action="chat",
            decision="allow",
            reason_code="ok",
            document_ids=[],
            meta=bad_meta,
        )


def test_audit_enforces_event_allowlist_and_nested_types() -> None:
    # Unknown action
    with pytest.raises(ValueError):
        record_audit(
            None,
            tenant_id="t",
            actor_id="u",
            action="unknown_action",
            decision="allow",
            reason_code="ok",
            document_ids=[],
            meta={},
        )

    # Disallowed field for action
    with pytest.raises(ValueError):
        record_audit(
            None,
            tenant_id="t",
            actor_id="u",
            action="chat",
            decision="allow",
            reason_code="ok",
            document_ids=[],
            meta={"unexpected_key": 1},
        )

    # Wrong scalar type (bool is not allowed where int is required)
    with pytest.raises(ValueError):
        record_audit(
            None,
            tenant_id="t",
            actor_id="u",
            action="chat",
            decision="allow",
            reason_code="ok",
            document_ids=[],
            meta={"hit_count": True},
        )

    # Wrong nested dict value type (pii_counts must map str -> int, never raw value str)
    with pytest.raises(ValueError):
        record_audit(
            None,
            tenant_id="t",
            actor_id="u",
            action="ingest",
            decision="upgrade",
            reason_code="pii_upgrade",
            document_ids=["d1"],
            meta={"pii_counts": {"phone": "010-1234-5678"}},
        )

    # Wrong nested list item type
    with pytest.raises(ValueError):
        record_audit(
            None,
            tenant_id="t",
            actor_id="u",
            action="search",
            decision="ok",
            reason_code="ok",
            document_ids=[],
            meta={"legs": [123]},
        )


@pytest.mark.db
def test_audit_and_usage_record_in_db(db, seeded_org) -> None:
    record_audit(
        db,
        tenant_id="acme_games",
        actor_id="u_dev1",
        action="ingest",
        decision="upgrade",
        reason_code="pii_upgrade",
        document_ids=["d1"],
        meta={"pii_counts": {"phone": 1}, "effective_classification": "confidential"},
    )
    record_usage(
        db,
        tenant_id="acme_games",
        run_id="run-1",
        model="fake-private",
        route="private",
        input_tokens=42,
        output_tokens=15,
        latency_ms=12.5,
    )
    db.flush()

    audit_row = (
        db.execute(
            text(
                "SELECT action, decision, reason_code, document_ids, meta "
                "FROM audit_events WHERE tenant_id = 'acme_games' ORDER BY id DESC LIMIT 1"
            )
        )
        .mappings()
        .one()
    )
    assert audit_row["action"] == "ingest"
    assert audit_row["reason_code"] == "pii_upgrade"
    assert audit_row["document_ids"] == ["d1"]
    assert audit_row["meta"] == {
        "pii_counts": {"phone": 1},
        "effective_classification": "confidential",
    }

    usage_row = (
        db.execute(
            text(
                "SELECT run_id, model, route, input_tokens, output_tokens, latency_ms "
                "FROM usage_events WHERE run_id = 'run-1'"
            )
        )
        .mappings()
        .one()
    )
    assert usage_row["model"] == "fake-private"
    assert usage_row["route"] == "private"
    assert usage_row["input_tokens"] == 42
    assert usage_row["output_tokens"] == 15
