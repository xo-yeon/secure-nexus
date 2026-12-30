from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from securenexus.api.oidc import AUTH_HEADERS
from securenexus.config import Settings


def serve_module(settings: Settings, directory: Path) -> APIRouter:
    router = APIRouter(include_in_schema=False)

    def page(name: str, *, embeddable: bool = False) -> FileResponse:
        origins = settings.allowed_origins if embeddable else ()
        ancestors = " ".join(origins) or "'none'"
        headers = AUTH_HEADERS | {
            "Content-Security-Policy": (
                "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
                "img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
                f"frame-ancestors {ancestors}"
            ),
            "X-Content-Type-Options": "nosniff",
        }
        if not origins:
            headers["X-Frame-Options"] = "DENY"
        path = directory / name
        if not path.is_file():
            raise HTTPException(404, "module page unavailable")
        return FileResponse(path, media_type="text/html", headers=headers)

    @router.get("/embed.html")
    def embed() -> FileResponse:
        return page("embed.html", embeddable=True)

    @router.get("/callback.html")
    def callback() -> FileResponse:
        return page("callback.html")

    @router.get("/admin.html")
    def admin() -> FileResponse:
        return page("admin.html")

    @router.get("/embed.js")
    def loader() -> FileResponse:
        path = directory / "embed.js"
        if not path.is_file():
            raise HTTPException(404, "module loader unavailable")
        return FileResponse(path, media_type="application/javascript", headers={
            "Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff",
        })

    return router
