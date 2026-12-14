"""Serve Vite React dist for SPA-owned /app and /auth routes (cutover).

Appointments cabinet + auth shells are React. Shop/CRM/builder Jinja under
/app/* stays until those slices migrate. /b, /admin, marketing, /static stay Jinja.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger("app.spa_static")

# backend/app/api/spa_static.py → repo root
_REPO_ROOT = Path(__file__).resolve().parents[3]
# Docker images ship the build outside the source tree, see backend/Dockerfile.
SPA_DIR = Path(os.environ.get("SPA_DIST_DIR") or _REPO_ROOT / "frontend" / "dist")
SPA_INDEX = SPA_DIR / "index.html"
SPA_ASSETS = SPA_DIR / "assets"

# Exact HTML paths owned by React (see frontend/src/App.tsx).
_SPA_EXACT = frozenset(
    {
        "/app",
        "/auth/login",
        "/auth/register",
    }
)

# Prefixes owned by React. /app/bot must not swallow /app/bot-builder;
# /app/billing must not swallow /app/billing/builder.
# customers + settings stay Jinja for now (CRM board / mode gate).
# React still client-routes them inside the shell without a full reload.
_SPA_PREFIXES = (
    "/app/appointments",
    "/app/services",
    "/app/schedule",
)


def spa_ready() -> bool:
    return SPA_INDEX.is_file()


def _is_spa_html_path(path: str) -> bool:
    if path in _SPA_EXACT:
        return True
    if path == "/app/bot" or path.startswith("/app/bot/"):
        return True
    if path == "/app/billing":
        return True
    return any(path == prefix or path.startswith(prefix + "/") for prefix in _SPA_PREFIXES)


def spa_index_response() -> Response:
    if not spa_ready():
        return HTMLResponse(
            "<!doctype html><html lang='uk'><body>"
            "<p>Кабінет React ще не зібрано. У каталозі frontend виконайте "
            "<code>npm run build</code>.</p></body></html>",
            status_code=503,
        )
    return FileResponse(
        SPA_INDEX,
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


class SpaCutoverMiddleware(BaseHTTPMiddleware):
    """HTML navigations to SPA-owned /app + /auth → React index."""

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.method in ("GET", "HEAD") and spa_ready():
            path = request.url.path
            if _is_spa_html_path(path):
                accept = (request.headers.get("accept") or "").lower()
                if "application/json" in accept and "text/html" not in accept:
                    return await call_next(request)
                resp = spa_index_response()
                if request.method == "HEAD":
                    return Response(
                        status_code=resp.status_code,
                        headers=dict(resp.headers),
                        media_type=resp.media_type,
                    )
                return resp
        return await call_next(request)


def mount_spa_assets(app: FastAPI) -> None:
    """Mount Vite hashed assets at /assets when dist is present."""
    if SPA_ASSETS.is_dir():
        app.mount(
            "/assets",
            StaticFiles(directory=str(SPA_ASSETS)),
            name="spa-assets",
        )
        logger.info("SPA assets mounted from %s", SPA_ASSETS)
    else:
        logger.warning("SPA assets missing at %s — run npm run build", SPA_ASSETS)

    if spa_ready():
        logger.info("SPA cutover active (allowlist): %s", SPA_INDEX)
    else:
        logger.warning(
            "SPA index missing at %s — Jinja /app HTML still reachable until build",
            SPA_INDEX,
        )
