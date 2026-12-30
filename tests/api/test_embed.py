from contextlib import nullcontext
import json

from fastapi.testclient import TestClient
import httpx
import jwt
import pytest
from sqlalchemy import text

from securenexus.api.app import create_app
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.doctor import check_module
from securenexus.identity.auth import AuthError
from securenexus.identity.link import link_identity, unlink_identity
from securenexus.identity.oidc import Provider
from test_app import api_env  # Share the isolated committed PostgreSQL fixture.


@pytest.fixture
def company(api_env, monkeypatch):
    original = api_env["settings"]
    cfg = Settings(_env_file=None, **(original.model_dump() | {
        "auth_mode": "oidc", "oidc_issuer": "https://login.example.test/realm",
        "oidc_client_id": "company-widget", "oidc_client_secret": "provider-test-secret",
        "oidc_tenant_id": "acme_games", "public_url": "https://nexus.example.test",
        "embed_allowed_origins": "https://portal.example.test",
    }))
    monkeypatch.setattr("securenexus.api.oidc.provider_client", nullcontext)
    provider = Provider("https://login.example.test/auth", "https://login.example.test/token",
                        "https://login.example.test/keys", frozenset({"RS256"}), True)
    monkeypatch.setattr("securenexus.api.oidc.discover", lambda *_: provider)

    def verified_subject(_cfg, body, _client):
        if body.code == "invalid-provider-response":
            raise AuthError("invalid")
        return body.code

    monkeypatch.setattr("securenexus.api.oidc.exchange_code", verified_subject)
    engine = api_env["engine"]
    with TestClient(create_app(cfg, engine=engine)) as client:
        yield cfg, engine, client


def _exchange(client, code):
    return client.post("/v1/auth/exchange", json={"code": code, "code_verifier": "a" * 43, "nonce": "b" * 43})


@pytest.mark.db
def test_public_config_only_shares_browser_parameters(company):
    cfg, _, client = company
    response = client.get("/v1/auth/config")
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "auth_mode": "oidc", "demo_mode": "fake", "client_id": cfg.oidc_client_id,
        "redirect_uri": cfg.oidc_redirect_uri, "authorization_endpoint": "https://login.example.test/auth",
    }


@pytest.mark.db
def test_oidc_binding_is_required_and_unlink_is_immediate(api_env, company):
    cfg, engine, client = company
    with session_scope(engine) as session:
        with pytest.raises(ValueError):
            link_identity(session, cfg, "external-id", "u_bio1")
        link_identity(session, cfg, "external-id", "u_dev1")
        link_identity(session, cfg, "external-id", "u_dev1")
        with pytest.raises(ValueError):
            link_identity(session, cfg, "external-id", "u_hr1")

    response = _exchange(client, "external-id")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    issued = response.json()
    assert issued["expires_in"] == 1800
    payload = jwt.decode(issued["access_token"], cfg.jwt_secret, algorithms=["HS256"])
    assert "external-id" not in json.dumps(payload)
    headers = {"Authorization": "Bearer " + issued["access_token"]}
    assert client.get("/v1/me", headers=headers).json()["user_id"] == "u_dev1"
    assert client.get("/v1/me", headers=api_env["dev1_headers"]).status_code == 401

    with session_scope(engine) as session:
        assert unlink_identity(session, cfg, "external-id")
    assert client.post("/v1/search", headers=headers, json={"query": "seeded"}).status_code == 401
    with session_scope(engine) as session:
        link_identity(session, cfg, "external-id", "u_dev1")
    assert client.get("/v1/me", headers=headers).status_code == 401
    assert _exchange(client, "external-id").status_code == 200


@pytest.mark.db
def test_exchange_errors_are_generic_and_audited_without_subject(company):
    _, engine, client = company
    for response in (_exchange(client, "sensitive-unlinked-subject"), _exchange(client, "invalid-provider-response"),
                     client.post("/v1/auth/exchange", json={"token": "bogus-value"})):
        assert response.status_code == 401
        assert response.json() == {"detail": "unauthorized"}
    with session_scope(engine) as session:
        rows = session.execute(text("SELECT actor_id, decision, reason_code, meta FROM audit_events WHERE action = 'auth'")).all()
    assert {tuple(row[:3]) for row in rows} == {
        ("anonymous", "deny", "unlinked_identity"), ("anonymous", "deny", "invalid_oidc"),
        ("anonymous", "deny", "invalid_request"),
    }
    assert all(row.meta == {} for row in rows)


@pytest.mark.db
def test_module_pages_are_restricted(company, tmp_path):
    cfg, engine, _ = company
    for name in ("embed.html", "callback.html", "admin.html", "embed.js"):
        (tmp_path / name).write_text("fixture", encoding="utf-8")
    with TestClient(create_app(cfg, engine=engine, module_dir=tmp_path)) as client:
        widget = client.get("/embed.html")
        assert widget.status_code == 200
        assert "frame-ancestors https://portal.example.test" in widget.headers["content-security-policy"]
        assert "x-frame-options" not in widget.headers
        callback = client.get("/callback.html", params={"code": "fixture"})
        assert callback.status_code == 200
        assert "frame-ancestors 'none'" in callback.headers["content-security-policy"]
        assert callback.headers["x-frame-options"] == "DENY"
        assert callback.headers["cache-control"] == "no-store"
        assert callback.headers["referrer-policy"] == "no-referrer"
        admin = client.get("/admin.html")
        assert admin.status_code == 200
        assert "frame-ancestors 'none'" in admin.headers["content-security-policy"]
        loader = client.get("/embed.js")
        assert loader.status_code == 200
        assert loader.headers["content-type"].startswith("application/javascript")
        assert client.get("/evaluations.json").status_code == 404


@pytest.mark.db
def test_doctor_checks_database_deployed_headers_and_provider(company, monkeypatch, capsys):
    cfg, engine, _ = company

    def respond(request):
        if request.url.host == "login.example.test":
            return httpx.Response(200, json={
                "issuer": cfg.oidc_issuer, "authorization_endpoint": cfg.oidc_issuer + "/auth",
                "token_endpoint": cfg.oidc_issuer + "/token", "jwks_uri": cfg.oidc_issuer + "/keys",
                "id_token_signing_alg_values_supported": ["RS256"],
            })
        ancestors = "'none'" if request.url.path == "/callback.html" else cfg.embed_allowed_origins
        return httpx.Response(200, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                          "Content-Security-Policy": "frame-ancestors " + ancestors})

    monkeypatch.setattr("securenexus.doctor.provider_client", lambda: httpx.Client(transport=httpx.MockTransport(respond)))
    assert check_module(cfg, cfg.public_url) == 1
    assert "FAIL Linked users" in capsys.readouterr().out
    with session_scope(engine) as session:
        link_identity(session, cfg, "fixture-doctor-subject", "u_dev1")
    assert check_module(cfg, cfg.public_url) == 0
    output = capsys.readouterr().out
    assert "OK Database" in output and "OK Portal origins" in output
    assert cfg.oidc_client_secret not in output and cfg.jwt_secret not in output
