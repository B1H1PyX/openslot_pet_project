"""Migration page + web booking Telegram reminder opt-in."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.db.models import Bot, Business, Customer, Service
from app.main import create_app
from app.services.booking import get_available_slots
from app.services.reminder_optin import (
    make_remind_payload,
    remind_deep_link,
    verify_remind_payload,
)
from tests.test_expansion import salon_env  # noqa: F401


@pytest.mark.asyncio
async def test_migrate_page_returns_200():
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/migrate")
    assert r.status_code == 200
    assert "DIKIDI" in r.text
    assert "Altegio" in r.text
    assert "Notion" in r.text
    assert "Автоімпорту немає" in r.text
    assert "mkt-v2" in r.text
    assert "mkt-v2-eyebrow" in r.text
    assert "Переїзд за вечір" in r.text


@pytest.mark.asyncio
async def test_landing_and_pricing_footer_link_migrate():
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            for path in ("/", "/pricing"):
                r = await client.get(path)
                assert r.status_code == 200, path
                assert 'href="/migrate"' in r.text, path


def test_remind_payload_roundtrip():
    payload = make_remind_payload(42, 7)
    assert payload.startswith("remind_42_")
    assert verify_remind_payload(payload, 7) == 42
    assert verify_remind_payload(payload, 8) is None
    assert verify_remind_payload("remind_42_deadbeef", 7) is None
    url = remind_deep_link("OpenSlotDemoBot", 42, 7)
    assert url == f"https://t.me/OpenSlotDemoBot?start={payload}"


@pytest.mark.asyncio
async def test_web_booking_success_shows_reminder_optin(salon_env):
    client, Session = salon_env
    created = await client.post(
        "/app/services",
        data={"name": "Стрижка", "price": "400", "duration_minutes": "60"},
    )
    assert created.status_code == 302

    async with Session() as session:
        business = (
            await session.execute(select(Business).options(selectinload(Business.subscription)))
        ).scalar_one()
        service = (await session.execute(select(Service))).scalar_one()
        session.add(
            Bot(
                business_id=business.id,
                token="123456:TESTTOKEN",
                username="TestSalonBot",
                is_active=True,
            )
        )
        await session.commit()
        slug = business.slug
        sid = service.id
        day = date.today()
        slots = []
        for _ in range(14):
            slots = await get_available_slots(session, business, service, day)
            if slots:
                break
            day += timedelta(days=1)
        assert slots
        slot_iso = slots[0].isoformat()

    r = await client.post(
        f"/b/{slug}",
        data={
            "service_id": str(sid),
            "slot": slot_iso,
            "name": "Оксана",
            "phone": "+380671234567",
            "email": "",
        },
    )
    assert r.status_code == 200
    assert "Запис підтверджено" in r.text
    assert "data-reminder-optin" in r.text
    assert "отримувати нагадування в telegram" in r.text.lower()
    assert "t.me/TestSalonBot?start=remind_" in r.text

    async with Session() as session:
        customer = (await session.execute(select(Customer))).scalar_one()
        assert customer.telegram_id is None
        assert customer.name == "Оксана"


def test_remind_deep_link_requires_username():
    assert remind_deep_link(None, 1, 2) is None
    assert remind_deep_link("", 1, 2) is None
    assert remind_deep_link("  ", 1, 2) is None
    assert remind_deep_link("@DemoBot", 1, 2).endswith("start=" + make_remind_payload(1, 2))


@pytest.mark.asyncio
async def test_web_booking_without_bot_hints_missing_optin(salon_env):
    client, Session = salon_env
    created = await client.post(
        "/app/services",
        data={"name": "Манікюр", "price": "500", "duration_minutes": "60"},
    )
    assert created.status_code == 302

    async with Session() as session:
        business = (
            await session.execute(select(Business).options(selectinload(Business.subscription)))
        ).scalar_one()
        service = (await session.execute(select(Service))).scalar_one()
        slug = business.slug
        sid = service.id
        day = date.today()
        slots = []
        for _ in range(14):
            slots = await get_available_slots(session, business, service, day)
            if slots:
                break
            day += timedelta(days=1)
        assert slots
        slot_iso = slots[0].isoformat()

    r = await client.post(
        f"/b/{slug}",
        data={
            "service_id": str(sid),
            "slot": slot_iso,
            "name": "Леся",
            "phone": "+380671110022",
            "email": "",
        },
    )
    assert r.status_code == 200
    assert "data-reminder-optin-missing" in r.text
    assert "Підключити нагадування в Telegram" not in r.text


@pytest.mark.asyncio
async def test_bind_customer_telegram_from_optin(salon_env):
    from app.services.reminder_optin import bind_customer_telegram

    _client, Session = salon_env
    async with Session() as session:
        business = (await session.execute(select(Business))).scalar_one()
        customer = Customer(
            business_id=business.id,
            name="Ігор",
            phone="+380501112233",
            source="web",
        )
        session.add(customer)
        await session.commit()
        await session.refresh(customer)
        cid = customer.id
        bid = business.id

    async with Session() as session:
        bound = await bind_customer_telegram(
            session, business_id=bid, customer_id=cid, telegram_id=999001
        )
        assert bound is not None
        assert bound.telegram_id == 999001
        wrong = await bind_customer_telegram(
            session, business_id=bid, customer_id=999999, telegram_id=1
        )
        assert wrong is None
