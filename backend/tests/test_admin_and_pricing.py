"""Coherence checks for the two operator-facing surfaces: /pricing and /admin.

These render the real templates against a real (temporary) database, so a broken
context variable or a renamed CSS hook fails the build instead of shipping.
"""

from __future__ import annotations

import re

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.models import (
    Bot,
    Business,
    BusinessMember,
    MemberRole,
    PlanCode,
    Subscription,
    SubscriptionStatus,
    User,
)
from app.db.session import get_db
from app.main import create_app


@pytest_asyncio.fixture
async def admin_client(tmp_path):
    db_path = tmp_path / "admin_test.db"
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
        user = User(
            email=admin_email,
            password_hash=hash_password("supersecret"),
            full_name="Оператор",
        )
        session.add(user)
        await session.flush()
        business = Business(name="Адмін Тест", slug="admintest")
        session.add(business)
        await session.flush()
        session.add(BusinessMember(business_id=business.id, user_id=user.id, role=MemberRole.owner))
        await session.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=False
    ) as client:
        r = await client.post("/auth/login", data={"email": admin_email, "password": "supersecret"})
        assert r.status_code == 302, "admin login should succeed"
        yield client

    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path",
    [
        "/admin",
        "/admin/payments",
        "/admin/businesses",
        "/admin/users",
        "/admin/tariffs",
        "/admin/acquiring",
        "/admin/settings",
    ],
)
async def test_admin_pages_render_for_admin(admin_client, path):
    r = await admin_client.get(path)
    assert r.status_code == 200, f"{path} returned {r.status_code}"
    assert "admin-shell" in r.text
    assert "admin-side-nav" in r.text


@pytest.mark.asyncio
async def test_admin_tables_use_semantic_head_and_body(admin_client):
    r = await admin_client.get("/admin/businesses")
    assert "<thead>" in r.text and "<tbody>" in r.text
    assert "Адмін Тест" in r.text


@pytest.mark.asyncio
async def test_admin_requires_admin_email():
    """A signed-out visitor is redirected to login rather than seeing admin data."""
    app = create_app()
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://test", follow_redirects=False) as client,
    ):
        r = await client.get("/admin")
    assert r.status_code == 302
    assert r.headers["location"] == "/auth/login"


@pytest.mark.asyncio
async def test_pricing_shows_builder_presets_and_contact_only_business():
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/pricing")
    assert r.status_code == 200
    body = r.text

    # Primary offer is trial + builder; #builder is an honest SKU price table.
    assert "Збери свій OpenSlot" in body
    assert 'id="builder"' in body
    assert "Ціни опцій" in body
    assert "Зібрати після реєстрації" in body
    assert "не інтерактивний конструктор" in body
    assert "0 грн назавжди" not in body
    assert "назавжди" not in body
    assert "Start" not in body  # no Start forever column/copy on /pricing
    from app.services.subscription_builder import min_price_uah

    floor = min_price_uah()
    assert floor >= 199
    assert str(floor) in body
    assert re.search(r"від\s+" + re.escape(str(floor)) + r"\s*грн", body)
    assert "від  грн" not in body and "від грн" not in body
    assert "повний trial" in body or "пробний період вашої збірки" in body
    assert "price-grid-4" not in body
    assert body.count("mkt-v2-preset") >= 3
    assert "plan-enterprise" in body
    assert "Індивідуально" in body
    # Jinja escapes the apostrophe in «Зв'язатися з нами».
    assert "язатися з нами" in body
    assert "Найпопулярніший" not in body
    assert "0% з запису" in body
    assert "Що входить" in body
    assert "набір Pro" not in body and "набору Pro" not in body
    assert "готовий набір" in body
    for name in ("Basic", "Pro", "Plus", "Business"):
        assert name in body


@pytest.mark.asyncio
async def test_pricing_comparison_table_covers_every_plan():
    from app.services.plans import list_plans, plan_comparison_rows

    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/pricing")
    body = r.text

    rows = plan_comparison_rows()
    assert rows, "comparison table must not be empty"
    public_codes = {p.code for p in list_plans() if p.code != "start"}
    for row in rows:
        assert row["label"] in body
        # every public plan needs a value; Start is intentionally omitted on /pricing
        assert set(row["by_plan"]) == public_codes
        assert "start" not in row["by_plan"]
    assert "Start" not in body

    assert "compare-sticky-col" in body
    assert "compare-featured" not in body  # Pro is not featured as primary price column

    # Regression guard: comparison cells must actually render a value (✓ / — / text),
    # not just an empty <td>. This previously broke silently because `row.values` in
    # Jinja resolves to dict.values (the built-in method) instead of the "values" key.
    assert body.count("compare-yes") >= len(list_plans())
    empty_cells = re.findall(r"<td[^>]*>\s*</td>", body)
    assert not empty_cells, f"comparison table has empty cells: {len(empty_cells)}"


@pytest.mark.asyncio
async def test_admin_can_update_plan_prices(admin_client):
    r = await admin_client.post(
        "/admin/tariffs",
        data={
            "price_start": "0",
            "price_basic": "411",
            "price_pro": "799",
            "price_plus": "1299",
            "price_business_from": "2499",
            "addon_text": "50",
            "addon_miniapp": "150",
            "addon_both": "250",
            "start_max_services": "1",
            "basic_max_services": "5",
            "pro_max_services": "15",
            "plus_max_services": "40",
            "start_max_products": "8",
            "basic_max_products": "40",
            "pro_max_products": "150",
            "plus_max_products": "400",
            "trial_days": "14",
            "referral_trial_days": "30",
            "annual_months_free": "2",
        },
    )
    assert r.status_code == 302
    pricing = await admin_client.get("/pricing")
    assert pricing.status_code == 200
    assert "411" in pricing.text
    from app.services.platform import set_platform_cache

    set_platform_cache({})


