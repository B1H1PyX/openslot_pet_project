"""SECURITY P0: webhook secret, inactive public booking, billing reject/limits/referral, roles, locks."""

from __future__ import annotations

from datetime import date, time, timedelta

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.security import hash_password, utcnow
from app.db.base import Base
from app.db.models import (
    Bot,
    Business,
    BusinessMember,
    MemberRole,
    PaymentRecord,
    PaymentStatus,
    PlanCode,
    Referral,
    ReferralCode,
    ReferralStatus,
    Resource,
    Service,
    Subscription,
    SubscriptionStatus,
    User,
    WorkingHours,
)
from app.db.session import get_db
from app.main import create_app
from app.services.billing import (
    MAX_PENDING_PAYMENTS_PER_BUSINESS,
    PAST_DUE_GRACE_DAYS,
    _credit_referrer_if_needed,
    confirm_payment,
    reject_payment,
    request_manual_payment,
    sync_subscription_status,
)
from app.services.booking import _session_dialect_name, create_appointment, get_available_slots


@pytest_asyncio.fixture
async def session_factory(tmp_path):
    db_path = tmp_path / "sec_p0.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    yield Session
    await engine.dispose()


# --- 1) Telegram webhook: empty secret rejects all ---


@pytest.mark.asyncio
async def test_webhook_rejects_when_secret_empty(tmp_path):
    db_path = tmp_path / "wh_empty.db"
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
        business = Business(name="Open WH", slug="openwh")
        session.add(business)
        await session.flush()
        bot = Bot(
            business_id=business.id,
            token="123456:FAKE",
            username="openwh_bot",
            is_active=True,
            webhook_secret="",
        )
        session.add(bot)
        await session.commit()
        bot_id = bot.id

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_missing = await client.post(f"/telegram/webhook/{bot_id}", json={"update_id": 1})
        r_any = await client.post(
            f"/telegram/webhook/{bot_id}",
            json={"update_id": 1},
            headers={"X-Telegram-Bot-Api-Secret-Token": "anything"},
        )
    app.dependency_overrides.clear()
    await engine.dispose()

    assert r_missing.status_code == 403
    assert r_any.status_code == 403


# --- 2) Public booking POST refuses inactive business ---


@pytest.mark.asyncio
async def test_public_booking_post_refuses_inactive_business(session_factory):
    Session = session_factory
    async with Session() as db:
        business = Business(
            name="Off Shop", slug="offshop", timezone="Europe/Kyiv", is_active=False
        )
        db.add(business)
        await db.flush()
        service = Service(business_id=business.id, name="Cut", price=100, duration_minutes=60)
        db.add(service)
        db.add(Resource(business_id=business.id, name="Main"))
        for wd in range(7):
            db.add(
                WorkingHours(
                    business_id=business.id,
                    weekday=wd,
                    start_time=time(10, 0),
                    end_time=time(18, 0),
                    is_day_off=False,
                )
            )
        db.add(
            Subscription(
                business_id=business.id,
                status=SubscriptionStatus.trialing,
                trial_ends_at=utcnow() + timedelta(days=14),
                plan_code=PlanCode.pro.value,
                price_uah=299,
            )
        )
        await db.commit()
        service_id = service.id

    async def override_get_db():
        async with Session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        get_r = await client.get("/b/offshop")
        post_r = await client.post(
            "/b/offshop",
            data={
                "service_id": str(service_id),
                "slot": (utcnow() + timedelta(days=2)).replace(hour=11, minute=0).isoformat(),
                "name": "Client",
                "phone": "+380111",
                "email": "",
            },
        )
    app.dependency_overrides.clear()
    assert get_r.status_code == 404
    assert post_r.status_code == 404
    assert "pd-sticky" not in get_r.text
    assert "Записатись" not in get_r.text
    assert "Замовити" not in get_r.text


# --- 3) Billing: reject, pending cap, past_due, referral first payment ---


