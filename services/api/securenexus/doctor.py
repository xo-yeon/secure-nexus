from __future__ import annotations

import argparse

import httpx
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from securenexus.config import Settings, canonical_origin
from securenexus.db import DimensionMismatchError, create_db_engine, session_scope, validate_embed_dimensions
from securenexus.identity.auth import AuthError
from securenexus.identity.oidc import discover, provider_client


def _check_database(settings: Settings) -> tuple[int, int]:
    engine = create_db_engine(settings.database_url)
    try:
        with session_scope(engine) as session:
            dim = validate_embed_dimensions(session, settings=settings, require_db_initialized=True)
            if not session.scalar(text("SELECT to_regclass('document_files') IS NOT NULL")):
                raise DimensionMismatchError("Document archive schema is missing")
            count = session.scalar(text("""
                SELECT count(DISTINCT i.user_id) FROM identities i JOIN users u ON u.id=i.user_id
                WHERE i.issuer=:issuer AND u.tenant_id=:tenant
            """), {"issuer": settings.oidc_issuer, "tenant": settings.oidc_tenant_id})
            return dim, count
    finally:
        engine.dispose()


def _frame_sources(response: httpx.Response) -> set[str]:
    response.raise_for_status()
    policy = response.headers.get("content-security-policy", "")
    if response.headers.get("cache-control") != "no-store" or response.headers.get("referrer-policy") != "no-referrer":
        raise ValueError("missing response headers")
    for directive in policy.split(";"):
        words = directive.split()
        if words and words[0].lower() == "frame-ancestors":
            return set(words[1:])
    raise ValueError("missing frame-ancestors policy")


def check_module(settings: Settings, probe_origin: str) -> int:
    failed = False

    def report(label: str, ok: bool, details: str) -> None:
        nonlocal failed
        failed |= not ok
        print(f"{'OK' if ok else 'FAIL'} {label} — {details}")

    if settings.auth_mode != "oidc":
        report("Configuration", False, "Set AUTH_MODE=oidc and supply the company login settings.")
        return 1
    report("Configuration", True, f"OIDC, {settings.session_ttl_s}s sessions, {len(settings.allowed_origins)} portal origin(s)")
    if settings.demo_mode == "live":
        report("Private model", settings.private_llm_available and bool(settings.private_llm_model),
               "Check PRIVATE_LLM_MODEL and PRIVATE_LLM_AVAILABLE for live mode.")

    try:
        dim, count = _check_database(settings)
        report("Database", True, f"Schema and vector({dim}) match the selected mode.")
        report("Linked users", count > 0, f"{count} linked user(s)" if count else
               "Link an existing tenant user with python -m securenexus.identity.link link.")
    except (SQLAlchemyError, DimensionMismatchError, ValueError):
        report("Database", False, "Check the database connection and run securenexus.db init with the matching mode.")

    with provider_client() as client:
        try:
            discover(settings, client)
            report("Identity provider", True, "Discovery fetched and issuer, endpoints and signing algorithms validated.")
        except AuthError:
            report("Identity provider", False, "Check OIDC_ISSUER, optional discovery URL, DNS/TLS and PKCE S256 support.")

        try:
            callback = client.get(probe_origin + "/callback.html")
            has_callback = _frame_sources(callback) == {"'none'"}
            report("Callback", has_callback, f"Register this exact URL with the provider: {settings.oidc_redirect_uri}")
        except (httpx.HTTPError, ValueError):
            report("Callback", False, "Check that the module build is served at PUBLIC_URL or use --probe-url inside the container.")
        try:
            widget = client.get(probe_origin + "/embed.html")
            matches = _frame_sources(widget) == set(settings.allowed_origins)
            report("Portal origins", matches, "Compare EMBED_ALLOWED_ORIGINS with the deployed frame-ancestors header.")
        except (httpx.HTTPError, ValueError):
            report("Portal origins", False, "Check the widget response and preserve its frame-ancestors header at the proxy.")
    return int(failed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the SecureNexus portal module installation.")
    parser.add_argument("--probe-url", help="Origin used for HTTP checks. Defaults to PUBLIC_URL.")
    args = parser.parse_args(argv)
    try:
        settings = Settings()
        if settings.auth_mode != "oidc":
            return check_module(settings, "")
        probe_origin = canonical_origin(args.probe_url or settings.public_url)
    except ValidationError as exc:
        print("FAIL Configuration — review the required fields in deploy/module/.env.example.")
        for issue in exc.errors(include_url=False, include_context=False, include_input=False):
            name = str(issue["loc"][0]).upper() if issue["loc"] else "OIDC"
            print(f"  {name} — {issue['msg']}")
        return 1
    except ValueError:
        print("FAIL Probe origin — use an HTTPS origin or a loopback HTTP origin without a path.")
        return 1
    return check_module(settings, probe_origin)


if __name__ == "__main__":
    raise SystemExit(main())
