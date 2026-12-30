"""Initialize or reset only the local Acme Games portal demo database."""
from __future__ import annotations

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import make_url, text

from datasets.synthetic.generate import generate
from scripts.load_dataset import load_dataset
from securenexus.config import Settings
from securenexus.db import create_db_engine, init_schema, session_scope
from securenexus.embeddings.base import HashEmbedder
from securenexus.identity.link import link_identity

DEMO_TENANTS = ("acme_games", "helix_bio")
DEMO_LINKS = {
    "8418b0b7-ba21-49d7-91d2-f23c4891cb01": "u_admin1",
    "8418b0b7-ba21-49d7-91d2-f23c4891cb02": "u_dev1",
    "8418b0b7-ba21-49d7-91d2-f23c4891cb03": "u_hr1",
}


def validate_demo_target(settings: Settings) -> None:
    url = make_url(settings.database_url)
    if (
        url.database != "nexus_embed_demo" or url.host not in {"db", "localhost", "127.0.0.1", "::1"}
        or settings.auth_mode != "oidc" or settings.demo_mode != "fake"
        or settings.oidc_tenant_id != "acme_games"
        or settings.oidc_issuer != "http://localhost:8180/realms/acme-games"
    ):
        raise ValueError("Use deploy/module/compose.demo.yaml and the local nexus_embed_demo database.")


def seed_demo(settings: Settings, *, reset: bool = False) -> None:
    validate_demo_target(settings)
    embedder = HashEmbedder(settings.embed_dim)
    engine = create_db_engine(settings.database_url)
    try:
        init_schema(engine, settings.embed_dim, settings=settings, embedder=embedder)
        with session_scope(engine) as session:
            session.execute(text("LOCK TABLE tenants IN SHARE ROW EXCLUSIVE MODE"))
            existing = set(session.scalars(text("SELECT id FROM tenants")))
            if existing - set(DEMO_TENANTS):
                raise ValueError("Unrecognized tenant data in the demo database.")
            if existing and not reset:
                print("Demo data already loaded.")
                return
            if reset:
                params = {"ids": list(DEMO_TENANTS)}
                session.execute(text("DELETE FROM audit_events WHERE tenant_id=ANY(:ids)"), params)
                session.execute(text("DELETE FROM usage_events WHERE tenant_id=ANY(:ids)"), params)
                session.execute(text("DELETE FROM tenants WHERE id=ANY(:ids)"), params)
            with TemporaryDirectory() as temp:
                directory = Path(temp)
                generate(directory)
                result = load_dataset(session, directory, embedder, settings, archive_originals=True)
            for subject, user in DEMO_LINKS.items():
                link_identity(session, settings, subject, user)
        print(f"Loaded {result['documents']} synthetic documents, {result['chunks_written']} chunks and {len(DEMO_LINKS)} identity links.")
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", action="store_true", help="Remove uploaded sample documents and reload the demo seed.")
    args = parser.parse_args(argv)
    try:
        seed_demo(Settings(), reset=args.reset)
    except ValueError as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
