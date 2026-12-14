from datetime import date, time, timedelta

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.security import hash_password, utcnow
from app.db.base import Base
from app.db.models import (
    Business,
    BusinessMember,
    MemberRole,
    PlanCode,
    Resource,
    Service,
    Subscription,
    SubscriptionStatus,
    User,
    WorkingHours,
)
from app.main import create_app
from app.services.booking import BookingError, create_appointment, get_available_slots
from app.services.plans import entitlements_for, get_plan, has_feature


@pytest_asyncio.fixture
async def db_session(tmp_path):
    db_path = tmp_path / "test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with Session() as session:
        yield session
    await engine.dispose()


@pytest_asyncio.fixture
async def seeded(db_session: AsyncSession):
    user = User(email="t@t.com", password_hash=hash_password("secret"), full_name="T")
    db_session.add(user)
    await db_session.flush()
    business = Business(name="Test Shop", slug="testshop", timezone="Europe/Kyiv")
    db_session.add(business)
    await db_session.flush()
    db_session.add(BusinessMember(business_id=business.id, user_id=user.id, role=MemberRole.owner))
    resource = Resource(business_id=business.id, name="Main")
    db_session.add(resource)
    service = Service(business_id=business.id, name="Cut", price=100, duration_minutes=60)
    db_session.add(service)
    for wd in range(7):
        db_session.add(
            WorkingHours(
                business_id=business.id,
                weekday=wd,
                start_time=time(10, 0),
                end_time=time(18, 0),
                is_day_off=False,
            )
        )
    db_session.add(
        Subscription(
            business_id=business.id,
            status=SubscriptionStatus.trialing,
            trial_ends_at=utcnow() + timedelta(days=14),
            plan_code=PlanCode.pro.value,
            price_uah=299,
        )
    )
    await db_session.commit()
    await db_session.refresh(business)
    await db_session.refresh(service)
    await db_session.refresh(resource)
    return business, service, resource


@pytest.mark.asyncio
async def test_double_booking_blocked(db_session, seeded):
    business, service, resource = seeded
    target = None
    for i in range(1, 10):
        d = date.today() + timedelta(days=i)
        slots = await get_available_slots(db_session, business, service, d)
        if slots:
            target = slots[0]
            break
    assert target is not None

    a1 = await create_appointment(
        db_session,
        business=business,
        service=service,
        starts_at=target,
        customer_name="A",
        customer_phone="+380111",
        resource_id=resource.id,
    )
    await db_session.commit()
    assert a1.id

    with pytest.raises(BookingError):
        await create_appointment(
            db_session,
            business=business,
            service=service,
            starts_at=target,
            customer_name="B",
            customer_phone="+380222",
            resource_id=resource.id,
        )


@pytest.mark.asyncio
async def test_health():
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_trial_gets_pro_entitlements(db_session, seeded):
    business, _, _ = seeded
    from sqlalchemy.orm import selectinload

    biz = (
        await db_session.execute(
            select(Business)
            .where(Business.id == business.id)
            .options(selectinload(Business.subscription))
        )
    ).scalar_one()
    sub = biz.subscription
    assert sub is not None
    ent = entitlements_for(sub)
    assert ent.code == PlanCode.pro.value
    assert has_feature(sub, "service_photos")
    assert has_feature(sub, "channel_gate")


def test_plan_prices():
    assert get_plan("start").price_uah == 0
    assert get_plan("basic").service_photos is True
    assert get_plan("pro").service_photos is True
    assert get_plan("plus").remove_branding is True
    assert get_plan("business").remove_branding is True
    assert get_plan("business").price_uah is None
    assert get_plan("start").max_services == 1
    assert (
        get_plan("start").max_services
        < get_plan("basic").max_services
        < get_plan("pro").max_services
        < get_plan("plus").max_services
        < get_plan("business").max_services
    )


@pytest.mark.asyncio
async def test_pricing_page():
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/pricing")
        assert r.status_code == 200
        assert "Start" not in r.text
        assert "Basic" in r.text
        assert "Pro" in r.text
        assert "Plus" in r.text
        assert "Business" in r.text
        assert "Індивідуально" in r.text


def test_business_plan_has_no_fixed_price():
    from datetime import timedelta

    from app.core.security import utcnow
    from app.db.models import PlanCode, Subscription, SubscriptionStatus
    from app.services.billing import amount_due_uah

    sub = Subscription(
        business_id=1,
        status=SubscriptionStatus.active,
        trial_ends_at=utcnow() + timedelta(days=1),
        plan_code=PlanCode.business.value,
        price_uah=0,
    )
    with pytest.raises(ValueError):
        amount_due_uah(sub, PlanCode.business.value)


@pytest.mark.asyncio
async def test_use_cases_page():
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/use-cases")
        assert r.status_code == 200
        assert "Сценарій для майстрів" in r.text or "Сценарії для бізнесу" in r.text
        assert "/use-cases/masters" in r.text
        assert "/use-cases/cafes" not in r.text
        assert "/use-cases/restaurants" not in r.text
        assert "/use-cases/shops" not in r.text
        assert "Майстри й сервіс" in r.text
