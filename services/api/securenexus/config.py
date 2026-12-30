from __future__ import annotations

from functools import lru_cache
from ipaddress import IPv6Address
import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

FAKE_EMBED_DIM = 256
LIVE_EMBED_DIM = 1024
DEMO_JWT_SECRET = "dev-insecure-jwt-secret-change-me"
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


def validate_web_url(value: str, *, origin: bool = False) -> None:
    """Accept HTTPS and local HTTP. An origin can be used as a single CSP source."""
    if re.search(r"[\x00-\x20\x7f\s\\*'\"<>;,]", value):
        raise ValueError("invalid web URL")
    parts = urlsplit(value)
    host = parts.hostname
    port = parts.port
    if host and ":" in host:
        IPv6Address(host)
    if (
        not host or parts.username is not None or parts.fragment or "#" in value
        or "?" in value or port == 0
        or (":" not in host and not re.fullmatch(r"[a-z0-9.-]+", host))
        or (parts.scheme != "https" and not (parts.scheme == "http" and host in LOOPBACK_HOSTS))
        or (origin and (parts.path or parts.netloc != value.split("://", 1)[-1]))
    ):
        raise ValueError("use an HTTPS URL or a loopback HTTP URL without credentials, query or fragment")


def canonical_origin(value: str) -> str:
    validate_web_url(value, origin=True)
    parts = urlsplit(value)
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    default_port = 443 if parts.scheme == "https" else 80
    port = f":{parts.port}" if parts.port and parts.port != default_port else ""
    return f"{parts.scheme}://{host}{port}"


def expected_embed_dim(demo_mode: Literal["fake", "live"]) -> int:
    """Return the canonical embedding dimension for the selected demo mode."""
    return FAKE_EMBED_DIM if demo_mode == "fake" else LIVE_EMBED_DIM


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    database_url: str = "postgresql+psycopg://nexus:nexus@localhost:5433/nexus"
    jwt_secret: str = DEMO_JWT_SECRET
    auth_mode: Literal["demo", "oidc"] = "demo"
    oidc_issuer: str = ""
    oidc_discovery_url: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = ""
    oidc_tenant_id: str = ""
    public_url: str = ""
    embed_allowed_origins: str = ""
    module_web_dir: str = ""
    session_ttl_s: int = Field(default=1800, gt=0, le=1800)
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

    @model_validator(mode="after")
    def validate_oidc(self) -> Settings:
        if self.auth_mode == "demo":
            return self
        for field in ("oidc_issuer", "oidc_client_id", "oidc_client_secret", "oidc_tenant_id",
                      "public_url", "embed_allowed_origins"):
            if not getattr(self, field).strip():
                raise ValueError(f"{field.upper()} is required in OIDC mode")
        if self.jwt_secret == DEMO_JWT_SECRET or len(self.jwt_secret.strip().encode()) < 32:
            raise ValueError("JWT_SECRET must be a separate secret of at least 32 bytes in OIDC mode")
        for field in ("public_url", "oidc_issuer", "oidc_discovery_url"):
            value = getattr(self, field)
            if not value:
                continue
            try:
                validate_web_url(value, origin=field == "public_url")
                if field == "oidc_discovery_url" and self.oidc_issuer.startswith("https:") and not value.startswith("https:"):
                    raise ValueError("discovery for an HTTPS issuer requires HTTPS")
            except ValueError:
                raise ValueError(f"{field.upper()} must be a valid HTTPS URL or an allowed loopback HTTP URL") from None
        try:
            allowed = self.allowed_origins
        except ValueError:
            raise ValueError("EMBED_ALLOWED_ORIGINS must be a comma-separated list of exact web origins") from None
        if canonical_origin(self.public_url) in allowed:
            raise ValueError("Serve the portal on a different origin from PUBLIC_URL")
        return self

    @property
    def allowed_origins(self) -> tuple[str, ...]:
        if self.auth_mode == "demo":
            return ()
        return tuple(dict.fromkeys(canonical_origin(part.strip()) for part in self.embed_allowed_origins.split(",")))

    @property
    def oidc_redirect_uri(self) -> str:
        return f"{canonical_origin(self.public_url)}/callback.html"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
