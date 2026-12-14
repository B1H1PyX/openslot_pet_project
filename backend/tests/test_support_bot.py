"""Platform support bot: public link rendering, webhook fail-closed, handler smoke, admin-only inbox."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, get_settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.models import Business, BusinessMember, MemberRole, SupportMessage, User
from app.db.session import get_db
from app.main import create_app
from app.services.platform import (
    resolve_support_telegram_url,
    resolve_support_telegram_username,
    set_platform_cache,
)


@pytest.fixture(autouse=True)
def _clear_platform_cache():
    set_platform_cache({})
    yield
    set_platform_cache({})


def test_support_link_from_username_settings():
    s = Settings(
        _env_file=None,
        support_bot_username="OpenSlotSupport",
        contact_telegram="https://t.me/legacy_ignore",
    )
    assert s.support_bot_username == "OpenSlotSupport"
    set_platform_cache({"support_telegram_username": "OpenSlotSupport"})
    assert resolve_support_telegram_username() == "OpenSlotSupport"
    assert resolve_support_telegram_url() == "https://t.me/OpenSlotSupport"


def test_support_link_from_admin_platform_override():
    set_platform_cache({"support_telegram_username": "CustomSupportUA"})
    assert resolve_support_telegram_url() == "https://t.me/CustomSupportUA"


def test_admin_status_asks_for_token_when_empty(monkeypatch):
    from app.bot import support as support_mod

    monkeypatch.setattr(support_mod, "support_bot_token", lambda: "")
    monkeypatch.setattr(
        support_mod, "get_runtime_status", lambda: {"running": False, "mode": "", "error": ""}
    )
    status = support_mod.support_bot_admin_status()
    assert status["state"] == "offline"
    assert "додайте токен" in status["detail"]
    assert status["has_token"] is False
    assert "token" not in status or status.get("token_masked") == ""


def test_env_example_documents_support_bot():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[2] / ".env.example").read_text(encoding="utf-8")
    assert "SUPPORT_BOT_TOKEN=" in text
    assert "SUPPORT_BOT_USERNAME=OpenSlotSupport" in text
    assert "SUPPORT_BOT_WEBHOOK_SECRET=" in text


def test_faq_and_dispatcher_smoke():
    from app.bot.support import (
        FAQ_ANSWERS,
        FAQ_PAYMENT,
        FAQ_PRICING,
        FAQ_START,
        build_support_dispatcher,
    )

    assert FAQ_START in FAQ_ANSWERS
    assert FAQ_PRICING in FAQ_ANSWERS
    assert FAQ_PAYMENT in FAQ_ANSWERS
    dp = build_support_dispatcher()
    assert dp is not None


@pytest.mark.asyncio
async def test_support_webhook_fail_closed_without_secret(monkeypatch):
    from app.api import telegram_webhook as wh
    from app.bot import support as support_mod

    monkeypatch.setattr(support_mod, "support_bot_token", lambda: "123:TEST")
    monkeypatch.setattr(support_mod, "support_webhook_secret", lambda: "")
    wh.reset_dispatcher_cache()

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.post("/telegram/webhook/support", json={"update_id": 1})
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_support_webhook_rejects_wrong_secret(monkeypatch):
    from app.api import telegram_webhook as wh
    from app.bot import support as support_mod

    monkeypatch.setattr(support_mod, "support_bot_token", lambda: "123:TEST")
    monkeypatch.setattr(support_mod, "support_webhook_secret", lambda: "correct-secret")
    wh.reset_dispatcher_cache()

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.post(
            "/telegram/webhook/support",
            json={"update_id": 1},
            headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
        )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_support_webhook_accepts_valid_secret(monkeypatch):
    from app.api import telegram_webhook as wh
    from app.bot import support as support_mod

    monkeypatch.setattr(support_mod, "support_bot_token", lambda: "123:TESTTOKEN")
    monkeypatch.setattr(support_mod, "support_webhook_secret", lambda: "correct-secret")

    # Avoid real Telegram network: stub feed_webhook_update path.
    fake_bot = MagicMock()
    fake_dp = MagicMock()
    fake_dp.feed_webhook_update = AsyncMock()
    monkeypatch.setattr(wh, "_get_or_build_support_dispatcher", lambda token: (fake_bot, fake_dp))
    wh.reset_dispatcher_cache()

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.post(
            "/telegram/webhook/support",
            json={"update_id": 42},
            headers={"X-Telegram-Bot-Api-Secret-Token": "correct-secret"},
        )
    assert r.status_code == 200
    assert r.json() == {"ok": True}
    fake_dp.feed_webhook_update.assert_awaited()


@pytest_asyncio.fixture
async def clients_tenant_and_admin(tmp_path, monkeypatch):
    db_path = tmp_path / "support_inbox.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def override_get_db():
        async with Session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db

    admin_email = sorted(get_settings().admin_email_set)[0]
    async with Session() as session:
        admin = User(
            email=admin_email,
            password_hash=hash_password("supersecret"),
            full_name="Адмін",
        )
        tenant = User(
            email="tenant@example.com",
            password_hash=hash_password("supersecret"),
            full_name="Орендар",
        )
        session.add_all([admin, tenant])
        await session.flush()
        business = Business(name="Tenant Biz", slug="tenantbiz")
        session.add(business)
        await session.flush()
        session.add(
            BusinessMember(business_id=business.id, user_id=tenant.id, role=MemberRole.owner)
        )
        session.add(
            SupportMessage(
                telegram_user_id=1,
                telegram_username="guest",
                full_name="Гість",
                text="Допоможіть з оплатою",
                kind="message",
            )
        )
        await session.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=False
    ) as client:
        yield client, admin_email

    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_support_inbox_admin_ok_tenant_403(clients_tenant_and_admin):
    client, admin_email = clients_tenant_and_admin

    # Tenant login → 403 on inbox
    r = await client.post(
        "/auth/login", data={"email": "tenant@example.com", "password": "supersecret"}
    )
    assert r.status_code == 302
    denied = await client.get("/admin/support")
    assert denied.status_code == 403

    await client.post("/auth/logout")
    r = await client.post("/auth/login", data={"email": admin_email, "password": "supersecret"})
    assert r.status_code == 302
    ok = await client.get("/admin/support")
    assert ok.status_code == 200
    assert "Допоможіть з оплатою" in ok.text
    assert "123:" not in ok.text  # no raw token material
    assert ":***" in ok.text or "додайте токен" in ok.text or "@" in ok.text


@pytest.mark.asyncio
async def test_contacts_and_marketing_render_support_link(tmp_path):
    db_path = tmp_path / "mkt.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def override_get_db():
        async with Session() as session:
            yield session

    set_platform_cache({"support_telegram_username": "CustomSupportUA"})
    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        contacts = await client.get("/contacts")
        assert contacts.status_code == 200
        assert "https://t.me/CustomSupportUA" in contacts.text
        assert "Написати в підтримку" in contacts.text
        # Must use admin SUPPORT username — never a hardcoded dead URL.
        assert "https://t.me/OpenSlotSupport" not in contacts.text
        assert "назавжди" not in contacts.text
        # Token must never appear in HTML
        assert ":TEST" not in contacts.text
        assert "bot_token" not in contacts.text.lower()

        home = await client.get("/")
        assert home.status_code == 200
        assert "Написати в підтримку" in home.text
        assert "https://t.me/CustomSupportUA" in home.text
        assert "https://t.me/OpenSlotSupport" not in home.text
        # Landing sticky / marketing chrome shares the same support URL.
        assert 'href="https://t.me/CustomSupportUA"' in home.text

    app.dependency_overrides.clear()
    await engine.dispose()
