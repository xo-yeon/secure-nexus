from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from securenexus.config import Settings
from securenexus.llm.gateway import (
    AnthropicClient,
    FakeLLM,
    Gateway,
    OpenAICompatibleClient,
    RoutingDenied,
    make_external_client,
)
from securenexus.policy.classification import Classification
from securenexus.retrieval.search import Hit


def _hit(classification: str) -> Hit:
    return Hit(
        chunk_id=f"c-{classification}",
        document_id=f"d-{classification}",
        title="t",
        location="s",
        text="body",
        classification=Classification(classification),
        version=1,
        updated_at=datetime(2026, 6, 1, tzinfo=timezone.utc),
        is_latest=True,
        score=1.0,
    )


class _FailingPrivateLLM:
    def __init__(self, exc: Exception) -> None:
        self.name = "failing-private"
        self.is_private = True
        self._exc = exc
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str):
        self.calls.append((system, user))
        raise self._exc


def test_mixed_context_uses_highest_classification() -> None:
    ext = FakeLLM(name="ext", is_private=False)
    priv = FakeLLM(name="priv", is_private=True)
    s = Settings(
        database_url="x",
        jwt_secret="x",
        external_llm_enabled=True,
        allow_external_synthetic_questions=True,
    )
    g = Gateway(priv, ext, s, usage_sink=lambda **k: None)
    g.complete([_hit("internal"), _hit("confidential")], "s", "u", tenant_id="t", run_id="r")
    assert ext.calls == []
    assert len(priv.calls) == 1


def test_internal_without_synthetic_question_approval_stays_private() -> None:
    ext = FakeLLM(name="ext", is_private=False)
    priv = FakeLLM(name="priv", is_private=True)
    s = Settings(
        database_url="x",
        jwt_secret="x",
        external_llm_enabled=True,
        allow_external_synthetic_questions=False,
        private_llm_available=True,
    )
    g = Gateway(priv, ext, s, usage_sink=lambda **k: None)
    g.complete([_hit("internal")], "s", "u", tenant_id="t", run_id="r")
    assert ext.calls == []
    assert len(priv.calls) == 1


def test_internal_without_question_approval_denies_when_private_unavailable() -> None:
    ext = FakeLLM(name="ext", is_private=False)
    s = Settings(
        database_url="x",
        jwt_secret="x",
        external_llm_enabled=True,
        allow_external_synthetic_questions=False,
        private_llm_available=False,
    )
    g = Gateway(None, ext, s, usage_sink=lambda **k: None)
    with pytest.raises(RoutingDenied):
        g.complete([_hit("internal")], "s", "u", tenant_id="t", run_id="r")
    assert ext.calls == []


def test_approved_synthetic_internal_calls_external_client() -> None:
    ext = FakeLLM(name="ext-claude", is_private=False, scripted=["answer"])
    priv = FakeLLM(name="priv", is_private=True)
    rec: list[dict] = []
    s = Settings(
        database_url="x",
        jwt_secret="x",
        external_llm_enabled=True,
        allow_external_synthetic_questions=True,
    )
    g = Gateway(priv, ext, s, usage_sink=lambda **k: rec.append(k))
    res = g.complete([_hit("internal")], "sys", "usr", tenant_id="t", run_id="r1")
    assert res.text == "answer"
    assert len(ext.calls) == 1
    assert priv.calls == []
    assert rec[0]["route"] == "external"


def test_no_external_fallback_when_private_missing() -> None:
    ext = FakeLLM(name="ext", is_private=False)
    s = Settings(
        database_url="x",
        jwt_secret="x",
        external_llm_enabled=True,
        allow_external_synthetic_questions=True,
        private_llm_available=False,
    )
    g = Gateway(None, ext, s, usage_sink=lambda **k: None)
    with pytest.raises(RoutingDenied):
        g.complete([_hit("confidential")], "s", "u", tenant_id="t", run_id="r")
    assert ext.calls == []


@pytest.mark.parametrize(
    "exc,expected_reason",
    [
        (httpx.ConnectError("secret internal url http://10.0.0.1"), "private_connection_error"),
        (httpx.ReadTimeout("timed out with prompt fragment"), "private_timeout"),
    ],
)
def test_private_errors_and_timeouts_never_fallback_and_redact_audit(
    exc: Exception, expected_reason: str
) -> None:
    ext = FakeLLM(name="ext", is_private=False)
    failing_priv = _FailingPrivateLLM(exc)
    audits: list[dict] = []
    s = Settings(
        database_url="x",
        jwt_secret="x",
        external_llm_enabled=True,
        allow_external_synthetic_questions=True,
        private_llm_available=True,
    )
    g = Gateway(
        failing_priv,
        ext,
        s,
        usage_sink=lambda **k: None,
        audit_sink=lambda **k: audits.append(k),
    )
    with pytest.raises(RoutingDenied) as exc_info:
        g.complete([_hit("confidential")], "s", "u", tenant_id="t", run_id="r")

    assert ext.calls == []
    assert len(failing_priv.calls) == 1
    assert exc_info.value.reason_code == expected_reason
    assert len(audits) == 1
    assert audits[0]["reason_code"] == expected_reason
    assert "secret internal url" not in repr(audits)
    assert "prompt fragment" not in repr(audits)


def test_restricted_context_is_always_denied() -> None:
    ext = FakeLLM(name="ext", is_private=False)
    priv = FakeLLM(name="priv", is_private=True)
    s = Settings(
        database_url="x",
        jwt_secret="x",
        external_llm_enabled=True,
        allow_external_synthetic_questions=True,
        private_llm_available=True,
    )
    g = Gateway(priv, ext, s, usage_sink=lambda **k: None)
    with pytest.raises(RoutingDenied):
        g.complete([_hit("restricted")], "s", "u", tenant_id="t", run_id="r")
    assert ext.calls == [] and priv.calls == []


def test_usage_recorded_without_text() -> None:
    rec: list[dict] = []
    s = Settings(database_url="x", jwt_secret="x")
    Gateway(FakeLLM(scripted=["ok"]), None, s, usage_sink=lambda **k: rec.append(k)).complete(
        [_hit("internal")], "s", "u", tenant_id="t", run_id="r"
    )
    assert set(rec[0]) == {
        "tenant_id",
        "run_id",
        "model",
        "route",
        "input_tokens",
        "output_tokens",
        "latency_ms",
    }


def test_make_external_client_modes() -> None:
    assert make_external_client(Settings(database_url="x", jwt_secret="x")) is None
    ant = make_external_client(
        Settings(
            database_url="x",
            jwt_secret="x",
            external_llm_enabled=True,
            external_llm_provider="anthropic",
        )
    )
    assert isinstance(ant, AnthropicClient) and ant.is_private is False

    oai = make_external_client(
        Settings(
            database_url="x",
            jwt_secret="x",
            external_llm_enabled=True,
            external_llm_provider="openai_compatible",
            external_llm_base_url="https://api.example.com/v1",
            external_llm_model="ext-model",
        )
    )
    assert isinstance(oai, OpenAICompatibleClient) and oai.is_private is False
