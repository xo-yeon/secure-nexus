"""Serve the local web demo and Playwright with a disposable synthetic database."""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Literal
from uuid import uuid4

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Response
from sqlalchemy.engine import make_url

from datasets.synthetic.generate import DEFAULT_SEED, generate
from evals.run_security import _create_isolated_db, _drop_isolated_db
from scripts.load_dataset import load_dataset
from securenexus.api.app import _default_embedder, _extract_bearer_token, create_app
from securenexus.config import Settings, expected_embed_dim
from securenexus.db import session_scope
from securenexus.identity.auth import AuthError, issue_dev_token, resolve_principal


def demo_settings(*, live: bool) -> Settings:
    mode = "live" if live else "fake"
    model = os.getenv("WEB_LIVE_MODEL", "qwen2.5:14b") if live else "qwen2.5:14b"
    if model not in {"qwen2.5:14b", "gemma3:12b"}:
        raise ValueError("WEB_LIVE_MODEL must be qwen2.5:14b or gemma3:12b")
    return Settings(
        demo_mode=mode, embed_dim=expected_embed_dim(mode),
        external_llm_enabled=False, allow_external_synthetic_questions=False,
        external_embedding_enabled=False, private_llm_available=True,
        private_llm_base_url="http://127.0.0.1:11434/v1", private_llm_model=model,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use local BGE-M3 and Ollama (WEB_LIVE_MODEL)")
    settings = demo_settings(live=parser.parse_args().live)
    if make_url(settings.database_url).host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("The web demo requires local PostgreSQL.")
    instance = uuid4().hex
    name = f"nexus_web_{instance}"
    embedder = _default_embedder(settings)
    admin, engine, url = _create_isolated_db(settings.database_url, name, settings.embed_dim)
    reset_lock = Lock()
    try:
        config = settings.model_copy(update={"database_url": url})
        with TemporaryDirectory() as directory:
            data = Path(directory) / "synthetic"
            generate(data, seed=DEFAULT_SEED)
            with session_scope(engine) as session:
                load_dataset(session, data, embedder, config)
            api = create_app(settings=config, engine=engine, embedder=embedder)
            server = FastAPI(openapi_url=None)

            def get_token(authorization: str | None = Header(default=None)) -> str:
                return _extract_bearer_token(authorization)

            @server.get("/v1/demo")
            def demo_info() -> dict[str, int | str]:
                return {"instance": instance, "seed": DEFAULT_SEED}

            @server.post(f"/v1/demo/{instance}/token/{{account_id}}")
            def demo_token(
                account_id: Literal["u_dev1", "u_hr1", "u_admin1", "u_audit1"],
                response: Response,
            ) -> dict[str, str]:
                response.headers["Cache-Control"] = "no-store"
                return {
                    "token": issue_dev_token(account_id, "acme_games", config.jwt_secret),
                    "user_id": account_id,
                    "tenant_id": "acme_games",
                }

            @server.post(f"/v1/demo/{instance}/reset")
            def reset_demo(token: str = Depends(get_token)) -> dict[str, int | str]:
                with reset_lock, session_scope(engine) as session:
                    try:
                        principal = resolve_principal(session, token, config)
                    except AuthError as exc:
                        raise HTTPException(status_code=401, detail="unauthorized") from exc
                    if "doc_admin" not in principal.roles:
                        raise HTTPException(status_code=403, detail="forbidden")
                    stats = load_dataset(session, data, embedder, config)
                    return {"status": "reset", "seed": DEFAULT_SEED, "documents": stats["documents"]}

            # A stale tab cannot apply its changes to a restarted or ordinary API.
            server.mount(f"/v1/demo/{instance}", api)
            server.mount("/", api)
            uvicorn.run(server, host="127.0.0.1", port=18154, access_log=False)
    finally:
        _drop_isolated_db(admin, engine, name)


if __name__ == "__main__":
    main()
