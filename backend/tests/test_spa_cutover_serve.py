"""SPA cutover: FastAPI serves frontend/dist for SPA-owned /app and /auth HTML."""

from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.spa_static import SPA_INDEX, spa_ready
from app.main import create_app


@pytest.mark.asyncio
async def test_spa_index_present_for_cutover():
    assert spa_ready(), f"missing SPA build at {SPA_INDEX} — run npm run build"
    html = SPA_INDEX.read_text(encoding="utf-8")
    assert 'id="root"' in html
    assert "/assets/" in html


@pytest.mark.asyncio
async def test_app_and_auth_serve_react_index_not_jinja():
    assert spa_ready()
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            for path in (
                "/app",
                "/app/bot",
                "/app/billing",
                "/app/services",
                "/auth/login",
                "/auth/register",
            ):
                r = await client.get(path, headers={"Accept": "text/html"})
                assert r.status_code == 200, path
                body = r.text
                assert 'id="root"' in body, path
                assert "/assets/" in body, path
                assert "app-home-next-step" not in body
                assert "project-switcher" not in body
                assert 'name="business_mode"' not in body

            # Unmatched shop path still goes to Jinja auth redirect (not SPA index)
            products = await client.get(
                "/app/products", follow_redirects=False, headers={"Accept": "text/html"}
            )
            assert products.status_code == 302
            assert "/auth/login" in products.headers.get("location", "")


@pytest.mark.asyncio
async def test_assets_mounted_from_dist():
    assert spa_ready()
    assets = Path(SPA_INDEX).parent / "assets"
    js = next(assets.glob("index-*.js"), None)
    assert js is not None
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get(f"/assets/{js.name}")
            assert r.status_code == 200
            assert len(r.content) > 100


@pytest.mark.asyncio
async def test_css_full_width_main_pane():
    """Cabinet content uses full main pane (no 720px column)."""
    assert spa_ready()
    css = next((Path(SPA_INDEX).parent / "assets").glob("index-*.css"))
    text = css.read_text(encoding="utf-8")
    assert "max-width:720px" not in text.replace(" ", "")
    assert "max-width: none" in text or "max-width:none" in text
    assert ".app-main{width:100%" in text.replace(" ", "") or "width:100%" in text
