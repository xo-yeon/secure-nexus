from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

FAKE_EMBED_DIM = 256
LIVE_EMBED_DIM = 1024


def expected_embed_dim(demo_mode: Literal["fake", "live"]) -> int:
    """Return the canonical embedding dimension for the selected demo mode."""
    return FAKE_EMBED_DIM if demo_mode == "fake" else LIVE_EMBED_DIM


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://nexus:nexus@localhost:5433/nexus"
    jwt_secret: str = "dev-insecure-jwt-secret-change-me"
    embed_dim: int = Field(default=FAKE_EMBED_DIM, gt=0)
    external_llm_enabled: bool = False
    allow_external_synthetic_questions: bool = False
    private_llm_available: bool = True
    external_embedding_enabled: bool = False
    private_llm_base_url: str = "http://localhost:11434/v1"
    private_llm_model: str = ""
    external_llm_provider: Literal["anthropic", "openai_compatible"] = "anthropic"
    external_llm_base_url: str = ""
    external_llm_model: str = "claude-sonnet-5-5"
    anthropic_api_key_env: str = "ANTHROPIC_API_KEY"
    demo_mode: Literal["fake", "live"] = "fake"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
