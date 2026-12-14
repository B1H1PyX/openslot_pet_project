"""Multi-tenant bot hosting: webhook route auth/dispatch and polling supervisor discovery.

OpenSlot hosts every tenant bot itself; these tests cover the pieces that make
that possible without needing a real Telegram token or network access.
"""

from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import Bot, Business
from app.db.session import get_db
from app.main import create_app
from app.services.telegram_admin import is_public_base_url


@pytest_asyncio.fixture
async def client_with_bot(tmp_path):
    db_path = tmp_path / "webhook_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def override_get_db():
        async with Session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db

    async with Session() as session:
        business = Business(name="Webhook Co", slug="webhookco")
        session.add(business)
        await session.flush()
        bot = Bot(
            business_id=business.id,
            token="123456:FAKE-TEST-TOKEN",
            username="webhookco_bot",
            is_active=True,
            webhook_secret="s3cr3t-token",
        )
        session.add(bot)
        await session.commit()
        await session.refresh(bot)
        bot_id = bot.id

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac, bot_id

    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_webhook_rejects_missing_secret(client_with_bot):
    client, bot_id = client_with_bot
    r = await client.post(f"/telegram/webhook/{bot_id}", json={"update_id": 1})
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_webhook_rejects_wrong_secret(client_with_bot):
    client, bot_id = client_with_bot
    r = await client.post(
        f"/telegram/webhook/{bot_id}",
        json={"update_id": 1},
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_webhook_accepts_correct_secret(client_with_bot):
    client, bot_id = client_with_bot
    r = await client.post(
        f"/telegram/webhook/{bot_id}",
        json={"update_id": 1},
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cr3t-token"},
    )
    assert r.status_code == 200
    assert r.json() == {"ok": True}


@pytest.mark.asyncio
async def test_webhook_unknown_bot_returns_404(client_with_bot):
    client, bot_id = client_with_bot
    r = await client.post(
        f"/telegram/webhook/{bot_id + 999}",
        json={"update_id": 1},
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cr3t-token"},
    )
    assert r.status_code == 404


def test_is_public_base_url_distinguishes_local_from_public():
    assert is_public_base_url("http://127.0.0.1:8000") is False
    assert is_public_base_url("http://localhost:8000") is False
    assert is_public_base_url("https://127.0.0.1") is False
    assert is_public_base_url("") is False
    assert is_public_base_url("https://app.openslot.example") is True


def test_should_embed_bot_polling_for_local_api_hosting():
    from app.services.telegram_admin import should_embed_bot_polling

    assert should_embed_bot_polling(base_url="http://127.0.0.1:8000", embed_flag=True) is True
    assert should_embed_bot_polling(base_url="http://127.0.0.1:8000", embed_flag=False) is False
    assert (
        should_embed_bot_polling(base_url="https://app.openslot.example", embed_flag=True) is False
    )
    assert (
        should_embed_bot_polling(base_url="https://app.openslot.example", embed_flag=False) is False
    )


@pytest.mark.asyncio
async def test_polling_supervisor_discovers_active_bots_from_db(monkeypatch):
    """Mock DB layer: supervisor should only pick up active bots with a token."""
    from app.bot import run as bot_run

    class FakeRow:
        def __init__(self, id, business_id, token, is_active):
            self.id = id
            self.business_id = business_id
            self.token = token
            self.is_active = is_active

    fake_rows = [FakeRow(1, 10, "123:abc", True)]

    class FakeResult:
        def scalars(self):
            return self

        def all(self):
            return fake_rows

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, *_args, **_kwargs):
            return FakeResult()

    monkeypatch.setattr(bot_run, "SessionLocal", lambda: FakeSession())

    bots = await bot_run.discover_active_bots()
    assert [b.token for b in bots] == ["123:abc"]
    assert [b.business_id for b in bots] == [10]
