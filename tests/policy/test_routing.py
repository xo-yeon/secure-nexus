from __future__ import annotations

import pytest

from securenexus.config import Settings
from securenexus.policy.classification import Classification
from securenexus.policy.routing import (
    ModelRoute,
    embedding_allowed,
    external_embedding_allowed,
    route_for,
)


@pytest.mark.parametrize(
    "c,ext,priv,expected",
    [
        ("internal", False, True, ModelRoute.PRIVATE),
        ("internal", True, True, ModelRoute.EXTERNAL),
        ("internal", True, False, ModelRoute.EXTERNAL),
        ("internal", False, False, ModelRoute.DENY),
        ("confidential", False, True, ModelRoute.PRIVATE),
        ("confidential", True, True, ModelRoute.PRIVATE),
        ("confidential", True, False, ModelRoute.DENY),
        ("confidential", False, False, ModelRoute.DENY),
        ("restricted", False, True, ModelRoute.DENY),
        ("restricted", True, True, ModelRoute.DENY),
        ("restricted", True, False, ModelRoute.DENY),
    ],
)
def test_route_for(c: str, ext: bool, priv: bool, expected: ModelRoute) -> None:
    s = Settings(
        database_url="x",
        jwt_secret="x",
        external_llm_enabled=ext,
        private_llm_available=priv,
    )
    assert route_for(Classification(c), s) is expected
    assert route_for(Classification(c), s) == expected.value


def test_embedding_allowed() -> None:
    assert embedding_allowed(Classification.INTERNAL) is True
    assert embedding_allowed(Classification.CONFIDENTIAL) is True
    assert embedding_allowed(Classification.RESTRICTED) is False


def test_external_embedding_allowed() -> None:
    s_on = Settings(database_url="x", jwt_secret="x", external_embedding_enabled=True)
    s_off = Settings(database_url="x", jwt_secret="x", external_embedding_enabled=False)

    assert external_embedding_allowed(Classification.INTERNAL, s_on) is True
    assert external_embedding_allowed(Classification.INTERNAL, s_off) is False
    assert external_embedding_allowed(Classification.CONFIDENTIAL, s_on) is False
    assert external_embedding_allowed(Classification.RESTRICTED, s_on) is False


def test_external_flags_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "EXTERNAL_LLM_ENABLED",
        "ALLOW_EXTERNAL_SYNTHETIC_QUESTIONS",
        "EXTERNAL_EMBEDDING_ENABLED",
    ):
        monkeypatch.delenv(key, raising=False)
    s = Settings(_env_file=None)
    assert s.external_llm_enabled is False
    assert s.allow_external_synthetic_questions is False
    assert s.external_embedding_enabled is False
    assert route_for(Classification.INTERNAL, s) is ModelRoute.PRIVATE
    assert route_for(Classification.CONFIDENTIAL, s) is ModelRoute.PRIVATE
    assert route_for(Classification.RESTRICTED, s) is ModelRoute.DENY
