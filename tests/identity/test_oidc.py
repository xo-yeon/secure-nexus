import json
import time

from cryptography.hazmat.primitives.asymmetric import rsa
import httpx
import jwt
from pydantic import ValidationError
import pytest

from securenexus.config import Settings
from securenexus.identity.auth import AuthError
from securenexus.identity.oidc import Exchange, exchange_code

ISSUER = "https://login.example.test/realm"
PROOF = "a" * 43


@pytest.fixture
def oidc_settings():
    return Settings(
        _env_file=None,
        auth_mode="oidc",
        oidc_issuer=ISSUER,
        oidc_client_id="nexus",
        oidc_client_secret="provider-fixture-secret",
        oidc_tenant_id="acme_games",
        public_url="https://nexus.example.test",
        embed_allowed_origins="https://portal.example.test",
        jwt_secret="local-test-session-signing-key-of-at-least-32-bytes",
    )


@pytest.fixture(scope="module")
def signing_keys():
    return [rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2)]


@pytest.mark.parametrize("field,value", [
    ("jwt_secret", "short"), ("jwt_secret", "dev-insecure-jwt-secret-change-me"),
    ("oidc_client_secret", ""), ("public_url", "http://nexus.example.test"),
    ("oidc_issuer", "https://login.example.test?query=1"),
    ("oidc_discovery_url", "http://localhost:8180/discovery"),
    ("embed_allowed_origins", "https://*.example.test"),
    ("embed_allowed_origins", "https://portal.example.test/path"),
    ("embed_allowed_origins", "https://portal.example.test; script-src *"),
    ("embed_allowed_origins", "https://NEXUS.example.test:443"),
    ("session_ttl_s", 1801),
])
def test_oidc_settings_fail_closed(oidc_settings, field, value):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **(oidc_settings.model_dump() | {field: value}))


@pytest.mark.parametrize("variant", [
    "ok", "signature", "issuer", "audience", "additional_audience", "authorized_party", "nonce", "expired", "symmetric",
    "discovery_issuer", "redirect", "missing_subject", "missing_key", "no_pkce",
])
def test_exchange_validates_provider_and_claims(oidc_settings, signing_keys, variant):
    key, other = signing_keys
    alg = "HS256" if variant == "symmetric" else "RS256"
    signing_key = {
        "signature": other, "symmetric": "test-only-symmetric-signing-key-for-algorithm-policy",
    }.get(variant, key)
    claims = {
        "iss": ISSUER, "sub": "external-user", "aud": "nexus", "iat": int(time.time()) - 20,
        "exp": int(time.time()) + 180, "nonce": PROOF,
    }
    claims.update({
        "issuer": {"iss": "https://another.example.test"},
        "audience": {"aud": "different"}, "additional_audience": {"aud": ["nexus", "another"], "azp": "nexus"},
        "authorized_party": {"azp": "another"},
        "nonce": {"nonce": "b" * 43}, "expired": {"exp": int(time.time()) - 10},
    }.get(variant, {}))
    if variant == "missing_subject":
        claims.pop("sub")
    id_token = jwt.encode(claims, signing_key, algorithm=alg, headers={"kid": "fixture"})
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update({"kid": "other-key" if variant == "missing_key" else "fixture", "use": "sig", "alg": "RS256"})

    def respond(request):
        path = request.url.path.rsplit("/", 1)[-1]
        if path == "openid-configuration":
            if variant == "redirect":
                return httpx.Response(307, headers={"Location": "https://another.example.test"})
            return httpx.Response(200, json={
                "issuer": ISSUER if variant != "discovery_issuer" else "https://another.example.test",
                "authorization_endpoint": ISSUER + "/auth", "token_endpoint": ISSUER + "/token",
                "jwks_uri": ISSUER + "/keys", "id_token_signing_alg_values_supported": ["RS256"],
                "code_challenge_methods_supported": ["plain"] if variant == "no_pkce" else ["S256"],
            })
        if path == "token":
            body = httpx.QueryParams(request.content.decode())
            assert body["redirect_uri"] == "https://nexus.example.test/callback.html"
            assert body["code_verifier"] == PROOF
            assert body["grant_type"] == "authorization_code"
            return httpx.Response(200, json={"id_token": id_token})
        assert path == "keys"
        return httpx.Response(200, json={"keys": [jwk]})

    exchange = Exchange(code="code-fixture", code_verifier=PROOF, nonce=PROOF)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        if variant == "ok":
            assert exchange_code(oidc_settings, exchange, client) == "external-user"
        else:
            with pytest.raises(AuthError):
                exchange_code(oidc_settings, exchange, client)
