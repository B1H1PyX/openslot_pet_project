"""Marketing vertical pages — appointments/masters only (hub purge)."""

from __future__ import annotations

import re

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app

PUBLIC_MARKETING = (
    "/",
    "/pricing",
    "/about",
    "/use-cases",
    "/use-cases/masters",
    "/contacts",
    "/migrate",
)

DISABLED_PATHS = (
    "/use-cases/cafes",
    "/use-cases/restaurants",
    "/use-cases/shops",
)


@pytest.mark.asyncio
async def test_masters_vertical_returns_200():
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/use-cases/masters")
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_disabled_verticals_redirect_to_masters():
    app = create_app()
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://test", follow_redirects=False) as client,
    ):
        for path in DISABLED_PATHS:
            r = await client.get(path)
            assert r.status_code == 307, path
            assert r.headers["location"] == "/use-cases/masters", path


@pytest.mark.asyncio
async def test_use_cases_hub_masters_only():
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/use-cases")
    assert r.status_code == 200
    cards = re.findall(r'data-vertical="([^"]+)"', r.text)
    assert cards == ["masters"]
    assert "/use-cases/cafes" not in r.text
    assert "/use-cases/restaurants" not in r.text
    assert "/use-cases/shops" not in r.text
    assert "скоро" not in r.text.lower()


@pytest.mark.asyncio
async def test_landing_masters_door_only_no_soon_verticals():
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/")
    assert r.status_code == 200
    assert "/use-cases/masters" in r.text
    assert "/use-cases/cafes" not in r.text
    assert "/use-cases/restaurants" not in r.text
    assert "/use-cases/shops" not in r.text
    assert "mkt-v2-door-soon" not in r.text
    doors = r.text[r.text.find('id="doors"') : r.text.find('id="builder-teaser"')]
    assert "Замовити" not in doors
    assert "Забронювати" not in doors
    assert "Записатись" in r.text  # sticky mock CTA on landing


@pytest.mark.asyncio
async def test_marketing_pages_have_no_order_or_reserve_cta():
    """Marketing must not push Замовити/Забронювати; booking sticky is Записатись."""
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            for path in PUBLIC_MARKETING:
                r = await client.get(path)
                assert r.status_code == 200, path
                assert "Замовити" not in r.text, path
                assert "Забронювати" not in r.text, path


@pytest.mark.asyncio
async def test_masters_vertical_has_signup_cta():
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/use-cases/masters")
    assert r.status_code == 200
    assert "Створити запис за 15 хв" in r.text
    assert 'href="/auth/register"' in r.text
