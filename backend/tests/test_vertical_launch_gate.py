"""Appointments-only product launch: shop/hospitality gated with «скоро»."""

from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.security import hash_password
from app.db.base import Base
from app.db.models import Business, User
from app.db.session import get_db
from app.main import create_app
from app.services.onboarding import create_business_for_user
from app.services.platform import set_platform_cache
from app.services.vertical import (
    COMING_SOON_MODE_MESSAGE,
    MODE_CHOICES,
    coerce_launchable_mode,
    is_mode_launchable,
    mode_switch_allowed,
)


def test_mode_choices_are_appointments_only():
    assert [c[0] for c in MODE_CHOICES] == ["appointments"]
    assert is_mode_launchable("appointments")
    assert not is_mode_launchable("shop")
    assert not is_mode_launchable("hospitality")
    assert coerce_launchable_mode("shop") == "appointments"
    assert coerce_launchable_mode("hospitality") == "appointments"
    assert mode_switch_allowed(current="appointments", target="shop") is False
    assert mode_switch_allowed(current="shop", target="shop") is True
    assert mode_switch_allowed(current="shop", target="appointments") is True


@pytest_asyncio.fixture
async def owner_client(tmp_path):
    set_platform_cache({})
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'gate.db'}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def override_get_db():
        async with Session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db

    async with Session() as session:
        user = User(
            email="gate@openslot.test",
            password_hash=hash_password("supersecret"),
            full_name="Власник",
        )
        session.add(user)
        await session.flush()
        await create_business_for_user(session, user, name="Студія Gate", mode="appointments")
        await session.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=False
    ) as client:
        login = await client.post(
            "/auth/login",
            data={"email": "gate@openslot.test", "password": "supersecret"},
        )
        assert login.status_code == 302
        yield client, Session

    app.dependency_overrides.clear()
    await engine.dispose()
    set_platform_cache({})


@pytest.mark.asyncio
async def test_settings_blocks_switch_to_shop(owner_client):
    client, Session = owner_client
    r = await client.post(
        "/app/settings",
        data={
            "name": "Студія Gate",
            "mode": "shop",
            "phone": "",
            "address": "",
            "instagram_url": "",
            "about": "",
            "cancellation_policy": "",
            "prepay_note": "",
            "table_count": "0",
        },
    )
    assert r.status_code in (302, 303)
    async with Session() as session:
        biz = (await session.execute(select(Business))).scalar_one()
        assert biz.mode == "appointments"
    page = await client.get("/app/settings")
    assert page.status_code == 200
    assert "скоро" in page.text.lower() or COMING_SOON_MODE_MESSAGE[:20] in page.text


@pytest.mark.asyncio
async def test_appointments_cabinet_hides_catalog_modules(owner_client):
    client, _Session = owner_client
    home = await client.get("/app", headers={"Accept": "text/html"})
    assert home.status_code == 200
    assert 'id="root"' in home.text
    # SPA shell has no shop module links in index HTML
    assert 'href="/app/products"' not in home.text
    assert 'href="/app/orders"' not in home.text
    products = await client.get("/app/products", follow_redirects=False)
    assert products.status_code == 302
    assert products.headers["location"] == "/app"
    orders = await client.get("/app/orders", follow_redirects=False)
    assert orders.status_code == 302
    assert orders.headers["location"] == "/app"


@pytest.mark.asyncio
async def test_register_page_and_masters_cta_truth():
    app = create_app()
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://test", follow_redirects=False) as client,
    ):
        reg = await client.get("/auth/register")
        masters = await client.get("/use-cases/masters")
        shops = await client.get("/use-cases/shops")
        landing = await client.get("/")
    assert reg.status_code == 200
    assert 'id="business_mode"' not in reg.text
    assert masters.status_code == 200
    assert 'href="/auth/register"' in masters.text
    assert shops.status_code == 307
    assert shops.headers["location"] == "/use-cases/masters"
    assert "/use-cases/cafes" not in landing.text
    assert "/use-cases/shops" not in landing.text
    assert "mkt-v2-door-soon" not in landing.text
