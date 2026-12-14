"""SPA cabinet JSON: home/services/appointments + CSRF + business_id/role."""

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
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'spa_cabinet.db'}", future=True)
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


async def _register(client: AsyncClient) -> dict:
    email = f"cab.{uuid.uuid4().hex[:10]}@example.com"
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "secret12",
            "full_name": "Кабінет Owner",
            "business_name": "Салон Кабінет",
        },
    )
    assert reg.status_code == 200, reg.text
    body = reg.json()
    assert body["csrf_token"]
    return body


@pytest.mark.asyncio
async def test_cabinet_home_requires_auth(api_client):
    client = api_client
    r = await client.get(
        "/api/cabinet/home",
        headers={"Accept": "application/json"},
    )
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_cabinet_home_next_step_and_public_url(api_client):
    client = api_client
    auth = await _register(client)
    home = await client.get(
        "/api/cabinet/home",
        headers={"Accept": "application/json"},
    )
    assert home.status_code == 200, home.text
    body = home.json()
    assert body["ok"] is True
    assert body["business_id"] == auth["business_id"]
    assert body["role"] == "owner"
    assert body["mode"] == "appointments"
    assert body["public_url"].endswith("/b/") or "/b/" in body["public_url"]
    assert body["public_path"].startswith("/b/")
    assert body["csrf_token"]
    assert body["next_step"] is not None
    assert body["next_step"]["key"] == "service"
    assert body["next_step"]["href"] == "/app/services"
    assert body["next_step"]["external"] is False
    assert body["services_count"] == 0
    raw = home.text.lower()
    assert "password_hash" not in raw
    assert "webhook_secret" not in raw
    assert "bot_token" not in raw


@pytest.mark.asyncio
async def test_cabinet_services_list_create_csrf(api_client):
    client = api_client
    auth = await _register(client)
    token = auth["csrf_token"]

    listed = await client.get("/api/cabinet/services")
    assert listed.status_code == 200
    assert listed.json()["services"] == []
    assert listed.json()["business_id"] == auth["business_id"]
    assert listed.json()["role"] == "owner"

    blocked = await client.post(
        "/api/cabinet/services",
        json={"name": "Манікюр", "price": "350", "duration_minutes": 60},
        headers={"Origin": "http://test"},
    )
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "csrf_token"

    created = await client.post(
        "/api/cabinet/services",
        json={
            "name": "Манікюр",
            "price": "350",
            "duration_minutes": 60,
            "description": "Класика",
        },
        headers={"Origin": "http://test", "X-CSRF-Token": token},
    )
    assert created.status_code == 200, created.text
    svc = created.json()["service"]
    assert svc["name"] == "Манікюр"
    assert svc["price"] == 350.0
    assert svc["duration_minutes"] == 60
    assert created.json()["business_id"] == auth["business_id"]

    listed2 = await client.get("/api/cabinet/services")
    assert len(listed2.json()["services"]) == 1

    home = await client.get("/api/cabinet/home")
    body = home.json()
    assert body["services_count"] == 1
    assert body["has_service"] is True
    assert body["next_step"]["key"] == "test_booking"
    assert body["next_step"]["external"] is True
    assert body["next_step"]["href"] == body["public_url"]


@pytest.mark.asyncio
async def test_cabinet_appointments_list_empty(api_client):
    client = api_client
    auth = await _register(client)
    r = await client.get("/api/cabinet/appointments")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["business_id"] == auth["business_id"]
    assert body["role"] == "owner"
    assert body["appointments"] == []
    assert "/b/" in body["public_url"]


async def _register_named(
    client: AsyncClient, *, email: str, business_name: str, full_name: str
) -> dict:
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "secret12",
            "full_name": full_name,
            "business_name": business_name,
        },
    )
    assert reg.status_code == 200, reg.text
    body = reg.json()
    assert body["csrf_token"]
    assert body["business_id"] is not None
    return body


@pytest_asyncio.fixture
async def dual_cabinet_clients(tmp_path):
    """Two cookie jars on one app/DB — T-Cabinet-A≠B isolation."""
    set_platform_cache({})
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'spa_cabinet_ab.db'}", future=True
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def override_get_db():
        async with Session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with (
        AsyncClient(
            transport=transport, base_url="http://test", follow_redirects=False
        ) as client_a,
        AsyncClient(
            transport=transport, base_url="http://test", follow_redirects=False
        ) as client_b,
    ):
        yield client_a, client_b
    app.dependency_overrides.clear()
    await engine.dispose()
    set_platform_cache({})


