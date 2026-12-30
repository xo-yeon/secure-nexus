from __future__ import annotations

import argparse
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from securenexus.config import Settings
from securenexus.db import get_engine, session_scope


def link_identity(session: Session, settings: Settings, subject: str, user_id: str) -> None:
    linked = session.execute(text("""
        INSERT INTO identities (issuer, subject, user_id, binding_id)
        SELECT :issuer, :subject, id, :binding_id FROM users
        WHERE id = :user_id AND tenant_id = :tenant_id
        ON CONFLICT (issuer, subject) DO UPDATE SET user_id = EXCLUDED.user_id
        WHERE identities.user_id = EXCLUDED.user_id
        RETURNING 1
    """), {"issuer": settings.oidc_issuer, "subject": subject, "user_id": user_id,
           "tenant_id": settings.oidc_tenant_id, "binding_id": uuid4()}).scalar_one_or_none()
    if linked is None:
        raise ValueError("User is outside the configured tenant, does not exist, or identity already belongs to another user.")


def unlink_identity(session: Session, settings: Settings, subject: str) -> bool:
    return session.execute(text("""
        DELETE FROM identities i USING users u
        WHERE i.user_id = u.id AND u.tenant_id = :tenant_id AND i.issuer = :issuer AND i.subject = :subject
        RETURNING 1
    """), {"issuer": settings.oidc_issuer, "subject": subject,
           "tenant_id": settings.oidc_tenant_id}).scalar_one_or_none() is not None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage company sign-in links for existing SecureNexus users.")
    commands = parser.add_subparsers(dest="command", required=True)
    link = commands.add_parser("link")
    link.add_argument("--subject", required=True)
    link.add_argument("--user", required=True)
    unlink = commands.add_parser("unlink")
    unlink.add_argument("--subject", required=True)
    args = parser.parse_args(argv)
    cfg = Settings()
    if cfg.auth_mode != "oidc":
        parser.error("AUTH_MODE must be oidc")
    if not args.subject.strip() or len(args.subject) > 255:
        parser.error("Enter a valid subject from the company identity provider.")

    try:
        with session_scope(get_engine(cfg)) as session:
            if args.command == "link":
                link_identity(session, cfg, args.subject, args.user)
                print("Identity linked.")
            else:
                removed = unlink_identity(session, cfg, args.subject)
                print("Identity unlinked." if removed else "No matching identity link.")
    except ValueError as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
