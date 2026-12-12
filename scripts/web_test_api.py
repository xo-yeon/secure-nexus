"""Serve the local web demo and Playwright with a disposable synthetic database."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from uuid import uuid4

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException
from sqlalchemy.engine import make_url

from datasets.synthetic.generate import DEFAULT_SEED, generate
from evals.run_security import _create_isolated_db, _drop_isolated_db
from scripts.load_dataset import load_dataset
from securenexus.api.app import _extract_bearer_token, create_app
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.embeddings.base import HashEmbedder
from securenexus.identity.auth import AuthError, resolve_principal


def main() -> None:
    settings = Settings(demo_mode="fake", embed_dim=256, external_llm_enabled=False,
                        private_llm_available=True, external_embedding_enabled=False)
    if make_url(settings.database_url).host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("The web demo requires local PostgreSQL.")
    instance = uuid4().hex
    name = f"nexus_web_{instance}"
    admin, engine, url = _create_isolated_db(settings.database_url, name, settings.embed_dim)
    embedder = HashEmbedder(settings.embed_dim)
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