@pytest.mark.asyncio
async def test_reject_payment_and_admin_endpoint(session_factory, tmp_path):
    Session = session_factory
    async with Session() as db:
        user = User(
            email=sorted(get_settings().admin_email_set)[0],
            password_hash=hash_password("supersecret"),
            full_name="Admin",
        )
        db.add(user)
        await db.flush()
        business = Business(name="Pay Biz", slug="paybiz")
        db.add(business)
        await db.flush()
        db.add(BusinessMember(business_id=business.id, user_id=user.id, role=MemberRole.owner))
        sub = Subscription(
            business_id=business.id,
            status=SubscriptionStatus.trialing,
            trial_ends_at=utcnow() + timedelta(days=7),
            plan_code=PlanCode.basic.value,
            price_uah=399,
        )
        db.add(sub)
        await db.flush()
        payment = PaymentRecord(
            subscription_id=sub.id,
            business_id=business.id,
            amount_uah=399,
            plan_code=PlanCode.basic.value,
            status=PaymentStatus.pending,
            kind="subscription",
        )
        db.add(payment)
        await db.commit()
        payment_id = payment.id

    async def override_get_db():
        async with Session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=False
    ) as client:
        login = await client.post(
            "/auth/login",
            data={
                "email": sorted(get_settings().admin_email_set)[0],
                "password": "supersecret",
            },
        )
        assert login.status_code == 302
        page = await client.get("/admin/payments")
        assert page.status_code == 200
        assert f"/admin/payments/{payment_id}/reject" in page.text
        assert "Причина відхилення" in page.text or 'name="reason"' in page.text
        empty = await client.post(f"/admin/payments/{payment_id}/reject", data={})
        assert empty.status_code == 302
        r = await client.post(
            f"/admin/payments/{payment_id}/reject",
            data={"reason": "Немає квитанції"},
        )
        assert r.status_code == 302

    async with Session() as db:
        payment = await db.get(PaymentRecord, payment_id)
        assert payment.status == PaymentStatus.rejected
        assert payment.reject_reason == "Немає квитанції"
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_pending_payment_cap(session_factory):
    Session = session_factory
    async with Session() as db:
        business = Business(name="Cap Biz", slug="capbiz")
        db.add(business)
        await db.flush()
        sub = Subscription(
            business_id=business.id,
            status=SubscriptionStatus.active,
            trial_ends_at=utcnow() - timedelta(days=1),
            current_period_end=utcnow() + timedelta(days=10),
            plan_code=PlanCode.basic.value,
            price_uah=399,
        )
        db.add(sub)
        await db.flush()
        for i in range(MAX_PENDING_PAYMENTS_PER_BUSINESS):
            db.add(
                PaymentRecord(
                    subscription_id=sub.id,
                    business_id=business.id,
                    amount_uah=399,
                    plan_code=PlanCode.basic.value,
                    status=PaymentStatus.pending,
                    kind="subscription",
                    note=f"p{i}",
                )
            )
        await db.commit()
        biz_id = business.id

        with pytest.raises(ValueError, match="Забагато заявок"):
            await request_manual_payment(db, biz_id)


@pytest.mark.asyncio
async def test_sync_sets_past_due_then_expired(session_factory):
    Session = session_factory
    async with Session() as db:
        business = Business(name="Due Biz", slug="duebiz")
        db.add(business)
        await db.flush()
        sub = Subscription(
            business_id=business.id,
            status=SubscriptionStatus.active,
            trial_ends_at=utcnow() - timedelta(days=30),
            current_period_end=utcnow() - timedelta(hours=1),
            plan_code=PlanCode.basic.value,
            price_uah=399,
        )
        db.add(sub)
        await db.commit()
        await sync_subscription_status(db, sub)
        assert sub.status == SubscriptionStatus.past_due

        sub.current_period_end = utcnow() - timedelta(days=PAST_DUE_GRACE_DAYS + 1)
        await sync_subscription_status(db, sub)
        assert sub.status == SubscriptionStatus.expired


