"""Multiple projects per account, team seats by plan, and cabinet switcher."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app.core.security import hash_password
from app.db.models import (
    Business,
    BusinessMember,
    MemberRole,
    Subscription,
    SubscriptionStatus,
    User,
)
from app.services.plans import get_plan
from app.services.subscription_builder import preset_config
from app.services.wallet import get_or_create_wallet
from tests.test_expansion import shop_env  # noqa: F401


def test_plan_limits_projects_and_members():
    start = get_plan("start")
    basic = get_plan("basic")
    pro = get_plan("pro")
    plus = get_plan("plus")
    business = get_plan("business")
    assert start.max_projects == 1
    assert start.max_members == 1
    assert basic.max_projects == 1
    assert basic.max_members == 1
    assert pro.max_projects == 2
    assert pro.max_members == 3
    assert plus.max_projects == 5
    assert plus.max_members == 6
    assert business.max_projects == 20
    assert business.max_members == 21


@pytest.mark.asyncio
async def test_home_shows_project_switcher_and_team_nav(shop_env):
    """SPA owns /app home — business context via /api/auth/me; projects nav still Jinja."""
    client, _ = shop_env
    home = await client.get("/app", headers={"Accept": "text/html"})
    assert home.status_code == 200
    assert 'id="root"' in home.text
    me = await client.get("/api/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert body["authenticated"] is True
    assert body["role"] == "owner"
    names = [b["name"] for b in body.get("businesses") or []]
    assert "Бутик Тест" in names
    projects = await client.get("/app/projects")
    assert projects.status_code == 200
    assert "Проєкти" in projects.text or "проєкт" in projects.text.lower()


@pytest.mark.asyncio
async def test_trial_owner_can_create_and_switch_project(shop_env):
    """Builder base is 1 project; account addon «Додатковий проєкт» unlocks more."""
    client, Session = shop_env

    blocked = await client.get("/app/projects")
    assert blocked.status_code == 200
    assert "Додатковий проєкт" in blocked.text or "Підвищити тариф" in blocked.text
    assert "Створити проєкт" not in blocked.text

    async with Session() as session:
        owner = (
            await session.execute(select(User).where(User.email == "owner@shop.test"))
        ).scalar_one_or_none()
        if owner is None:
            # shop_env OWNER_EMAIL from test_expansion
            from tests.test_expansion import OWNER_EMAIL

            owner = (
                await session.execute(select(User).where(User.email == OWNER_EMAIL))
            ).scalar_one()
        wallet = await get_or_create_wallet(session, owner.id)
        wallet.account_addons = {"extra_project": 1}
        await session.commit()

    page = await client.get("/app/projects")
    assert page.status_code == 200
    assert "Створити проєкт" in page.text
    assert 'name="name"' in page.text

    created = await client.post(
        "/app/projects",
        data={"name": "Друга кавʼярня", "mode": "hospitality"},
    )
    assert created.status_code == 302

    async with Session() as session:
        rows = (await session.execute(select(Business))).scalars().all()
        by_name = {row.name: row for row in rows}
        assert set(by_name) == {"Бутик Тест", "Друга кавʼярня"}
        assert by_name["Друга кавʼярня"].mode == "appointments"

    me = await client.get("/api/auth/me")
    assert me.status_code == 200
    names = [b["name"] for b in me.json().get("businesses") or []]
    assert "Друга кавʼярня" in names

    async with Session() as session:
        original = (
            await session.execute(select(Business).where(Business.name == "Бутик Тест"))
        ).scalar_one()
        oid = original.id
    switched = await client.post("/app/projects/switch", data={"business_id": str(oid)})
    assert switched.status_code == 302
    me2 = await client.get("/api/auth/me")
    assert me2.json()["business_id"] == oid


@pytest.mark.asyncio
async def test_start_plan_blocks_second_project(shop_env):
    client, Session = shop_env
    async with Session() as session:
        sub = (await session.execute(select(Subscription))).scalar_one()
        sub.status = SubscriptionStatus.active
        sub.plan_code = "start"
        sub.builder_config = preset_config("start", mode="shop")
        sub.bot_channel = "none"
        sub.addon_codes = []
        sub.addon_qty = None
        await session.commit()

    created = await client.post(
        "/app/projects",
        data={"name": "Ще один", "mode": "shop"},
    )
    assert created.status_code == 302
    async with Session() as session:
        count = (await session.execute(select(func.count()).select_from(Business))).scalar_one()
        assert count == 1


@pytest.mark.asyncio
async def test_pro_can_invite_staff_who_cannot_open_billing(shop_env):
    client, Session = shop_env
    async with Session() as session:
        session.add(
            User(
                email="staff@openslot.test",
                password_hash=hash_password("supersecret"),
                full_name="Каса",
            )
        )
        await session.commit()

    team = await client.get("/app/team")
    assert team.status_code == 200
    assert 'name="email"' in team.text
    invited = await client.post(
        "/app/team",
        data={"email": "staff@openslot.test", "role": "staff"},
    )
    assert invited.status_code == 302

    async with Session() as session:
        member = (
            await session.execute(
                select(BusinessMember).where(BusinessMember.role == MemberRole.staff)
            )
        ).scalar_one()
        assert member.user_id

    await client.post("/auth/logout")
    login = await client.post(
        "/auth/login",
        data={"email": "staff@openslot.test", "password": "supersecret"},
    )
    assert login.status_code == 302
    home = await client.get("/app", headers={"Accept": "text/html"})
    assert home.status_code == 200
    assert 'id="root"' in home.text
    me = await client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["role"] == "staff"
    billing_api = await client.get("/api/cabinet/billing")
    assert billing_api.status_code == 403


@pytest.mark.asyncio
async def test_start_plan_cannot_invite_team(shop_env):
    client, Session = shop_env
    async with Session() as session:
        sub = (await session.execute(select(Subscription))).scalar_one()
        sub.status = SubscriptionStatus.active
        sub.plan_code = "start"
        # Builder snapshot is source of truth — apply Start preset (staff floor = 1).
        sub.builder_config = preset_config("start", mode="shop")
        sub.bot_channel = "none"
        sub.addon_codes = []
        sub.addon_qty = None
        session.add(
            User(
                email="extra@openslot.test",
                password_hash=hash_password("supersecret"),
                full_name="Зайвий",
            )
        )
        await session.commit()

    invited = await client.post(
        "/app/team",
        data={"email": "extra@openslot.test", "role": "staff"},
    )
    assert invited.status_code == 302
    async with Session() as session:
        members = (await session.execute(select(BusinessMember))).scalars().all()
        assert len(members) == 1
        assert all(m.role == MemberRole.owner for m in members)


@pytest.mark.asyncio
async def test_invite_link_joins_project_without_new_business(shop_env):
    client, Session = shop_env
    invited = await client.post(
        "/app/team",
        data={"email": "join@openslot.test", "role": "admin"},
    )
    assert invited.status_code == 302
    async with Session() as session:
        from app.db.models import BusinessInvite

        invite = (await session.execute(select(BusinessInvite))).scalar_one()
        token = invite.token
        assert invite.email == "join@openslot.test"

    await client.post("/auth/logout")
    page = await client.get(f"/auth/invite/{token}")
    assert page.status_code == 200
    assert "Бутик Тест" in page.text
    assert 'name="invite_token"' in page.text

    registered = await client.post(
        "/auth/register",
        data={
            "email": "join@openslot.test",
            "password": "supersecret",
            "full_name": "Адмін",
            "invite_token": token,
            "business_name": "",
        },
    )
    assert registered.status_code == 302
    home = await client.get("/app", headers={"Accept": "text/html"})
    assert home.status_code == 200
    assert 'id="root"' in home.text
    me = await client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["role"] == "admin"
    async with Session() as session:
        assert (await session.execute(select(func.count()).select_from(Business))).scalar_one() == 1
        assert (await session.execute(select(func.count()).select_from(User))).scalar_one() == 2


@pytest.mark.asyncio
async def test_pricing_lists_projects_and_team_seats():
    from httpx import ASGITransport, AsyncClient

    from app.main import create_app

    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/pricing")
    assert r.status_code == 200
    lowered = r.text.lower()
    assert "проєкт" in lowered
    assert "команд" in lowered or "користувач" in lowered
    assert "Проєкти" in r.text or "проєкти" in lowered
