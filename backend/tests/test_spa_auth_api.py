"""JSON auth for React /app strangler — cookie session + business_id/MemberRole."""

from __future__ import annotations

import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.services.platform import set_platform_cache


@pytest_asyncio.fixture
async def api_client(tmp_path):
    set_platform_cache({})
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'spa_auth.db'}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def override_get_db():
        async with Session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=False
    ) as client:
        yield client
    app.dependency_overrides.clear()
    await engine.dispose()
    set_platform_cache({})


@pytest.mark.asyncio
async def test_spa_auth_register_me_logout_roundtrip(api_client):
    client = api_client
    email = f"spa.owner.{uuid.uuid4().hex[:10]}@example.com"

    me0 = await client.get("/api/auth/me")
    assert me0.status_code == 200
    body0 = me0.json()
    assert body0["authenticated"] is False
    assert body0["business_id"] is None
    assert body0["role"] is None

    reg = await client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "secret12",
            "full_name": "SPA Owner",
            "business_name": "Салон SPA",
        },
    )
    assert reg.status_code == 200, reg.text
    body = reg.json()
    assert body["ok"] is True
    assert body["authenticated"] is True
    assert body["user"]["email"] == email
    assert body["business_id"] is not None
    assert body["role"] == "owner"
    assert body["mode"] == "appointments"
    assert body.get("csrf_token")
    assert any(b["id"] == body["business_id"] for b in body["businesses"])
    raw = reg.text.lower()
    assert "password_hash" not in raw
    assert "webhook" not in raw

    me = await client.get("/api/auth/me")
    assert me.status_code == 200
    me_body = me.json()
    assert me_body["authenticated"] is True
    assert me_body["business_id"] == body["business_id"]
    assert me_body["role"] == "owner"

    set_cookie = "".join(reg.headers.get_list("set-cookie")).lower()
    assert "httponly" in set_cookie

    out = await client.post("/api/auth/logout")
    assert out.status_code == 200
    assert out.json()["authenticated"] is False

    me2 = await client.get("/api/auth/me")
    assert me2.json()["authenticated"] is False


@pytest.mark.asyncio
async def test_spa_auth_login_bad_password(api_client):
    client = api_client
    email = f"spa.login.{uuid.uuid4().hex[:10]}@example.com"
    ok = await client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "secret12",
            "business_name": "Салон Login",
        },
    )
    assert ok.status_code == 200, ok.text
    await client.post("/api/auth/logout")
    bad = await client.post(
        "/api/auth/login",
        json={"email": email, "password": "wrong-pass"},
    )
    assert bad.status_code == 400
    assert bad.json()["ok"] is False