@pytest.mark.asyncio
async def test_referral_credit_only_on_first_confirmed_payment(session_factory):
    Session = session_factory
    async with Session() as db:
        referrer = Business(name="Ref Home", slug="refhome")
        referee = Business(name="Ref Guest", slug="refguest")
        db.add_all([referrer, referee])
        await db.flush()
        for biz, plan in ((referrer, PlanCode.pro), (referee, PlanCode.basic)):
            db.add(
                Subscription(
                    business_id=biz.id,
                    status=SubscriptionStatus.active,
                    trial_ends_at=utcnow() - timedelta(days=1),
                    current_period_end=utcnow() + timedelta(days=20),
                    plan_code=plan.value,
                    price_uah=399 if plan == PlanCode.basic else 799,
                    referral_discount_months_bank=0,
                )
            )
        code = ReferralCode(business_id=referrer.id, code="BK-TEST1")
        db.add(code)
        await db.flush()
        ref = Referral(
            referrer_business_id=referrer.id,
            referee_business_id=referee.id,
            status=ReferralStatus.pending,
        )
        db.add(ref)
        await db.flush()
        sub_ref = (
            await db.execute(select(Subscription).where(Subscription.business_id == referee.id))
        ).scalar_one()
        # First confirmed subscription payment
        p1 = PaymentRecord(
            subscription_id=sub_ref.id,
            business_id=referee.id,
            amount_uah=399,
            plan_code=PlanCode.basic.value,
            status=PaymentStatus.confirmed,
            kind="subscription",
            paid_at=utcnow(),
        )
        db.add(p1)
        await db.flush()
        await _credit_referrer_if_needed(db, referee.id)
        await db.flush()
        await db.refresh(ref)
        referrer_sub = (
            await db.execute(select(Subscription).where(Subscription.business_id == referrer.id))
        ).scalar_one()
        assert ref.status == ReferralStatus.credited
        assert referrer_sub.referral_discount_months_bank == 1

        # Second confirmed payment must not credit again.
        bank_before = referrer_sub.referral_discount_months_bank
        p2 = PaymentRecord(
            subscription_id=sub_ref.id,
            business_id=referee.id,
            amount_uah=399,
            plan_code=PlanCode.basic.value,
            status=PaymentStatus.confirmed,
            kind="subscription",
            paid_at=utcnow(),
        )
        db.add(p2)
        await db.flush()
        # Reset to pending to probe the count guard (confirmed != 1 ⇒ no credit).
        ref.status = ReferralStatus.pending
        await db.flush()
        await _credit_referrer_if_needed(db, referee.id)
        await db.flush()
        await db.refresh(referrer_sub)
        assert referrer_sub.referral_discount_months_bank == bank_before
        await db.refresh(ref)
        assert ref.status == ReferralStatus.pending


@pytest.mark.asyncio
async def test_reject_payment_service_rejects_non_pending(session_factory):
    Session = session_factory
    async with Session() as db:
        business = Business(name="RJ", slug="rjbiz")
        db.add(business)
        await db.flush()
        sub = Subscription(
            business_id=business.id,
            status=SubscriptionStatus.active,
            trial_ends_at=utcnow(),
            plan_code=PlanCode.basic.value,
            price_uah=399,
        )
        db.add(sub)
        await db.flush()
        payment = PaymentRecord(
            subscription_id=sub.id,
            business_id=business.id,
            amount_uah=399,
            status=PaymentStatus.confirmed,
            kind="subscription",
        )
        db.add(payment)
        await db.commit()
        with pytest.raises(ValueError, match="очікуванні"):
            await reject_payment(db, payment.id)


