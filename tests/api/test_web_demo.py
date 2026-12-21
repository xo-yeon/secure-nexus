import pytest

from scripts.web_test_api import demo_settings


@pytest.mark.parametrize("live", [False, True])
def test_synthetic_web_server_pins_model_and_disables_external_routes(monkeypatch, live):
    monkeypatch.delenv("WEB_LIVE_MODEL", raising=False)
    monkeypatch.setenv("DEMO_MODE", "fake" if live else "live")
    monkeypatch.setenv("EMBED_DIM", "256" if live else "1024")
    monkeypatch.setenv("EXTERNAL_LLM_ENABLED", "true")
    monkeypatch.setenv("ALLOW_EXTERNAL_SYNTHETIC_QUESTIONS", "true")
    monkeypatch.setenv("EXTERNAL_EMBEDDING_ENABLED", "true")
    monkeypatch.setenv("PRIVATE_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("PRIVATE_LLM_MODEL", "other")
    settings = demo_settings(live=live)
    assert settings.demo_mode == ("live" if live else "fake")
    assert settings.embed_dim == (1024 if live else 256)
    assert not settings.external_llm_enabled
    assert not settings.allow_external_synthetic_questions
    assert not settings.external_embedding_enabled
    assert settings.private_llm_base_url == "http://127.0.0.1:11434/v1"
    assert settings.private_llm_model == "qwen2.5:14b"


def test_synthetic_web_server_allows_only_the_compared_local_models(monkeypatch):
    monkeypatch.setenv("WEB_LIVE_MODEL", "gemma3:12b")
    settings = demo_settings(live=True)
    assert settings.private_llm_model == "gemma3:12b"
    assert settings.private_llm_base_url == "http://127.0.0.1:11434/v1"
    assert not settings.external_llm_enabled
    monkeypatch.setenv("WEB_LIVE_MODEL", "other")
    with pytest.raises(ValueError, match="WEB_LIVE_MODEL"):
        demo_settings(live=True)
    assert demo_settings(live=False).demo_mode == "fake"
