"""T-SPA-CSRF: SameSite=lax + CSRF gate before non-auth JSON writes."""

from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.csrf import requires_csrf
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.services.platform import set_platform_cache


def test_requires_csrf_exempts_auth_writes_only():
    assert requires_csrf("/api/auth/login", "POST") is False
    assert requires_csrf("/api/auth/register", "POST") is False
    assert requires_csrf("/api/auth/logout", "POST") is False
    assert requires_csrf("/api/auth/me", "GET") is False
    assert requires_csrf("/api/services", "POST") is True
    assert requires_csrf("/api/services", "GET") is False
    assert requires_csrf("/app/settings", "POST") is False


@pytest.mark.asyncio
async def test_session_cookie_is_samesite_lax():
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/api/auth/me")
    assert r.status_code == 200
    # Middleware may set cookie on session touch via ensure_csrf_token
    set_cookie = "".join(r.headers.get_list("set-cookie")).lower()
    assert "samesite=lax" in set_cookie
    assert "httponly" in set_cookie
    body = r.json()
    assert body.get("csrf_token")


@pytest_asyncio.fixture
async def api_client(tmp_path):
    set_platform_cache({})
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'csrf.db'}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def override_get_db():
        async with Session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db

    # Probe write endpoint beyond auth — must be CSRF-gated before real cabinet JSON.
    @app.post("/api/csrf-probe")
    async def _probe():
        return {"ok": True}

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=False
    ) as client:
        yield client
    app.dependency_overrides.clear()
    await engine.dispose()
    set_platform_cache({})


@pytest.mark.asyncio
async def test_non_auth_json_write_blocked_without_csrf(api_client):
    client = api_client
    me = await client.get("/api/auth/me")
    token = me.json()["csrf_token"]
    assert token

    blocked = await client.post(
        "/api/csrf-probe",
        json={},
        headers={"Origin": "http://test"},
    )
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "csrf_token"

    bad_origin = await client.post(
        "/api/csrf-probe",
        json={},
        headers={"Origin": "https://evil.example", "X-CSRF-Token": token},
    )
    assert bad_origin.status_code == 403
    assert bad_origin.json()["code"] == "csrf_origin"

    ok = await client.post(
        "/api/csrf-probe",
        json={},
        headers={"Origin": "http://test", "X-CSRF-Token": token},
    )
    assert ok.status_code == 200
    assert ok.json()["ok"] is True


@pytest.mark.asyncio
async def test_auth_writes_remain_without_csrf_header(api_client):
    client = api_client
    email = "csrf.owner@example.com"
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "secret12",
            "business_name": "CSRF Salon",
        },
    )
    assert reg.status_code == 200, reg.text
    assert reg.json()["csrf_token"]
    out = await client.post("/api/auth/logout")
    assert out.status_code == 200