@pytest.mark.asyncio
async def test_reject_payment_requires_reason_and_allows_resubmit(session_factory):
    Session = session_factory
    async with Session() as db:
        user = User(
            email="owner-reject@openslot.test",
            password_hash=hash_password("supersecret"),
            full_name="Owner",
        )
        db.add(user)
        await db.flush()
        business = Business(name="Reject Biz", slug="rejectbiz")
        db.add(business)
        await db.flush()
        db.add(BusinessMember(business_id=business.id, user_id=user.id, role=MemberRole.owner))
        sub = Subscription(
            business_id=business.id,
            status=SubscriptionStatus.trialing,
            trial_ends_at=utcnow() + timedelta(days=7),
            plan_code=PlanCode.basic.value,
            price_uah=399,
        )
        db.add(sub)
        await db.flush()
        payment = PaymentRecord(
            subscription_id=sub.id,
            business_id=business.id,
            amount_uah=399,
            plan_code=PlanCode.basic.value,
            status=PaymentStatus.pending,
            kind="subscription",
        )
        db.add(payment)
        await db.commit()
        payment_id = payment.id
        biz_id = business.id

        with pytest.raises(ValueError, match="причину"):
            await reject_payment(db, payment_id, reason="   ")

        rejected = await reject_payment(db, payment_id, reason="Сума не збігається")
        await db.commit()
        assert rejected.status == PaymentStatus.rejected
        assert rejected.reject_reason == "Сума не збігається"

        # Re-submit allowed after reject (pending cap only counts pending).
        again = await request_manual_payment(db, biz_id, user_id=user.id)
        await db.commit()
        assert again.status == PaymentStatus.pending
        assert again.id != payment_id


@pytest.mark.asyncio
async def test_confirm_payment_idempotent_and_rejects_non_pending(session_factory):
    Session = session_factory
    async with Session() as db:
        business = Business(name="Confirm Biz", slug="confirmbiz")
        db.add(business)
        await db.flush()
        sub = Subscription(
            business_id=business.id,
            status=SubscriptionStatus.trialing,
            trial_ends_at=utcnow() + timedelta(days=3),
            plan_code=PlanCode.basic.value,
            price_uah=399,
        )
        db.add(sub)
        await db.flush()
        pending = PaymentRecord(
            subscription_id=sub.id,
            business_id=business.id,
            amount_uah=399,
            plan_code=PlanCode.basic.value,
            status=PaymentStatus.pending,
            kind="subscription",
        )
        rejected = PaymentRecord(
            subscription_id=sub.id,
            business_id=business.id,
            amount_uah=399,
            plan_code=PlanCode.basic.value,
            status=PaymentStatus.rejected,
            reject_reason="старий",
            kind="subscription",
        )
        db.add_all([pending, rejected])
        await db.commit()

        first = await confirm_payment(db, pending.id)
        await db.flush()
        assert first.status == PaymentStatus.confirmed
        second = await confirm_payment(db, pending.id)
        assert second.status == PaymentStatus.confirmed
        with pytest.raises(ValueError, match="очікуванні"):
            await confirm_payment(db, rejected.id)


@pytest.mark.asyncio
async def test_billing_page_shows_reject_reason(session_factory):
    Session = session_factory
    async with Session() as db:
        user = User(
            email="bill-reject@openslot.test",
            password_hash=hash_password("supersecret"),
            full_name="Owner",
        )
        db.add(user)
        await db.flush()
        business = Business(name="Bill Reject", slug="billreject")
        db.add(business)
        await db.flush()
        db.add(BusinessMember(business_id=business.id, user_id=user.id, role=MemberRole.owner))
        sub = Subscription(
            business_id=business.id,
            status=SubscriptionStatus.trialing,
            trial_ends_at=utcnow() + timedelta(days=7),
            plan_code=PlanCode.basic.value,
            price_uah=399,
        )
        db.add(sub)
        await db.flush()
        db.add(
            PaymentRecord(
                subscription_id=sub.id,
                business_id=business.id,
                amount_uah=399,
                plan_code=PlanCode.basic.value,
                status=PaymentStatus.rejected,
                reject_reason="Невірний тариф",
                kind="subscription",
            )
        )
        await db.commit()

    async def override_get_db():
        async with Session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=False
    ) as client:
        login = await client.post(
            "/auth/login",
            data={"email": "bill-reject@openslot.test", "password": "supersecret"},
        )
        assert login.status_code == 302
        spa = await client.get("/app/billing", headers={"Accept": "text/html"})
        assert spa.status_code == 200
        assert 'id="root"' in spa.text
        page = await client.get("/api/cabinet/billing")
        assert page.status_code == 200, page.text
        body = page.json()
        rejected = [p for p in body["recent_payments"] if p["status"] == "rejected"]
        assert rejected, body
        assert rejected[0]["reject_reason"] == "Невірний тариф"
        # SPA shell must not leak Pro upsell / trial ghost copy from old Jinja
        assert "функції Pro" not in spa.text
        assert "trial вашої збірки" not in spa.text
    app.dependency_overrides.clear()