@pytest_asyncio.fixture
async def admin_ops_client(tmp_path):
    """Admin session with a business that has subscription + active bot token."""
    from datetime import timedelta

    from app.core.security import utcnow

    db_path = tmp_path / "admin_ops.db"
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
        user = User(
            email=admin_email,
            password_hash=hash_password("supersecret"),
            full_name="Оператор",
        )
        session.add(user)
        await session.flush()
        business = Business(name="Салон Опера", slug="salon-opera", is_active=True)
        session.add(business)
        await session.flush()
        session.add(BusinessMember(business_id=business.id, user_id=user.id, role=MemberRole.owner))
        session.add(
            Subscription(
                business_id=business.id,
                status=SubscriptionStatus.trialing,
                trial_ends_at=utcnow() + timedelta(days=10),
                plan_code=PlanCode.pro.value,
                price_uah=799,
            )
        )
        session.add(
            Bot(
                business_id=business.id,
                token="123456789:AAHsecretTokenValueForTestsOnly",
                username="opera_bot",
                is_active=True,
                webhook_mode=True,
                webhook_secret="whsec_test",
            )
        )
        await session.commit()
        biz_id = business.id

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=False
    ) as client:
        r = await client.post("/auth/login", data={"email": admin_email, "password": "supersecret"})
        assert r.status_code == 302, "admin login should succeed"
        client.biz_id = biz_id  # type: ignore[attr-defined]
        client.Session = Session  # type: ignore[attr-defined]
        yield client

    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_admin_home_shows_ops_metrics(admin_ops_client):
    r = await admin_ops_client.get("/admin")
    assert r.status_code == 200
    assert "Активні боти" in r.text
    assert "Користувачі" in r.text
    # one active bot seeded
    assert ">1<" in r.text or 'stat-value">1<' in r.text


@pytest.mark.asyncio
async def test_admin_business_detail_masks_token_and_shows_counts(admin_ops_client):
    biz_id = admin_ops_client.biz_id
    r = await admin_ops_client.get(f"/admin/businesses/{biz_id}")
    assert r.status_code == 200
    assert "123456789:***" in r.text
    assert "AAHsecretTokenValueForTestsOnly" not in r.text
    assert "whsec_test" not in r.text
    assert "Товари" in r.text
    assert "Записи" in r.text
    assert "Примусово відключити бота" in r.text
    assert "CRM увімкнено" in r.text


@pytest.mark.asyncio
async def test_admin_can_change_plan_status_and_toggles(admin_ops_client):
    biz_id = admin_ops_client.biz_id
    r = await admin_ops_client.post(
        f"/admin/businesses/{biz_id}",
        data={
            "plan_code": "basic",
            "status": "active",
            "bot_channel": "none",
            # is_active omitted -> deactivate
            "crm_enabled": "on",
            "require_channel_sub": "on",
        },
    )
    assert r.status_code == 302
    assert r.headers["location"] == f"/admin/businesses/{biz_id}"

    async with admin_ops_client.Session() as session:
        biz = await session.get(Business, biz_id)
        assert biz is not None
        assert biz.is_active is False
        assert biz.crm_enabled is True
        assert biz.require_channel_sub is True
        sub = (
            await session.execute(select(Subscription).where(Subscription.business_id == biz_id))
        ).scalar_one()
        assert sub.plan_code == "basic"
        assert sub.status.value == "active"


@pytest.mark.asyncio
async def test_admin_force_disconnect_bot_clears_token(admin_ops_client, monkeypatch):
    called = {"n": 0}

    async def fake_delete(token: str, *, timeout: int = 10) -> bool:
        called["n"] += 1
        called["token"] = token
        return True

    monkeypatch.setattr("app.api.admin.delete_webhook_for_bot", fake_delete)

    biz_id = admin_ops_client.biz_id
    r = await admin_ops_client.post(f"/admin/businesses/{biz_id}/disconnect-bot")
    assert r.status_code == 302
    assert called["n"] == 1
    assert called["token"].startswith("123456789:")

    async with admin_ops_client.Session() as session:
        bot = (await session.execute(select(Bot).where(Bot.business_id == biz_id))).scalar_one()
        assert bot.token == ""
        assert bot.username == ""
        assert bot.is_active is False
        assert bot.webhook_mode is False
        assert bot.webhook_secret == ""

    detail = await admin_ops_client.get(f"/admin/businesses/{biz_id}")
    assert detail.status_code == 200
    assert "123456789:***" not in detail.text
    assert "Примусово відключити бота" not in detail.text


@pytest.mark.asyncio
async def test_admin_search_businesses_by_email_and_plan(admin_ops_client):
    admin_email = sorted(get_settings().admin_email_set)[0]
    by_email = await admin_ops_client.get(f"/admin/businesses?q={admin_email}")
    assert by_email.status_code == 200
    assert "Салон Опера" in by_email.text

    by_plan = await admin_ops_client.get("/admin/businesses?plan=pro")
    assert by_plan.status_code == 200
    assert "Салон Опера" in by_plan.text

    by_wrong_plan = await admin_ops_client.get("/admin/businesses?plan=start")
    assert by_wrong_plan.status_code == 200
    assert "Салон Опера" not in by_wrong_plan.text

    by_slug = await admin_ops_client.get("/admin/businesses?q=salon-opera")
    assert by_slug.status_code == 200
    assert "Салон Опера" in by_slug.text
