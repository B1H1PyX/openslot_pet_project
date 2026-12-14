"""CSRF + SameSite helpers for SPA JSON API writes.

Session cookie is already SameSite=lax (see SessionMiddleware). Auth JSON
writes (login/register/logout) stay exempt — callers have no prior CSRF
token. Any other mutating ``/api/*`` request must send a matching
``X-CSRF-Token`` and a same-site Origin/Referer before cabinet JSON writes
ship. Do not add write endpoints beyond auth until this gate is wired.
"""

from __future__ import annotations

import secrets
from urllib.parse import urlparse

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

CSRF_SESSION_KEY = "csrf_token"
CSRF_HEADER = "x-csrf-token"
MUTATING = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# Auth bootstrap only — no prior session token expected.
AUTH_WRITE_EXEMPT = frozenset(
    {
        "/api/auth/login",
        "/api/auth/register",
        "/api/auth/logout",
    }
)

# Vite strangler dev server (proxies /api → :8000).
_DEV_SPA_ORIGINS = frozenset(
    {
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    }
)


def ensure_csrf_token(request: Request) -> str:
    """Return session CSRF token, creating one if missing."""
    token = request.session.get(CSRF_SESSION_KEY)
    if not token or not isinstance(token, str):
        token = secrets.token_urlsafe(32)
        request.session[CSRF_SESSION_KEY] = token
    return token


def _extract_csrf(request: Request) -> str:
    return (request.headers.get(CSRF_HEADER) or "").strip()


def csrf_tokens_match(expected: str, provided: str) -> bool:
    if not expected or not provided:
        return False
    return secrets.compare_digest(expected, provided)


def _allowed_origins(request: Request) -> set[str]:
    host = (request.headers.get("host") or "").strip()
    allowed: set[str] = set()
    if host:
        allowed.add(f"http://{host}")
        allowed.add(f"https://{host}")
    try:
        from app.core.config import get_settings

        settings = get_settings()
        base = urlparse(settings.base_url)
        if base.scheme and base.netloc:
            allowed.add(f"{base.scheme}://{base.netloc}")
        if settings.debug:
            allowed.update(_DEV_SPA_ORIGINS)
    except Exception:
        allowed.update(_DEV_SPA_ORIGINS)
    return allowed


def _origin_ok(request: Request) -> bool:
    """Reject cross-site mutating API calls even if cookie were present."""
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    referer = (request.headers.get("referer") or "").strip()
    allowed = _allowed_origins(request)

    if origin:
        return origin in allowed

    if referer:
        parsed = urlparse(referer)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}" in allowed
        return False

    # fetch() always sends Origin on cross-origin and usually on same-origin
    # POST; require at least Origin or Referer for protected JSON writes.
    return False


def requires_csrf(path: str, method: str) -> bool:
    if method.upper() not in MUTATING:
        return False
    if not path.startswith("/api/"):
        return False
    normalized = path.rstrip("/") or "/"
    return all(normalized != exempt.rstrip("/") for exempt in AUTH_WRITE_EXEMPT)


class SpaCsrfMiddleware(BaseHTTPMiddleware):
    """Block mutating /api/* (except auth) without CSRF + same-origin."""

    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path
        if requires_csrf(path, request.method):
            if not _origin_ok(request):
                return JSONResponse(
                    {
                        "ok": False,
                        "error": "CSRF: невірне походження запиту",
                        "code": "csrf_origin",
                    },
                    status_code=403,
                )
            expected = request.session.get(CSRF_SESSION_KEY) or ""
            provided = _extract_csrf(request)
            if not csrf_tokens_match(str(expected), provided):
                return JSONResponse(
                    {
                        "ok": False,
                        "error": "CSRF: потрібен валідний X-CSRF-Token",
                        "code": "csrf_token",
                    },
                    status_code=403,
                )
        return await call_next(request)