# --- 4) MemberRole: staff blocked from admin-like routes ---


@pytest.mark.asyncio
async def test_staff_forbidden_from_crm_and_billing(session_factory):
    Session = session_factory
    async with Session() as db:
        owner = User(
            email="owner@openslot.test",
            password_hash=hash_password("supersecret"),
            full_name="Owner",
        )
        staff = User(
            email="staff@openslot.test",
            password_hash=hash_password("supersecret"),
            full_name="Staff",
        )
        db.add_all([owner, staff])
        await db.flush()
        business = Business(name="Role Biz", slug="rolebiz")
        db.add(business)
        await db.flush()
        db.add(BusinessMember(business_id=business.id, user_id=owner.id, role=MemberRole.owner))
        db.add(BusinessMember(business_id=business.id, user_id=staff.id, role=MemberRole.staff))
        db.add(
            Subscription(
                business_id=business.id,
                status=SubscriptionStatus.trialing,
                trial_ends_at=utcnow() + timedelta(days=14),
                plan_code=PlanCode.pro.value,
                price_uah=799,
            )
        )
        await db.commit()

    async def override_get_db():
        async with Session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=False
    ) as client:
        login = await client.post(
            "/auth/login",
            data={"email": "staff@openslot.test", "password": "supersecret"},
        )
        assert login.status_code == 302
        # SPA HTML is served for all /app/*; authorization is enforced on JSON + POST.
        billing = await client.get("/api/cabinet/billing")
        assert billing.status_code == 403, billing.text
        crm_post = await client.post(
            "/app/crm",
            data={
                "crm_provider": "webhook",
                "crm_webhook_url": "https://example.com/hook",
                "crm_api_key": "",
                "crm_enabled": "on",
            },
        )
        assert crm_post.status_code == 302
        assert crm_post.headers["location"] == "/app"
    app.dependency_overrides.clear()


# --- 5) Concurrent booking: dialect helper + SQLite still blocks sequential double book ---


def test_session_dialect_helper_documents_sqlite():
    class FakeDialect:
        name = "sqlite"

    class FakeBind:
        dialect = FakeDialect()

    class FakeDb:
        bind = FakeBind()

        def get_bind(self):
            return self.bind

    assert _session_dialect_name(FakeDb()) == "sqlite"

    class FakePg:
        class dialect:
            name = "postgresql"

        bind = None

        def get_bind(self):
            return type("B", (), {"dialect": type("D", (), {"name": "postgresql"})()})()

    assert _session_dialect_name(FakePg()) == "postgresql"


