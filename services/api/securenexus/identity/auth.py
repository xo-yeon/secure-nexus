from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any
from uuid import UUID

import jwt
from sqlalchemy import text
from sqlalchemy.orm import Session

from securenexus.config import Settings

JWT_ALGORITHM = "HS256"


class AuthError(Exception):
    """Raised when JWT validation or server-side principal resolution fails."""


@dataclass(frozen=True)
class Principal:
    user_id: str
    tenant_id: str
    group_ids: frozenset[str]
    roles: frozenset[str]


def issue_dev_token(
    user_id: str,
    tenant_id: str,
    secret: str,
    ttl_s: int = 3600,
) -> str:
    return _issue_token(user_id, tenant_id, secret, ttl_s)


def _issue_token(user_id: str, tenant_id: str, secret: str, ttl_s: int, **claims: str) -> str:
    payload = {
        "sub": user_id,
        "tenant": tenant_id,
        "exp": int(time.time()) + ttl_s,
        **claims,
    }
    return jwt.encode(payload, secret, algorithm=JWT_ALGORITHM)


def issue_oidc_session(session: Session, subject: str, settings: Settings) -> tuple[str, str]:
    identity = session.execute(text("""
        SELECT i.binding_id, u.id
        FROM identities i JOIN users u ON u.id = i.user_id
        WHERE i.issuer = :issuer AND i.subject = :subject AND u.tenant_id = :tenant_id
    """), {"issuer": settings.oidc_issuer, "subject": subject, "tenant_id": settings.oidc_tenant_id}).one_or_none()
    if identity is None:
        raise AuthError("identity not linked")
    binding_id, user_id = identity
    token = _issue_token(user_id, settings.oidc_tenant_id, settings.jwt_secret, settings.session_ttl_s,
                         binding=str(binding_id))
    return token, user_id


def resolve_principal(
    session: Session | None,
    token: str,
    settings: Settings,
) -> Principal:
    if not token or not isinstance(token, str):
        raise AuthError("missing token")

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "tenant", "exp"]},
        )
    except jwt.PyJWTError as exc:
        raise AuthError("invalid or expired token") from exc

    user_id = payload.get("sub")
    tenant_id = payload.get("tenant")
    if (
        not isinstance(user_id, str)
        or not user_id.strip()
        or not isinstance(tenant_id, str)
        or not tenant_id.strip()
    ):
        raise AuthError("invalid token claims")

    if session is None:
        raise AuthError("database session required for principal resolution")

    params: dict[str, Any] = {"user_id": user_id, "tenant_id": tenant_id}
    query = "SELECT 1 FROM users WHERE id = :user_id AND tenant_id = :tenant_id"
    if settings.auth_mode == "oidc":
        binding = payload.get("binding")
        if tenant_id != settings.oidc_tenant_id or not isinstance(binding, str):
            raise AuthError("OIDC session required")
        try:
            binding_id = UUID(binding)
        except ValueError as exc:
            raise AuthError("invalid OIDC session binding") from exc
        query += """ AND EXISTS (
            SELECT 1 FROM identities
            WHERE user_id = :user_id AND issuer = :issuer AND binding_id = :binding_id
        )"""
        params.update(issuer=settings.oidc_issuer, binding_id=binding_id)
    elif "binding" in payload:
        raise AuthError("demo session required")
    exists = session.execute(text(query), params).scalar_one_or_none()
    if exists is None:
        raise AuthError("principal not found in tenant")

    group_rows = session.execute(
        text(
            """
            SELECT m.group_id
            FROM memberships m
            JOIN groups g
              ON g.id = m.group_id
             AND g.tenant_id = :tenant_id
            WHERE m.user_id = :user_id
            """
        ),
        {"user_id": user_id, "tenant_id": tenant_id},
    ).scalars()

    role_rows = session.execute(
        text(
            """
            SELECT role
            FROM roles
            WHERE user_id = :user_id
              AND tenant_id = :tenant_id
            """
        ),
        {"user_id": user_id, "tenant_id": tenant_id},
    ).scalars()

    return Principal(
        user_id=user_id,
        tenant_id=tenant_id,
        group_ids=frozenset(group_rows),
        roles=frozenset(role_rows),
    )
