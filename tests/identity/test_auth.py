from __future__ import annotations

import time

import jwt
import pytest
from sqlalchemy import text

from securenexus.identity.auth import AuthError, issue_dev_token, resolve_principal


@pytest.mark.db
def test_groups_come_from_db_not_token(db, seeded_org, settings) -> None:
    tok = jwt.encode(
        {
            "sub": "u_dev1",
            "tenant": "acme_games",
            "groups": ["hr"],
            "roles": ["doc_admin", "auditor"],
            "exp": int(time.time()) + 3600,
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    p = resolve_principal(db, tok, settings)
    assert p.user_id == "u_dev1"
    assert p.tenant_id == "acme_games"
    assert p.group_ids == frozenset({"dev"})
    assert p.roles == frozenset()


@pytest.mark.db
def test_roles_come_from_db_not_token(db, seeded_org, settings) -> None:
    tok = issue_dev_token("u_admin1", "acme_games", settings.jwt_secret)
    p = resolve_principal(db, tok, settings)
    assert p.group_ids == frozenset()
    assert p.roles == frozenset({"doc_admin"})


@pytest.mark.db
def test_membership_revocation_reflected_immediately_with_same_token(db, seeded_org, settings) -> None:
    tok = issue_dev_token("u_dev1", "acme_games", settings.jwt_secret)
    before = resolve_principal(db, tok, settings)
    assert before.group_ids == frozenset({"dev"})

    db.execute(text("DELETE FROM memberships WHERE user_id = 'u_dev1' AND group_id = 'dev'"))
    db.flush()

    after = resolve_principal(db, tok, settings)
    assert after.group_ids == frozenset()


@pytest.mark.db
def test_user_from_other_tenant_rejected(db, seeded_org, settings) -> None:
    with pytest.raises(AuthError):
        resolve_principal(
            db, issue_dev_token("u_dev1", "helix_bio", settings.jwt_secret), settings
        )


@pytest.mark.db
def test_unknown_user_rejected(db, seeded_org, settings) -> None:
    with pytest.raises(AuthError):
        resolve_principal(
            db, issue_dev_token("u_nonexistent", "acme_games", settings.jwt_secret), settings
        )


def test_bad_signature_rejected(settings) -> None:
    with pytest.raises(AuthError):
        resolve_principal(
            None,
            issue_dev_token("u", "t", "wrong-secret-key-at-least-32-bytes"),
            settings,
        )


def test_expired_token_rejected(settings) -> None:
    with pytest.raises(AuthError):
        resolve_principal(None, issue_dev_token("u", "t", settings.jwt_secret, ttl_s=-1), settings)


@pytest.mark.parametrize(
    "payload",
    [
        {"tenant": "acme_games", "exp": 9999999999},
        {"sub": "u_dev1", "exp": 9999999999},
        {"sub": "u_dev1", "tenant": "acme_games"},
        {"sub": "", "tenant": "acme_games", "exp": 9999999999},
        {"sub": "u_dev1", "tenant": "", "exp": 9999999999},
    ],
)
def test_missing_or_empty_required_claims_rejected(settings, payload: dict) -> None:
    tok = jwt.encode(payload, settings.jwt_secret, algorithm="HS256")
    with pytest.raises(AuthError):
        resolve_principal(None, tok, settings)


def test_malformed_or_unsigned_token_rejected(settings) -> None:
    with pytest.raises(AuthError):
        resolve_principal(None, "not-a-jwt", settings)

    unsigned = jwt.encode(
        {"sub": "u_dev1", "tenant": "acme_games", "exp": 9999999999},
        "",
        algorithm="none",
    )
    with pytest.raises(AuthError):
        resolve_principal(None, unsigned, settings)
