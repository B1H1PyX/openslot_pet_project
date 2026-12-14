"""Activation next-step on owner home: first value by mode, no billing CTA while incomplete."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.services.home import activation_steps, polish_checklist
from app.services.platform import set_platform_cache


def _biz(*, mode: str, slug: str = "demo"):
    return SimpleNamespace(
        mode=mode,
        slug=slug,
        business_type="beauty",
        cancellation_policy="",
        prepay_note="",
    )


def test_appointments_activation_leads_to_test_booking():
    steps = activation_steps(
        _biz(mode="appointments"),
        has_service=False,
        has_products=False,
        has_schedule=True,
        bot_connected=False,
        has_first_booking=False,
        has_first_order=False,
        resources_count=1,
    )
    assert [s["key"] for s in steps] == ["service", "test_booking", "bot"]
    next_step = next(s for s in steps if not s["done"])
    assert next_step["key"] == "service"
    assert "тестовий запис" in next_step["hint"]

    steps2 = activation_steps(
        _biz(mode="appointments"),
        has_service=True,
        has_products=False,
        has_schedule=True,
        bot_connected=False,
        has_first_booking=False,
        has_first_order=False,
        resources_count=1,
    )
    next_step = next(s for s in steps2 if not s["done"])
    assert next_step["key"] == "test_booking"
    assert next_step["href"] == "/b/demo"
    assert "тестовий" in next_step["title"].lower()


def test_shop_activation_product_then_order():
    steps = activation_steps(
        _biz(mode="shop", slug="shop1"),
        has_service=False,
        has_products=False,
        has_schedule=True,
        bot_connected=False,
        has_first_booking=False,
        has_first_order=False,
        resources_count=1,
    )
    assert [s["key"] for s in steps] == ["catalog", "test_order", "bot"]
    assert steps[0]["cta"] == "Додати товар"


def test_hospitality_activation_resource_then_slot():
    steps = activation_steps(
        _biz(mode="hospitality", slug="cafe1"),
        has_service=False,
        has_products=False,
        has_schedule=False,
        bot_connected=False,
        has_first_booking=False,
        has_first_order=False,
        resources_count=0,
    )
    assert steps[0]["key"] == "resource"
    assert steps[2]["key"] == "test_slot"


def test_polish_checklist_is_secondary_not_billing():
    polish = polish_checklist(
        _biz(mode="appointments"),
        has_service=True,
        has_products=False,
        has_schedule=True,
        bot_connected=False,
        portfolio_count=0,
        rating_count=0,
    )
    keys = [s["key"] for s in polish]
    assert "bot" not in keys
    assert "test_booking" not in keys
    hrefs = " ".join(s["href"] for s in polish)
    assert "/app/billing" not in hrefs


@pytest_asyncio.fixture
async def fresh_client(tmp_path):
    set_platform_cache({})
    db_path = tmp_path / "act.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", future=True)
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
async def test_register_home_shows_appointments_activation_not_billing(fresh_client):
    """After SPA cutover, activation lives in /api/cabinet/home (not Jinja HTML)."""
    client = fresh_client
    r = await client.post(
        "/auth/register",
        data={
            "email": "master@openslot.test",
            "password": "supersecret",
            "full_name": "Майстер",
            "business_name": "Студія Нігтів",
            "business_mode": "appointments",
        },
    )
    assert r.status_code == 302
    assert r.headers["location"] == "/app"
    spa = await client.get("/app", headers={"Accept": "text/html"})
    assert spa.status_code == 200
    assert 'id="root"' in spa.text
    home = await client.get("/api/cabinet/home")
    assert home.status_code == 200, home.text
    body = home.json()
    assert body["next_step"]["key"] == "service"
    assert body["next_step"]["href"] == "/app/services"
    assert "billing" not in (body["next_step"].get("href") or "")
    assert body["mode"] == "appointments"


@pytest.mark.asyncio
async def test_auth_pages_share_studio_soft_shell():
    """SPA cutover: /auth HTML is React index (CSS classes live in JS bundle)."""
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            login = await client.get("/auth/login")
            register = await client.get("/auth/register")
    assert login.status_code == 200 and register.status_code == 200
    for body in (login.text, register.text):
        assert 'id="root"' in body
        assert "/assets/" in body


@pytest.mark.asyncio
async def test_register_forces_appointments_when_shop_posted(fresh_client):
    """Shop/hospitality are «скоро» — POST mode is coerced to appointments."""
    client = fresh_client
    r = await client.post(
        "/auth/register",
        data={
            "email": "shoptry@openslot.test",
            "password": "supersecret",
            "full_name": "Спроба",
            "business_name": "Бутик Спроба",
            "business_mode": "shop",
        },
    )
    assert r.status_code == 302
    home = await client.get("/api/cabinet/home")
    assert home.status_code == 200, home.text
    body = home.json()
    assert body["mode"] == "appointments"
    assert body["next_step"]["key"] == "service"
    assert "/products" not in (body["next_step"].get("href") or "")


@pytest.mark.asyncio
async def test_register_form_has_no_shop_hospitality_picker():
    """SPA register is appointments-only — no shop/HoReCa mode picker in HTML shell."""
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/auth/register")
    assert r.status_code == 200
    assert 'id="root"' in r.text
    assert "Інтернет-магазин" not in r.text
    assert "Кафе / ресторан" not in r.text
