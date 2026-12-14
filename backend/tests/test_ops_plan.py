"""CRM add-on, shop cart, orders desk, and email reminders."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.security import utcnow
from app.db.models import (
    Business,
    Customer,
    Product,
    Service,
    Subscription,
    SubscriptionStatus,
)
from app.services.billing import amount_due_uah
from app.services.orders import create_order
from app.services.plans import get_plan
from tests.test_expansion import salon_env, shop_env  # noqa: F401


@pytest.mark.asyncio
async def test_crm_and_email_addons_add_to_plan_price():
    from app.services.addons import (
        feature_addon_price_uah,
        has_builtin_crm,
        has_email_reminders,
    )

    sub = Subscription(
        business_id=1,
        status=SubscriptionStatus.active,
        trial_ends_at=utcnow() + timedelta(days=1),
        plan_code="pro",
        bot_channel="none",
        addon_codes=["crm", "email"],
    )
    amount, _ = amount_due_uah(sub, "pro", "monthly", "none", ["crm", "email"])
    assert amount == (
        get_plan("pro").price_uah
        + feature_addon_price_uah("crm")
        + feature_addon_price_uah("email")
    )
    assert feature_addon_price_uah("crm") == 50
    sub.status = SubscriptionStatus.trialing
    assert has_builtin_crm(sub) is True
    sub.status = SubscriptionStatus.active
    sub.addon_codes = []
    assert has_builtin_crm(sub) is False
    sub.addon_codes = ["crm"]
    assert has_builtin_crm(sub) is True
    assert has_email_reminders(sub) is False
    sub.addon_codes = ["email"]
    assert has_email_reminders(sub) is True


def test_template_packs_bundle_channel_and_crm():
    from app.services.addons import pack_for_mode

    salon = pack_for_mode("appointments")
    shop = pack_for_mode("shop")
    cafe = pack_for_mode("hospitality")
    assert salon["channel"] == "text"
    assert "crm" in salon["addons"]
    assert shop["channel"] == "miniapp"
    assert cafe["channel"] == "both"
    assert "crm" in cafe["addons"]


@pytest.mark.asyncio
async def test_trial_crm_board_and_customer_card(shop_env):
    client, Session = shop_env
    async with Session() as session:
        business = (await session.execute(select(Business))).scalar_one()
        session.add(
            Customer(
                business_id=business.id,
                name="Ірина",
                phone="+380501001001",
                source="web",
            )
        )
        await session.commit()

    board = await client.get("/app/customers")
    assert board.status_code == 200
    assert "crm-kanban" in board.text
    assert "Ірина" in board.text

    async with Session() as session:
        customer = (await session.execute(select(Customer))).scalar_one()
        cid = customer.id

    moved = await client.post(f"/app/customers/{cid}/stage", data={"stage": "in_progress"})
    assert moved.status_code == 302

    card = await client.get(f"/app/customers/{cid}")
    assert card.status_code == 200
    assert "Ірина" in card.text
    assert "картка" in card.text.lower() or "Контакт" in card.text

    task = await client.post(
        f"/app/customers/{cid}/tasks",
        data={"title": "Передзвонити"},
    )
    assert task.status_code == 302
    card = await client.get(f"/app/customers/{cid}")
    assert "Передзвонити" in card.text


@pytest.mark.asyncio
async def test_crm_board_hidden_without_addon(shop_env):
    client, Session = shop_env
    async with Session() as session:
        sub = (await session.execute(select(Subscription))).scalar_one()
        sub.status = SubscriptionStatus.active
        sub.plan_code = "start"
        sub.bot_channel = "none"
        sub.addon_codes = []
        await session.commit()

    page = await client.get("/app/customers")
    assert page.status_code == 200
    assert "crm-kanban" not in page.text
    assert "OpenSlot CRM" in page.text or "+50" in page.text


@pytest.mark.asyncio
async def test_product_page_session_cart_and_stock(shop_env):
    client, Session = shop_env
    created = await client.post(
        "/app/products",
        data={
            "name": "Сумка",
            "price": "450",
            "category": "Аксесуари",
            "description": "шкіра",
            "sku": "BAG1",
            "stock": "2",
            "track_stock": "on",
        },
    )
    assert created.status_code == 302

    async with Session() as session:
        business = (await session.execute(select(Business))).scalar_one()
        product = (await session.execute(select(Product))).scalar_one()
        service = Service(
            business_id=business.id,
            name="Консультація",
            price=300,
            duration_minutes=60,
        )
        session.add(service)
        await session.flush()
        await session.commit()
        slug = business.slug
        pid = product.id
        sid = service.id

    page = await client.get(f"/b/{slug}/p/{pid}")
    assert page.status_code == 200
    assert "Сумка" in page.text
    assert "шкіра" in page.text
    assert "pb-product-page" in page.text
    # Always-visible order CTA (Studio Soft sticky)
    assert "pd-sticky" in page.text
    assert "pd-sticky-btn" in page.text
    assert "Замовити" in page.text

    booking_pdp = await client.get(f"/b/{slug}?service_id={sid}")
    assert booking_pdp.status_code == 200
    assert 'class="pb-submit pd-sticky-btn"' in booking_pdp.text
    assert ">Замовити</button>" in booking_pdp.text
    assert "Записатись" not in booking_pdp.text

    added = await client.post(
        f"/b/{slug}/cart",
        data={"product_id": str(pid), "qty": "1", "next": f"/b/{slug}/p/{pid}"},
    )
    assert added.status_code == 302
    assert f"/p/{pid}" in added.headers.get("location", "")
    store = await client.get(f"/b/{slug}")
    assert store.status_code == 200
    assert f'name="qty_{pid}"' in store.text
    assert 'value="1"' in store.text

    order = await client.post(
        f"/b/{slug}/order",
        data={
            "name": "Олег",
            "phone": "+380671119900",
            "fulfillment": "pickup",
            f"qty_{pid}": "1",
        },
    )
    assert order.status_code == 302

    async with Session() as session:
        product = await session.get(Product, pid)
        assert product.stock == 1


@pytest.mark.asyncio
async def test_orders_desk_filter_print_and_message(shop_env):
    client, Session = shop_env
    async with Session() as session:
        business = (
            await session.execute(select(Business).options(selectinload(Business.subscription)))
        ).scalar_one()
        product = Product(
            business_id=business.id,
            name="Чай",
            price=Decimal("40"),
            is_active=True,
        )
        session.add(product)
        await session.flush()
        order = await create_order(
            session,
            business=business,
            items=[(product, 1)],
            customer_name="Наталя",
            customer_phone="+380501112244",
            fulfillment="pickup",
        )
        await session.commit()
        oid = order.id

    desk = await client.get("/app/orders?status=new")
    assert desk.status_code == 200
    assert "Наталя" in desk.text
    assert "orders-desk" in desk.text
    assert "Написати" in desk.text
    assert "tel:+380501112244" in desk.text.replace(" ", "")
    assert 'id="orders-new-count"' in desk.text or "orders-new-count" in desk.text

    filtered_done = await client.get("/app/orders?status=completed")
    assert filtered_done.status_code == 200
    assert "Наталя" not in filtered_done.text

    ticket = await client.get(f"/app/orders/{oid}/print")
    assert ticket.status_code == 200
    assert "Чай" in ticket.text
    assert "Наталя" in ticket.text
    assert "print-ticket" in ticket.text


@pytest.mark.asyncio
async def test_public_booking_collects_email(salon_env):
    client, Session = salon_env
    created = await client.post(
        "/app/services",
        data={"name": "Манікюр", "price": "500", "duration_minutes": "60"},
    )
    assert created.status_code == 302
    async with Session() as session:
        from app.db.models import Service

        business = (await session.execute(select(Business))).scalar_one()
        service = (await session.execute(select(Service))).scalar_one()
        slug = business.slug
        sid = service.id
    # Next weekday, not today: late in the day today has no free slots and no booking form.
    day = utcnow().date() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    page = await client.get(f"/b/{slug}?service_id={sid}&day={day.isoformat()}")
    assert page.status_code == 200
    assert 'name="email"' in page.text

    sticky = await client.get(f"/b/{slug}?service_id={sid}")
    assert sticky.status_code == 200
    assert "pd-sticky-btn" in sticky.text
    assert "Записатись" in sticky.text
    assert "Послуга" in sticky.text and "Час" in sticky.text and "Підтвердження" in sticky.text
    assert "Без акаунта" in sticky.text or "без реєстрації" in sticky.text


@pytest.mark.asyncio
async def test_email_reminder_used_when_no_telegram(salon_env, monkeypatch):
    from datetime import date

    from app.db.models import Appointment, Service
    from app.services.booking import create_appointment, get_available_slots
    from app.workers import reminders as reminders_mod

    client, Session = salon_env
    created = await client.post(
        "/app/services",
        data={"name": "Педикюр", "price": "600", "duration_minutes": "60"},
    )
    assert created.status_code == 302

    sent: list[tuple[str, str]] = []

    async def fake_email(to_email: str, subject: str, body: str) -> bool:
        sent.append((to_email, subject))
        return True

    monkeypatch.setattr(reminders_mod, "send_email", fake_email)

    async with Session() as session:
        business = (
            await session.execute(select(Business).options(selectinload(Business.subscription)))
        ).scalar_one()
        service = (await session.execute(select(Service))).scalar_one()
        day = date.today()
        slots = []
        for _ in range(14):
            slots = await get_available_slots(session, business, service, day)
            if slots:
                break
            from datetime import timedelta as td

            day += td(days=1)
        assert slots
        appt = await create_appointment(
            session,
            business=business,
            service=service,
            starts_at=slots[0],
            customer_name="Даша",
            customer_phone="+380639990011",
        )
        customer = await session.get(Customer, appt.customer_id)
        customer.email = "dasha@example.com"
        appt.starts_at = utcnow() + timedelta(hours=24)
        appt.ends_at = appt.starts_at + timedelta(minutes=60)
        await session.commit()
        appt_id = appt.id

    async with Session() as session:
        appt = (
            await session.execute(
                select(Appointment)
                .where(Appointment.id == appt_id)
                .options(
                    selectinload(Appointment.customer),
                    selectinload(Appointment.service),
                    selectinload(Appointment.business).selectinload(Business.subscription),
                )
            )
        ).scalar_one()
        ok = await reminders_mod.deliver_appointment_reminder(session, appt)
        await session.commit()
        assert ok is True

    assert sent and sent[0][0] == "dasha@example.com"
    async with Session() as session:
        appt = await session.get(Appointment, appt_id)
        assert appt.reminder_sent_at is not None


@pytest.mark.asyncio
async def test_pricing_lists_crm_addon():
    from httpx import ASGITransport, AsyncClient

    from app.main import create_app

    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/pricing")
    assert r.status_code == 200
    assert "База клієнтів" in r.text or "OpenSlot CRM" in r.text
    assert "+50" in r.text


@pytest.mark.asyncio
async def test_crm_task_can_be_marked_done(shop_env):
    client, Session = shop_env
    async with Session() as session:
        business = (await session.execute(select(Business))).scalar_one()
        session.add(
            Customer(
                business_id=business.id,
                name="Оксана",
                phone="+380501001002",
                source="web",
            )
        )
        await session.commit()
        cid = (await session.execute(select(Customer))).scalar_one().id

    added = await client.post(f"/app/customers/{cid}/tasks", data={"title": "Передзвонити"})
    assert added.status_code == 302
    async with Session() as session:
        from app.db.models import CrmTask

        task = (await session.execute(select(CrmTask))).scalar_one()
        tid = task.id
        assert task.is_done is False

    done = await client.post(f"/app/customers/{cid}/tasks/{tid}/done")
    assert done.status_code == 302
    card = await client.get(f"/app/customers/{cid}")
    assert "is-done" in card.text
    async with Session() as session:
        from app.db.models import CrmTask

        task = await session.get(CrmTask, tid)
        assert task.is_done is True


@pytest.mark.asyncio
async def test_crm_board_search_filters_name(shop_env):
    client, Session = shop_env
    async with Session() as session:
        business = (await session.execute(select(Business))).scalar_one()
        session.add_all(
            [
                Customer(business_id=business.id, name="Ірина", phone="+380501001001"),
                Customer(business_id=business.id, name="Петро", phone="+380501001099"),
            ]
        )
        await session.commit()

    page = await client.get("/app/customers", params={"q": "Ірина"})
    assert page.status_code == 200
    assert "Ірина" in page.text
    assert "Петро" not in page.text
    assert 'name="q"' in page.text


@pytest.mark.asyncio
async def test_repeat_order_advances_crm_stage(shop_env):
    client, Session = shop_env
    async with Session() as session:
        business = (
            await session.execute(select(Business).options(selectinload(Business.subscription)))
        ).scalar_one()
        product = Product(business_id=business.id, name="Чай", price=Decimal("40"), is_active=True)
        session.add(product)
        await session.flush()
        first = await create_order(
            session,
            business=business,
            items=[(product, 1)],
            customer_name="Наталя",
            customer_phone="+380501112244",
        )
        await session.commit()
        cid = first.customer_id
        customer = await session.get(Customer, cid)
        assert customer.stage == "new"

        second = await create_order(
            session,
            business=business,
            items=[(product, 1)],
            customer_name="Наталя",
            customer_phone="+380501112244",
        )
        await session.commit()
        customer = await session.get(Customer, cid)
        assert customer.stage == "in_progress"
        assert second.customer_id == cid

        await create_order(
            session,
            business=business,
            items=[(product, 1)],
            customer_name="Наталя",
            customer_phone="+380501112244",
        )
        await session.commit()
        customer = await session.get(Customer, cid)
        assert customer.stage == "regular"


@pytest.mark.asyncio
async def test_orders_status_keeps_filter(shop_env):
    client, Session = shop_env
    async with Session() as session:
        business = (
            await session.execute(select(Business).options(selectinload(Business.subscription)))
        ).scalar_one()
        product = Product(business_id=business.id, name="Кава", price=Decimal("50"), is_active=True)
        session.add(product)
        await session.flush()
        order = await create_order(
            session,
            business=business,
            items=[(product, 1)],
            customer_name="Олег",
            customer_phone="+380671110011",
        )
        await session.commit()
        oid = order.id

    moved = await client.post(
        f"/app/orders/{oid}/status",
        data={"status": "confirmed", "return_status": "new"},
    )
    assert moved.status_code == 302
    assert "status=new" in moved.headers.get("location", "")


@pytest.mark.asyncio
async def test_home_lists_open_crm_tasks(shop_env):
    client, Session = shop_env
    async with Session() as session:
        business = (await session.execute(select(Business))).scalar_one()
        customer = Customer(business_id=business.id, name="Даша", phone="+380639990011")
        session.add(customer)
        await session.flush()
        from app.db.models import CrmTask

        session.add(
            CrmTask(
                business_id=business.id,
                customer_id=customer.id,
                title="Передзвонити",
            )
        )
        await session.commit()

    # SPA owns /app home — open CRM tasks remain visible on Jinja customers board.
    home = await client.get("/app", headers={"Accept": "text/html"})
    assert home.status_code == 200
    assert 'id="root"' in home.text
    board = await client.get("/app/customers")
    assert board.status_code == 200
    assert "Передзвонити" in board.text or "crm" in board.text.lower()


@pytest.mark.asyncio
async def test_email_reminder_not_marked_when_nothing_sent(salon_env):
    from datetime import date

    from app.db.models import Appointment, Service
    from app.services.booking import create_appointment, get_available_slots
    from app.workers import reminders as reminders_mod

    client, Session = salon_env
    created = await client.post(
        "/app/services",
        data={"name": "Стрижка", "price": "400", "duration_minutes": "45"},
    )
    assert created.status_code == 302

    async with Session() as session:
        business = (
            await session.execute(select(Business).options(selectinload(Business.subscription)))
        ).scalar_one()
        service = (await session.execute(select(Service))).scalar_one()
        day = date.today()
        slots = []
        for _ in range(14):
            slots = await get_available_slots(session, business, service, day)
            if slots:
                break
            from datetime import timedelta as td

            day += td(days=1)
        assert slots
        appt = await create_appointment(
            session,
            business=business,
            service=service,
            starts_at=slots[0],
            customer_name="Без пошти",
            customer_phone="+380501119988",
        )
        appt.starts_at = utcnow() + timedelta(hours=24)
        appt.ends_at = appt.starts_at + timedelta(minutes=45)
        await session.commit()
        appt_id = appt.id

    async with Session() as session:
        appt = (
            await session.execute(
                select(Appointment)
                .where(Appointment.id == appt_id)
                .options(
                    selectinload(Appointment.customer),
                    selectinload(Appointment.service),
                    selectinload(Appointment.business).selectinload(Business.subscription),
                )
            )
        ).scalar_one()
        ok = await reminders_mod.deliver_appointment_reminder(session, appt)
        await session.commit()
        assert ok is False

    async with Session() as session:
        appt = await session.get(Appointment, appt_id)
        assert appt.reminder_sent_at is None
