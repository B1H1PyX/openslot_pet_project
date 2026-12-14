"""T-Admin-2/3/7/8/9: platform admin control, AuthZ, audit, UTF-8, bot mask."""

from __future__ import annotations

from datetime import timedelta

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.security import hash_password, utcnow
from app.core.textutil import repair_utf8_mojibake
from app.db.base import Base
from app.db.models import (
    AdminAuditEvent,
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

ADMIN_PATHS = [
    "/admin",
    "/admin/payments",
    "/admin/businesses",
    "/admin/users",
    "/admin/tariffs",
    "/admin/acquiring",
    "/admin/settings",
    "/admin/support",
]


@pytest_asyncio.fixture
async def admin_world(tmp_path):
    db_path = tmp_path / "admin_control.db"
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
    # Double-encoded «Оксана» as stored in production bug
    mojibake = "Оксана".encode().decode("latin-1")

    async with Session() as session:
        admin = User(
            email=admin_email,
            password_hash=hash_password("supersecret"),
            full_name=mojibake,
            is_platform_admin=False,
            is_active=True,
        )
        tenant = User(
            email="tenant@example.com",
            password_hash=hash_password("supersecret"),
            full_name="Орендар",
            is_active=True,
        )
        other = User(
            email="other@example.com",
            password_hash=hash_password("supersecret"),
            full_name="Інший",
            is_active=True,
        )
        session.add_all([admin, tenant, other])
        await session.flush()
        business = Business(name="Салон Оксани", slug="salon-oksana", is_active=True)
        session.add(business)
        await session.flush()
        session.add(
            BusinessMember(business_id=business.id, user_id=tenant.id, role=MemberRole.owner)
        )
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
                token="987654321:AAHsecretTokenValueForAdminTests",
                username="oksana_salon_bot",
                is_active=True,
                webhook_mode=True,
                webhook_secret="whsec_admin",
            )
        )
        await session.commit()
        ids = {
            "admin_id": admin.id,
            "tenant_id": tenant.id,
            "other_id": other.id,
            "biz_id": business.id,
            "admin_email": admin_email,
            "slug": business.slug,
        }

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=False
    ) as client:
        yield client, Session, ids

    app.dependency_overrides.clear()
    await engine.dispose()


async def _login(client, email: str, password: str = "supersecret"):
    r = await client.post("/auth/login", data={"email": email, "password": password})
    assert r.status_code == 302, r.text[:300]
    return r


@pytest.mark.asyncio
async def test_t_admin_2_tenant_forbidden_on_all_admin(admin_world):
    client, _Session, ids = admin_world
    await _login(client, "tenant@example.com")
    for path in ADMIN_PATHS:
        r = await client.get(path)
        assert r.status_code == 403, f"{path} -> {r.status_code}"
    # mutate endpoints also 403
    r = await client.post(f"/admin/users/{ids['other_id']}/toggle")
    assert r.status_code == 403
    r = await client.post(f"/admin/businesses/{ids['biz_id']}/disconnect-bot")
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_t_admin_9_utf8_cyrillic_name_no_mojibake(admin_world):
    client, Session, ids = admin_world
    await _login(client, ids["admin_email"])
    r = await client.get("/admin")
    assert r.status_code == 200
    assert "charset=utf-8" in r.headers.get("content-type", "").lower()
    assert "Оксана" in r.text
    assert "Ð" not in r.text or "Оксана" in r.text
    # mojibake markers of the broken form should not appear as the visible name
    broken = "Оксана".encode().decode("latin-1")
    assert broken not in r.text
    assert repair_utf8_mojibake(broken) == "Оксана"

    users = await client.get("/admin/users")
    assert users.status_code == 200
    assert "Оксана" in users.text
    assert "charset=utf-8" in users.headers.get("content-type", "").lower()


