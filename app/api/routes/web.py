"""
Web UI routes.
"""
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

router = APIRouter(include_in_schema=False)
DEBUG_WEB_DIR = Path(__file__).resolve().parents[2] / "web"
FRONTEND_DIST_DIR = Path(__file__).resolve().parents[3] / "frontend" / "dist"


@router.get("/")
async def web_home() -> RedirectResponse:
    """Default web entry now points to end-user chat app."""
    return RedirectResponse(url="/app", status_code=307)


@router.get("/debug")
async def web_debug() -> FileResponse:
    """Serve debug/testing interface."""
    return FileResponse(DEBUG_WEB_DIR / "index.html")


@router.get("/app")
async def web_app() -> Response:
    """Serve production-facing chat app if frontend bundle exists."""
    app_index = FRONTEND_DIST_DIR / "index.html"
    if app_index.exists():
        return FileResponse(app_index)
    return HTMLResponse(
        (
            "<html><body><h3>Frontend bundle not built.</h3>"
            "<p>Run <code>npm --prefix frontend install && npm --prefix frontend run build</code> then reload /app.</p>"
            "<p>You can still use <a href='/debug'>/debug</a> for the built-in dev UI.</p>"
            "</body></html>"
        ),
        status_code=200,
    )
