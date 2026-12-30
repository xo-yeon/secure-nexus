from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import Engine

from securenexus.audit.log import record_audit
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.identity.auth import AuthError, issue_oidc_session
from securenexus.identity.oidc import Exchange, discover, exchange_code, provider_client

AUTH_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
MAX_EXCHANGE_BYTES = 16_384


async def read_exchange(request: Request) -> Exchange | None:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        return None
    body = bytearray()
    async for part in request.stream():
        if len(body) + len(part) > MAX_EXCHANGE_BYTES:
            return None
        body.extend(part)
    try:
        return Exchange.model_validate_json(body)
    except ValidationError:
        return None


def auth_router(cfg: Settings, engine: Engine) -> APIRouter:
    router = APIRouter(prefix="/v1/auth")

    @router.get("/config")
    def public_config(response: Response) -> dict:
        response.headers.update(AUTH_HEADERS)
        public = {"auth_mode": cfg.auth_mode, "demo_mode": cfg.demo_mode}
        if cfg.auth_mode == "demo":
            return public
        try:
            with provider_client() as client:
                provider = discover(cfg, client)
        except AuthError:
            raise HTTPException(503, "sign-in unavailable", headers=AUTH_HEADERS) from None
        return public | {
            "authorization_endpoint": provider.authorization_endpoint,
            "client_id": cfg.oidc_client_id,
            "redirect_uri": cfg.oidc_redirect_uri,
        }

    if cfg.auth_mode == "oidc":
        @router.post("/exchange")
        def exchange(body: Exchange | None = Depends(read_exchange)) -> JSONResponse:
            token = None
            actor = "anonymous"
            reason = "invalid_request"
            try:
                if body is None:
                    raise AuthError("invalid request")
                reason = "invalid_oidc"
                with provider_client() as client:
                    subject = exchange_code(cfg, body, client)
                reason = "unlinked_identity"
                with session_scope(engine) as session:
                    token, actor = issue_oidc_session(session, subject, cfg)
                    record_audit(session, tenant_id=cfg.oidc_tenant_id, actor_id=actor, action="auth",
                                 decision="ok", reason_code="oidc_login", document_ids=[])
            except AuthError:
                with session_scope(engine) as session:
                    record_audit(session, tenant_id=cfg.oidc_tenant_id, actor_id=actor, action="auth",
                                 decision="deny", reason_code=reason, document_ids=[])
                return JSONResponse({"detail": "unauthorized"}, status_code=401, headers=AUTH_HEADERS)
            return JSONResponse({"access_token": token, "token_type": "Bearer", "expires_in": cfg.session_ttl_s},
                                headers=AUTH_HEADERS)

    return router
