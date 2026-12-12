from __future__ import annotations

from dataclasses import dataclass
import time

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
    payload = {
        "sub": user_id,
        "tenant": tenant_id,
        "exp": int(time.time()) + ttl_s,
    }
    return jwt.encode(payload, secret, algorithm=JWT_ALGORITHM)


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

    exists = session.execute(
        text("SELECT 1 FROM users WHERE id = :user_id AND tenant_id = :tenant_id"),
        {"user_id": user_id, "tenant_id": tenant_id},
    ).scalar_one_or_none()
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