@pytest.mark.asyncio
async def test_t_admin_7_toggle_grant_membership_idor(admin_world):
    client, Session, ids = admin_world
    await _login(client, ids["admin_email"])

    # cannot disable self
    r = await client.post(f"/admin/users/{ids['admin_id']}/toggle")
    assert r.status_code == 302
    async with Session() as session:
        admin = await session.get(User, ids["admin_id"])
        assert admin.is_active is True

    # deactivate other
    r = await client.post(f"/admin/users/{ids['other_id']}/toggle")
    assert r.status_code == 302
    async with Session() as session:
        other = await session.get(User, ids["other_id"])
        assert other.is_active is False
        audits = (
            (
                await session.execute(
                    select(AdminAuditEvent).where(AdminAuditEvent.action == "user.toggle_active")
                )
            )
            .scalars()
            .all()
        )
        assert audits
        assert audits[-1].admin_user_id == ids["admin_id"]
        assert audits[-1].entity_id == ids["other_id"]

    # grant platform admin via DB flag
    r = await client.post(f"/admin/users/{ids['other_id']}/platform-admin", data={"grant": "1"})
    assert r.status_code == 302
    async with Session() as session:
        other = await session.get(User, ids["other_id"])
        assert other.is_platform_admin is True

    # grant membership + role
    r = await client.post(
        f"/admin/users/{ids['other_id']}/memberships",
        data={"business_id": str(ids["biz_id"]), "role": "staff"},
    )
    assert r.status_code == 302
    async with Session() as session:
        m = (
            await session.execute(
                select(BusinessMember).where(
                    BusinessMember.user_id == ids["other_id"],
                    BusinessMember.business_id == ids["biz_id"],
                )
            )
        ).scalar_one()
        assert m.role == MemberRole.staff
        member_id = m.id

    # change role
    r = await client.post(
        f"/admin/users/{ids['other_id']}/memberships",
        data={"business_id": str(ids["biz_id"]), "role": "admin"},
    )
    assert r.status_code == 302
    async with Session() as session:
        m = await session.get(BusinessMember, member_id)
        assert m.role == MemberRole.admin

    # revoke membership
    r = await client.post(f"/admin/users/{ids['other_id']}/memberships/{member_id}/revoke")
    assert r.status_code == 302
    async with Session() as session:
        gone = await session.get(BusinessMember, member_id)
        assert gone is None

    # IDOR / missing → 404
    missing = await client.get("/admin/users/999999")
    assert missing.status_code == 404
    missing_biz = await client.get("/admin/businesses/999999")
    assert missing_biz.status_code == 404
    bad_revoke = await client.post(f"/admin/users/{ids['other_id']}/memberships/999999/revoke")
    assert bad_revoke.status_code == 404


@pytest.mark.asyncio
async def test_t_admin_8_audit_on_business_and_bot(admin_world, monkeypatch):
    client, Session, ids = admin_world
    await _login(client, ids["admin_email"])

    async def fake_delete(token: str, *, timeout: int = 10) -> bool:
        return True

    monkeypatch.setattr("app.api.admin.delete_webhook_for_bot", fake_delete)

    # deactivate business
    r = await client.post(
        f"/admin/businesses/{ids['biz_id']}",
        data={
            "plan_code": "pro",
            "status": "trialing",
            "bot_channel": "none",
            # omit is_active → deactivate
        },
    )
    assert r.status_code == 302

    # public page 404 when inactive (T-Admin-3)
    pub = await client.get(f"/b/{ids['slug']}")
    assert pub.status_code == 404

    # disconnect bot — secrets masked in HTML + audit
    detail_before = await client.get(f"/admin/businesses/{ids['biz_id']}")
    assert detail_before.status_code == 200
    assert "AAHsecretTokenValueForAdminTests" not in detail_before.text
    assert "whsec_admin" not in detail_before.text
    assert "987654321:***" in detail_before.text

    r = await client.post(f"/admin/businesses/{ids['biz_id']}/disconnect-bot")
    assert r.status_code == 302

    async with Session() as session:
        bot = (
            await session.execute(select(Bot).where(Bot.business_id == ids["biz_id"]))
        ).scalar_one()
        assert bot.token == ""
        assert bot.is_active is False
        events = (
            (await session.execute(select(AdminAuditEvent).order_by(AdminAuditEvent.id.asc())))
            .scalars()
            .all()
        )
        actions = [e.action for e in events]
        assert "business.update" in actions
        assert "bot.disconnect" in actions
        for e in events:
            assert e.admin_user_id == ids["admin_id"]
            assert e.created_at is not None
        disc = next(e for e in events if e.action == "bot.disconnect")
        assert "AAHsecret" not in (disc.detail or "")
        assert "987654321:***" in (disc.detail or "")


def test_repair_utf8_unit():
    broken = "Оксана".encode().decode("latin-1")
    assert repair_utf8_mojibake(broken) == "Оксана"
    assert repair_utf8_mojibake("Оксана") == "Оксана"
    assert repair_utf8_mojibake("") == ""
    assert repair_utf8_mojibake(None) == ""