@pytest.mark.asyncio
async def test_sqlite_booking_lock_is_noop_but_clash_still_works(session_factory):
    """SQLite cannot FOR UPDATE; sequential clash detection must still prevent doubles."""
    Session = session_factory
    async with Session() as db:
        business = Business(name="Lock Biz", slug="lockbiz", timezone="Europe/Kyiv")
        db.add(business)
        await db.flush()
        resource = Resource(business_id=business.id, name="Chair")
        db.add(resource)
        service = Service(business_id=business.id, name="Cut", price=100, duration_minutes=60)
        db.add(service)
        for wd in range(7):
            db.add(
                WorkingHours(
                    business_id=business.id,
                    weekday=wd,
                    start_time=time(10, 0),
                    end_time=time(18, 0),
                    is_day_off=False,
                )
            )
        db.add(
            Subscription(
                business_id=business.id,
                status=SubscriptionStatus.trialing,
                trial_ends_at=utcnow() + timedelta(days=14),
                plan_code=PlanCode.pro.value,
                price_uah=299,
            )
        )
        await db.commit()
        await db.refresh(business)
        await db.refresh(service)
        await db.refresh(resource)

        assert _session_dialect_name(db) == "sqlite"

        target = None
        for i in range(1, 10):
            d = date.today() + timedelta(days=i)
            slots = await get_available_slots(db, business, service, d)
            if slots:
                target = slots[0]
                break
        assert target is not None
        await create_appointment(
            db,
            business=business,
            service=service,
            starts_at=target,
            customer_name="A",
            customer_phone="+3801",
            resource_id=resource.id,
        )
        await db.commit()
        from app.services.booking import BookingError

        with pytest.raises(BookingError):
            await create_appointment(
                db,
                business=business,
                service=service,
                starts_at=target,
                customer_name="B",
                customer_phone="+3802",
                resource_id=resource.id,
            )


@pytest.mark.asyncio
async def test_bot_settings_does_not_echo_token_in_html(session_factory):
    """View-source secrets gate: /app/bot must not render raw bot.token."""
    Session = session_factory
    async with Session() as db:
        user = User(
            email="owner-secret@example.com",
            password_hash=hash_password("supersecret"),
            full_name="Owner",
        )
        db.add(user)
        await db.flush()
        business = Business(name="Secret Shop", slug="secretshop", is_active=True)
        db.add(business)
        await db.flush()
        db.add(BusinessMember(business_id=business.id, user_id=user.id, role=MemberRole.owner))
        db.add(
            Subscription(
                business_id=business.id,
                status=SubscriptionStatus.trialing,
                trial_ends_at=utcnow() + timedelta(days=14),
                plan_code=PlanCode.basic.value,
                price_uah=399,
                bot_channel="text",
            )
        )
        secret_token = "123456789:AAHsecretTOKENECHOMUSTNOTAPPEAR"
        db.add(
            Bot(
                business_id=business.id,
                token=secret_token,
                username="secret_bot",
                is_active=True,
                webhook_secret="whsec_should_not_echo_either",
            )
        )
        await db.commit()

    async def override_get_db():
        async with Session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        login = await client.post(
            "/auth/login",
            data={"email": "owner-secret@example.com", "password": "supersecret"},
        )
        assert login.status_code in (200, 302)
        spa = await client.get("/app/bot", headers={"Accept": "text/html"})
        page = await client.get("/api/cabinet/bot")
        keep = await client.post(
            "/app/bot",
            data={
                "token": "",
                "username": "secret_bot",
                "owner_telegram_id": "",
                "required_channel_id": "",
                "required_channel_link": "",
            },
            follow_redirects=False,
        )
    app.dependency_overrides.clear()

    assert spa.status_code == 200
    assert 'id="root"' in spa.text
    assert page.status_code == 200, page.text
    body = page.json()
    assert keep.status_code in (302, 303)
    assert secret_token not in spa.text
    assert secret_token not in page.text
    assert "AAHsecretTOKENECHOMUSTNOTAPPEAR" not in spa.text
    assert "AAHsecretTOKENECHOMUSTNOTAPPEAR" not in page.text
    assert "whsec_should_not_echo_either" not in spa.text
    assert "whsec_should_not_echo_either" not in page.text
    assert body["token_masked"] == "123456789:***"

    async with Session() as db:
        bot = (await db.execute(select(Bot))).scalar_one()
        assert bot.token == secret_token
