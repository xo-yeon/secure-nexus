from __future__ import annotations

from dataclasses import dataclass
from hmac import compare_digest
from urllib.parse import quote_plus, urlsplit

import httpx
import jwt
from pydantic import BaseModel, ConfigDict, Field

from securenexus.config import Settings, validate_web_url
from securenexus.identity.auth import AuthError

SIGNING_ALGORITHMS = frozenset({"RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512"})
URL_SAFE_VALUE = r"^[A-Za-z0-9._~-]+$"


class Exchange(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    code: str = Field(min_length=1, max_length=4096)
    code_verifier: str = Field(min_length=43, max_length=128, pattern=URL_SAFE_VALUE)
    nonce: str = Field(min_length=43, max_length=128, pattern=URL_SAFE_VALUE)


@dataclass(frozen=True)
class Provider:
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    algorithms: frozenset[str]
    basic_auth: bool


def provider_client() -> httpx.Client:
    return httpx.Client(timeout=5, follow_redirects=False, trust_env=False)


def _object(response: httpx.Response) -> dict:
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def discover(settings: Settings, client: httpx.Client) -> Provider:
    url = settings.oidc_discovery_url or settings.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration"
    try:
        metadata = _object(client.get(url, follow_redirects=False))
        if metadata["issuer"] != settings.oidc_issuer:
            raise ValueError("issuer mismatch")
        endpoints = [metadata[name] for name in ("authorization_endpoint", "token_endpoint", "jwks_uri")]
        for endpoint in endpoints:
            validate_web_url(endpoint)
            if urlsplit(settings.oidc_issuer).scheme == "https" and urlsplit(endpoint).scheme != "https":
                raise ValueError("HTTPS issuer requires HTTPS endpoints")

        algorithms = SIGNING_ALGORITHMS.intersection(metadata["id_token_signing_alg_values_supported"])
        methods = metadata.get("token_endpoint_auth_methods_supported", ["client_secret_basic"])
        pkce_methods = metadata.get("code_challenge_methods_supported")
        if not algorithms or (pkce_methods is not None and "S256" not in pkce_methods):
            raise ValueError("no supported signing algorithm or PKCE method")
        if "client_secret_basic" not in methods and "client_secret_post" not in methods:
            raise ValueError("no supported confidential client authentication method")
        return Provider(*endpoints, algorithms, "client_secret_basic" in methods)
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        raise AuthError("OIDC discovery failed") from exc


def _signing_key(client: httpx.Client, provider: Provider, header: dict) -> jwt.PyJWK:
    alg = header.get("alg")
    kid = header.get("kid")
    if alg not in provider.algorithms or not isinstance(kid, str) or not kid or header.get("crit"):
        raise ValueError("unrecognized signing header")
    response = _object(client.get(provider.jwks_uri, follow_redirects=False))
    matches = [key for key in response["keys"] if isinstance(key, dict) and key.get("kid") == kid
               and key.get("use", "sig") == "sig" and key.get("alg", alg) == alg
               and "verify" in key.get("key_ops", ["verify"])]
    key, = matches
    return jwt.PyJWK.from_dict(key, algorithm=alg)


def exchange_code(settings: Settings, exchange: Exchange, client: httpx.Client) -> str:
    provider = discover(settings, client)
    form = {
        "grant_type": "authorization_code",
        "code": exchange.code,
        "code_verifier": exchange.code_verifier,
        "redirect_uri": settings.oidc_redirect_uri,
    }
    auth = None
    if provider.basic_auth:
        auth = (quote_plus(settings.oidc_client_id), quote_plus(settings.oidc_client_secret))
    else:
        form.update(client_id=settings.oidc_client_id, client_secret=settings.oidc_client_secret)

    try:
        response = _object(client.post(provider.token_endpoint, data=form, auth=auth, follow_redirects=False))
        id_token = response["id_token"]
        signing_key = _signing_key(client, provider, jwt.get_unverified_header(id_token))
        claims = jwt.decode(
            id_token,
            signing_key,
            algorithms=[signing_key.algorithm_name],
            issuer=settings.oidc_issuer,
            audience=settings.oidc_client_id,
            options={"require": ["iss", "sub", "aud", "iat", "exp", "nonce"]},
        )
        audience = claims["aud"]
        if isinstance(audience, list) and audience != [settings.oidc_client_id]:
            raise ValueError("untrusted additional audience")
        if claims.get("azp", settings.oidc_client_id) != settings.oidc_client_id:
            raise ValueError("authorized party mismatch")
        nonce = claims["nonce"]
        if not isinstance(nonce, str) or not compare_digest(nonce.encode(), exchange.nonce.encode()):
            raise ValueError("nonce mismatch")
        subject = claims["sub"]
        if not isinstance(subject, str) or not subject.strip() or len(subject) > 255 or "\x00" in subject:
            raise ValueError("invalid subject")
        return subject
    except (httpx.HTTPError, jwt.PyJWTError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise AuthError("OIDC exchange failed") from exc