@pytest.mark.asyncio
async def test_t_cabinet_a_ne_b_cannot_read_or_mutate(dual_cabinet_clients):
    """T-Cabinet-A≠B: user A never sees/mutates user B cabinet via /api/cabinet/*."""
    client_a, client_b = dual_cabinet_clients
    suffix = uuid.uuid4().hex[:8]
    auth_a = await _register_named(
        client_a,
        email=f"owner.a.{suffix}@example.com",
        business_name=f"Салон А {suffix}",
        full_name="Owner A",
    )
    auth_b = await _register_named(
        client_b,
        email=f"owner.b.{suffix}@example.com",
        business_name=f"Салон Б {suffix}",
        full_name="Owner B",
    )
    bid_a = auth_a["business_id"]
    bid_b = auth_b["business_id"]
    assert bid_a != bid_b

    # Seed distinct services for each tenant.
    created_a = await client_a.post(
        "/api/cabinet/services",
        json={"name": f"Послуга-А-{suffix}", "price": "100", "duration_minutes": 30},
        headers={"Origin": "http://test", "X-CSRF-Token": auth_a["csrf_token"]},
    )
    assert created_a.status_code == 200, created_a.text
    svc_a_id = created_a.json()["service"]["id"]

    created_b = await client_b.post(
        "/api/cabinet/services",
        json={"name": f"Послуга-Б-{suffix}", "price": "200", "duration_minutes": 45},
        headers={"Origin": "http://test", "X-CSRF-Token": auth_b["csrf_token"]},
    )
    assert created_b.status_code == 200, created_b.text
    svc_b_id = created_b.json()["service"]["id"]
    assert svc_a_id != svc_b_id

    # --- Read isolation: home / services / appointments ---
    for client, own_bid, own_name, foreign_bid, foreign_svc, foreign_name in (
        (
            client_a,
            bid_a,
            f"Послуга-А-{suffix}",
            bid_b,
            svc_b_id,
            f"Послуга-Б-{suffix}",
        ),
        (
            client_b,
            bid_b,
            f"Послуга-Б-{suffix}",
            bid_a,
            svc_a_id,
            f"Послуга-А-{suffix}",
        ),
    ):
        # Even with foreign business_id query — must stay on own tenant.
        home = await client.get(
            "/api/cabinet/home",
            params={"business_id": foreign_bid},
            headers={"Accept": "application/json"},
        )
        assert home.status_code == 200, home.text
        home_body = home.json()
        assert home_body["business_id"] == own_bid
        assert home_body["business_id"] != foreign_bid
        assert foreign_name not in home.text
        assert "/b/" in home_body["public_url"]
        # Own slug only — foreign business name must not leak.
        assert home_body["business_name"] != (
            f"Салон Б {suffix}" if own_bid == bid_a else f"Салон А {suffix}"
        )

        services = await client.get(
            "/api/cabinet/services",
            params={"business_id": foreign_bid},
        )
        assert services.status_code == 200, services.text
        svc_body = services.json()
        assert svc_body["business_id"] == own_bid
        names = [s["name"] for s in svc_body["services"]]
        ids = [s["id"] for s in svc_body["services"]]
        assert own_name in names
        assert foreign_name not in names
        assert foreign_svc not in ids
        assert foreign_name not in services.text

        appts = await client.get(
            "/api/cabinet/appointments",
            params={"business_id": foreign_bid},
        )
        assert appts.status_code == 200, appts.text
        appt_body = appts.json()
        assert appt_body["business_id"] == own_bid
        assert appt_body["business_id"] != foreign_bid
        assert foreign_name not in appts.text
        for appt in appt_body["appointments"]:
            assert foreign_name not in (appt.get("service_name") or "")

    # --- Mutate isolation: A cannot switch into B; create stays on A ---
    switch = await client_a.post(
        "/app/projects/switch",
        data={"business_id": str(bid_b)},
        headers={"Origin": "http://test"},
    )
    # Form switcher redirects; must not grant B's cabinet.
    assert switch.status_code in (302, 303, 403, 404)
    home_after = await client_a.get("/api/cabinet/home")
    assert home_after.status_code == 200
    assert home_after.json()["business_id"] == bid_a
    assert home_after.json()["business_id"] != bid_b

    mutate_a = await client_a.post(
        "/api/cabinet/services",
        json={
            "name": f"Ще-А-{suffix}",
            "price": "150",
            "duration_minutes": 40,
        },
        headers={"Origin": "http://test", "X-CSRF-Token": auth_a["csrf_token"]},
        params={"business_id": bid_b},
    )
    assert mutate_a.status_code == 200, mutate_a.text
    assert mutate_a.json()["business_id"] == bid_a
    assert mutate_a.json()["service"]["name"] == f"Ще-А-{suffix}"

    # B must not observe A's new service.
    listed_b = await client_b.get("/api/cabinet/services")
    assert listed_b.status_code == 200
    b_names = [s["name"] for s in listed_b.json()["services"]]
    assert f"Послуга-Б-{suffix}" in b_names
    assert f"Послуга-А-{suffix}" not in b_names
    assert f"Ще-А-{suffix}" not in b_names
    assert listed_b.json()["business_id"] == bid_b

    # A still only sees A services (plus the new one).
    listed_a = await client_a.get("/api/cabinet/services")
    a_names = [s["name"] for s in listed_a.json()["services"]]
    assert f"Послуга-А-{suffix}" in a_names
    assert f"Ще-А-{suffix}" in a_names
    assert f"Послуга-Б-{suffix}" not in a_names


@pytest.mark.asyncio
async def test_cabinet_bot_masked_token_no_secret_leak(api_client):
    client = api_client
    auth = await _register(client)
    r = await client.get("/api/cabinet/bot")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["business_id"] == auth["business_id"]
    assert body["has_bot_token"] is False
    assert body["token_masked"] == ""
    raw = r.text.lower()
    assert "webhook_secret" not in raw
    assert ":aa" not in raw  # no raw-looking token fragments required


@pytest.mark.asyncio
async def test_cabinet_billing_summary_owner(api_client):
    client = api_client
    auth = await _register(client)
    r = await client.get("/api/cabinet/billing")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["business_id"] == auth["business_id"]
    assert body["role"] == "owner"
    assert body["plan_name"]
    assert body["status_label"]
    assert isinstance(body["plans"], list) and len(body["plans"]) >= 1
    assert "password_hash" not in r.text.lower()
