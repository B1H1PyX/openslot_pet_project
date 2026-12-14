"""Pricing, growth features, and public marketing copy.

Every test here drives the real HTTP surface (or the real service functions), so a
broken template context or a mis-gated entitlement fails the build.
"""

from __future__ import annotations

from datetime import date, time, timedelta

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.security import as_utc, hash_password, utcnow
from app.db.base import Base
from app.db.models import (
    Business,
    BusinessMember,
    MemberRole,
    PaymentStatus,
    PlanCode,
    PortfolioImage,
    Resource,
    Review,
    ReviewStatus,
    Service,
    Subscription,
    SubscriptionStatus,
    User,
    WaitlistEntry,
    WaitlistStatus,
    WorkingHours,
)
from app.db.session import get_db
from app.main import create_app
from app.services.billing import confirm_payment, request_manual_payment
from app.services.plans import entitlements_for, get_plan, has_feature
from app.services.reviews import ReviewError, add_review, rating_summary

OWNER_EMAIL = "owner@openslot.test"
OWNER_PASSWORD = "supersecret"


def open_day() -> date:
    """Next working day of the seeded business (Sunday is its day off)."""
    day = date.today() + timedelta(days=2)
    while day.weekday() == 6:
        day += timedelta(days=1)
    return day


def closed_day() -> date:
    day = date.today() + timedelta(days=1)
    while day.weekday() != 6:
        day += timedelta(days=1)
    return day


@pytest_asyncio.fixture
async def env(tmp_path):
    """Logged-in owner of a trialing (Pro-entitled) business."""
    db_path = tmp_path / "growth.db"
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
        user = User(
            email=OWNER_EMAIL,
            password_hash=hash_password(OWNER_PASSWORD),
            full_name="Власниця",
        )
        session.add(user)
        await session.flush()
        business = Business(name="Студія Тест", slug="studiatest")
        session.add(business)
        await session.flush()
        session.add(BusinessMember(business_id=business.id, user_id=user.id, role=MemberRole.owner))
        session.add(Resource(business_id=business.id, name="Основний"))
        session.add(
            Service(business_id=business.id, name="Манікюр", price=500, duration_minutes=60)
        )
        # Mon–Sat open, Sunday closed: gives both a bookable day and a full day.
        for weekday in range(7):
            session.add(
                WorkingHours(
                    business_id=business.id,
                    weekday=weekday,
                    start_time=time(9, 0),
                    end_time=time(20, 0),
                    is_day_off=weekday == 6,
                )
            )
        session.add(
            Subscription(
                business_id=business.id,
                status=SubscriptionStatus.trialing,
                trial_ends_at=utcnow() + timedelta(days=14),
                plan_code=PlanCode.pro.value,
                price_uah=get_plan("pro").price_uah,
            )
        )
        await session.commit()
        business_id = business.id

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=False
    ) as client:
        r = await client.post(
            "/auth/login", data={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
        )
        assert r.status_code == 302, "owner login should succeed"
        yield client, Session, business_id

    app.dependency_overrides.clear()
    await engine.dispose()


# ---------------------------------------------------------------- pricing ----


def test_new_price_matrix():
    assert get_plan("start").price_uah == 0
    assert get_plan("basic").price_uah == 399
    assert get_plan("pro").price_uah == 799
    assert get_plan("plus").price_uah == 1299
    assert get_plan("business").price_uah is None


def test_prices_increase_monotonically():
    prices = [get_plan(code).price_uah for code in ("start", "basic", "pro", "plus")]
    assert prices == sorted(prices)
    assert len(set(prices)) == len(prices)


def test_annual_price_gives_two_months_free():
    pro = get_plan("pro")
    assert pro.price_annual_uah == pro.price_uah * 10
    assert pro.annual_savings_uah == pro.price_uah * 2
    assert pro.price_annual_per_month_uah < pro.price_uah
    assert get_plan("start").price_annual_uah is None
    assert get_plan("business").price_annual_uah is None


def test_paid_tiers_unlock_growth_features():
    assert get_plan("start").reviews is False
    assert get_plan("start").portfolio_limit == 0
    assert get_plan("basic").reviews is True
    assert get_plan("basic").waitlist is False
    assert get_plan("pro").waitlist is True
    assert (
        get_plan("basic").portfolio_limit
        < get_plan("pro").portfolio_limit
        < get_plan("plus").portfolio_limit
    )


def test_has_feature_covers_new_entitlements():
    sub = Subscription(
        business_id=1,
        status=SubscriptionStatus.active,
        trial_ends_at=utcnow(),
        plan_code=PlanCode.start.value,
    )
    assert has_feature(sub, "reviews") is False
    assert has_feature(sub, "waitlist") is False
    assert has_feature(sub, "portfolio") is False

    sub.plan_code = PlanCode.pro.value
    assert has_feature(sub, "reviews") is True
    assert has_feature(sub, "waitlist") is True
    assert has_feature(sub, "portfolio") is True


@pytest.mark.asyncio
async def test_pricing_page_shows_new_numbers_and_annual_tease():
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/pricing")
    assert r.status_code == 200
    body = r.text
    assert "399" in body and "799" in body and "1299" in body
    assert str(get_plan("pro").price_annual_uah) in body
    assert "Найпопулярніший" not in body
    assert "Ціни опцій" in body
    assert "комісі" in body
    assert "Збери свій OpenSlot" in body
    assert "0 грн назавжди" not in body
    assert "назавжди" not in body
    assert "Start" not in body
    from app.services.subscription_builder import min_price_uah

    floor = min_price_uah()
    assert floor >= 199 and str(floor) in body
    assert 'id="builder"' in body
    assert "Усі можливості Pro" not in body
    assert "0% з запису" in body
    assert "Що входить" in body
    assert 'id="includes"' in body


COMPETITOR_MARKERS = (
    "altegio",
    "yclients",
    "fresha",
    "booksy",
    "dikidi",
    "easyweek",
    "bety",
    "pyfo",
    "simplybook",
    "setmore",
    "treatwell",
    "конкурент",
)

PUBLIC_MARKETING_PATHS = ("/", "/pricing", "/about", "/use-cases", "/contacts")


def _competitor_hits(html: str) -> list[str]:
    lowered = html.lower()
    return [marker for marker in COMPETITOR_MARKERS if marker in lowered]


@pytest.mark.asyncio
async def test_landing_sells_before_it_asks_for_money():
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/")
    body = r.text
    assert r.status_code == 200
    for hook in ("mkt-v2-doors", "faq-item", "mkt-v2-builder", "sticky-cta"):
        assert hook in body, f"landing lost its {hook} conversion block"
    assert "Збери свій OpenSlot" in body
    assert "хаосу в Direct" in body
    assert "Зробити тестовий запис" in body
    assert 'href="/migrate"' in body
    # final CTA secondary → pricing/builder; hero keeps /migrate
    cta = body[body.find('id="cta"') :]
    assert 'href="/pricing"' in cta or 'href="#builder-teaser"' in cta
    hero = body[body.find("mkt-v2-hero") : body.find("mkt-v2-doors")]
    assert 'href="/migrate"' in hero
    assert "0 грн назавжди" not in body
    assert "назавжди" not in body
    assert "можливостями Pro" not in body
    assert str(get_plan("basic").price_uah) in body
    from app.services.subscription_builder import min_price_uah

    floor = min_price_uah()
    assert floor >= 199 and str(floor) in body
    assert "0% з запису" in body
    assert "Що входить" in body
    assert 'id="includes"' in body


@pytest.mark.asyncio
async def test_marketing_pages_have_no_competitor_names():
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            for path in PUBLIC_MARKETING_PATHS:
                r = await client.get(path)
                assert r.status_code == 200, path
                hits = _competitor_hits(r.text)
                assert hits == [], f"{path} still names competitors: {hits}"


MANUAL_PAY_MARKERS = (
    "я оплатив",
    "оплата вручну",
    "ручним підтвердженням оплати",
    "підтверджує платні плани вручну",
    "автооплата не підключена",
    "підтвердити ручний переказ",
)


@pytest.mark.asyncio
async def test_public_and_cabinet_copy_does_not_advertise_manual_payment():
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            for path in PUBLIC_MARKETING_PATHS:
                r = await client.get(path)
                assert r.status_code == 200, path
                lowered = r.text.lower()
                hits = [m for m in MANUAL_PAY_MARKERS if m in lowered]
                assert hits == [], f"{path} still mentions manual payment: {hits}"


OWNER_NAV_PATHS = (
    "/app",
    "/app/appointments",
    "/app/services",
    "/app/schedule",
    "/app/customers",
    "/app/blocks",
    "/app/reviews",
    "/app/portfolio",
    "/app/waitlist",
    "/app/bot-builder",
    "/app/templates",
    "/app/bot",
    "/app/billing",
    "/app/referrals",
    "/app/settings",
)


@pytest.mark.asyncio
async def test_owner_nav_pages_render_without_competitor_names(env):
    client, _Session, _business_id = env
    for path in OWNER_NAV_PATHS:
        r = await client.get(path)
        assert r.status_code == 200, path
        hits = _competitor_hits(r.text)
        assert hits == [], f"{path} still names competitors: {hits}"

    qr = await client.get("/app/qr.svg")
    assert qr.status_code == 200
    assert qr.headers["content-type"].startswith("image/svg+xml")


@pytest.mark.asyncio
async def test_app_cabinet_redirects_when_logged_out():
    """SPA cutover: unauthenticated /app serves React; client routes to /auth/login."""
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/app", follow_redirects=False, headers={"Accept": "text/html"})
    assert r.status_code == 200
    assert 'id="root"' in r.text


# ---------------------------------------------------------------- billing ----


@pytest.mark.asyncio
async def test_annual_payment_bills_ten_months_and_extends_a_year(env):
    _client, Session, business_id = env
    async with Session() as session:
        payment = await request_manual_payment(
            session, business_id, plan_code="pro", period="annual"
        )
        await session.commit()
        assert payment.period_months == 12
        assert payment.amount_uah == get_plan("pro").price_annual_uah

        await confirm_payment(session, payment.id)
        await session.commit()

        sub = (
            await session.execute(
                select(Subscription).where(Subscription.business_id == business_id)
            )
        ).scalar_one()
        assert sub.status == SubscriptionStatus.active
        assert sub.billing_period == "annual"
        assert (as_utc(sub.current_period_end) - utcnow()).days > 300


@pytest.mark.asyncio
async def test_monthly_payment_still_bills_one_month(env):
    _client, Session, business_id = env
    async with Session() as session:
        payment = await request_manual_payment(session, business_id, plan_code="basic")
        await session.commit()
        assert payment.period_months == 1
        assert payment.amount_uah == get_plan("basic").price_uah
        assert payment.status == PaymentStatus.pending


@pytest.mark.asyncio
async def test_billing_page_offers_both_periods(env):
    client, _Session, _business_id = env
    spa = await client.get("/app/billing?plan=pro&period=annual", headers={"Accept": "text/html"})
    assert spa.status_code == 200
    assert 'id="root"' in spa.text
    r = await client.get("/api/cabinet/billing?plan=pro&period=annual")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["period"] == "annual"
    assert body["plan_code"] == "pro"
    annual = get_plan("pro").price_annual_uah
    plans = {p["code"]: p for p in body["plans"]}
    assert plans["pro"]["price_annual_uah"] == annual


# ---------------------------------------------------------------- reviews ----


@pytest.mark.asyncio
async def test_review_is_queued_for_moderation_not_published(env):
    client, Session, business_id = env
    r = await client.post(
        "/b/studiatest/review",
        data={"author_name": "Олена", "rating": "5", "comment": "Дуже сподобалось"},
    )
    assert r.status_code == 302

    async with Session() as session:
        review = (
            await session.execute(select(Review).where(Review.business_id == business_id))
        ).scalar_one()
        assert review.status == ReviewStatus.pending
        summary = await rating_summary(session, business_id)
        assert summary.count == 0, "unmoderated review must not affect public rating"

    page = await client.get("/b/studiatest")
    assert "Дуже сподобалось" not in page.text


@pytest.mark.asyncio
async def test_owner_publishes_review_and_it_appears_publicly(env):
    client, Session, business_id = env
    await client.post(
        "/b/studiatest/review",
        data={"author_name": "Олена", "rating": "5", "comment": "Найкращий манікюр"},
    )
    async with Session() as session:
        review_id = (
            await session.execute(select(Review.id).where(Review.business_id == business_id))
        ).scalar_one()

    r = await client.post(f"/app/reviews/{review_id}/status", data={"status": "published"})
    assert r.status_code == 302

    page = await client.get("/b/studiatest")
    assert "Найкращий манікюр" in page.text

    async with Session() as session:
        summary = await rating_summary(session, business_id)
        assert summary.count == 1
        assert summary.average == 5.0


@pytest.mark.asyncio
async def test_owner_reply_shows_under_published_review(env):
    client, Session, business_id = env
    await client.post(
        "/b/studiatest/review",
        data={"author_name": "Ігор", "rating": "4", "comment": "Добре"},
    )
    async with Session() as session:
        review_id = (
            await session.execute(select(Review.id).where(Review.business_id == business_id))
        ).scalar_one()
    await client.post(f"/app/reviews/{review_id}/status", data={"status": "published"})
    await client.post(
        f"/app/reviews/{review_id}/reply", data={"owner_reply": "Дякуємо, чекаємо знову"}
    )

    page = await client.get("/b/studiatest")
    assert "Дякуємо, чекаємо знову" in page.text


@pytest.mark.asyncio
async def test_review_rating_is_validated(env):
    _client, Session, business_id = env
    async with Session() as session:
        for bad in ("0", "6", "не число"):
            with pytest.raises(ReviewError):
                await add_review(
                    session,
                    business_id=business_id,
                    author_name="X",
                    rating=bad,
                    comment="",
                )
        with pytest.raises(ReviewError):
            await add_review(
                session, business_id=business_id, author_name="  ", rating="5", comment=""
            )


@pytest.mark.asyncio
async def test_reviews_dashboard_renders(env):
    client, _Session, _business_id = env
    r = await client.get("/app/reviews")
    assert r.status_code == 200
    assert "Відгуки клієнтів" in r.text


# --------------------------------------------------------------- waitlist ----


@pytest.mark.asyncio
async def test_waitlist_entry_is_stored_for_the_owner(env):
    client, Session, business_id = env
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    r = await client.post(
        "/b/studiatest/waitlist",
        data={
            "name": "Марія",
            "phone": "+380501112233",
            "desired_date": tomorrow,
            "note": "будь-який ранок",
        },
    )
    assert r.status_code == 302

    async with Session() as session:
        entry = (
            await session.execute(
                select(WaitlistEntry).where(WaitlistEntry.business_id == business_id)
            )
        ).scalar_one()
        assert entry.customer_name == "Марія"
        assert entry.status == WaitlistStatus.open
        assert entry.desired_date.isoformat() == tomorrow

    page = await client.get("/app/waitlist")
    assert "Марія" in page.text


@pytest.mark.asyncio
async def test_full_day_offers_the_waitlist_instead_of_a_dead_end(env):
    client, Session, business_id = env
    async with Session() as session:
        service_id = (
            await session.execute(select(Service.id).where(Service.business_id == business_id))
        ).scalar_one()

    page = await client.get(f"/b/studiatest?service_id={service_id}&day={closed_day().isoformat()}")
    assert page.status_code == 200
    assert "На цей день зайнято" in page.text
    assert "Обрати іншу дату" in page.text
    assert "Лист очікування" in page.text
    assert 'action="/b/studiatest/waitlist"' in page.text


@pytest.mark.asyncio
async def test_waitlist_rejects_incomplete_contact(env):
    client, Session, business_id = env
    r = await client.post("/b/studiatest/waitlist", data={"name": "", "phone": ""})
    assert r.status_code == 302
    async with Session() as session:
        rows = (
            (
                await session.execute(
                    select(WaitlistEntry).where(WaitlistEntry.business_id == business_id)
                )
            )
            .scalars()
            .all()
        )
        assert rows == []


@pytest.mark.asyncio
async def test_owner_moves_waitlist_entry_forward(env):
    client, Session, business_id = env
    await client.post("/b/studiatest/waitlist", data={"name": "Ірина", "phone": "+380671112233"})
    async with Session() as session:
        entry_id = (
            await session.execute(
                select(WaitlistEntry.id).where(WaitlistEntry.business_id == business_id)
            )
        ).scalar_one()

    r = await client.post(f"/app/waitlist/{entry_id}/status", data={"status": "contacted"})
    assert r.status_code == 302
    async with Session() as session:
        entry = await session.get(WaitlistEntry, entry_id)
        assert entry.status == WaitlistStatus.contacted


# -------------------------------------------------- settings and policies ----


@pytest.mark.asyncio
async def test_policies_reach_the_client_before_confirmation(env):
    client, Session, business_id = env
    r = await client.post(
        "/app/settings",
        data={
            "name": "Студія Тест",
            "phone": "+380441112233",
            "address": "Київ, Хрещатик 1",
            "instagram_url": "https://instagram.com/studia",
            "about": "Манікюр і педикюр у центрі",
            "cancellation_policy": "Скасування безкоштовне за 4 години до візиту.",
            "prepay_note": "Передоплата 300 грн для складних робіт.",
        },
    )
    assert r.status_code == 302

    async with Session() as session:
        business = await session.get(Business, business_id)
        assert business.cancellation_policy.startswith("Скасування безкоштовне")
        service_id = (
            await session.execute(select(Service.id).where(Service.business_id == business_id))
        ).scalar_one()

    # the policy block lives on the final step, next to the confirm button
    page = await client.get(f"/b/studiatest?service_id={service_id}&day={open_day().isoformat()}")
    assert page.status_code == 200
    assert "Підтвердити запис" in page.text, "expected a bookable day with free slots"
    assert "Скасування безкоштовне за 4 години до візиту." in page.text
    assert "Передоплата 300 грн" in page.text

    landing = await client.get("/b/studiatest")
    assert "Манікюр і педикюр у центрі" in landing.text
    assert "Київ, Хрещатик 1" in landing.text


@pytest.mark.asyncio
async def test_settings_rejects_empty_name(env):
    client, Session, business_id = env
    await client.post("/app/settings", data={"name": "   "})
    async with Session() as session:
        business = await session.get(Business, business_id)
        assert business.name == "Студія Тест"


# -------------------------------------------------------- portfolio and QR ----


@pytest.mark.asyncio
async def test_portfolio_image_shows_on_public_page(env):
    client, Session, business_id = env
    async with Session() as session:
        session.add(
            PortfolioImage(
                business_id=business_id,
                image_path="uploads/portfolio/1/work_test.png",
                caption="Складне фарбування",
            )
        )
        await session.commit()

    page = await client.get("/b/studiatest")
    assert "Складне фарбування" in page.text
    assert "uploads/portfolio/1/work_test.png" in page.text

    dashboard = await client.get("/app/portfolio")
    assert dashboard.status_code == 200


@pytest.mark.asyncio
async def test_portfolio_upload_requires_a_file(env):
    client, _Session, _business_id = env
    r = await client.post("/app/portfolio", data={"caption": "без файлу"})
    assert r.status_code == 302


@pytest.mark.asyncio
async def test_qr_endpoint_returns_svg_for_the_booking_link(env):
    client, _Session, _business_id = env
    r = await client.get("/app/qr.svg")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/svg+xml")
    assert r.text.lstrip().startswith("<svg")

    download = await client.get("/app/qr.svg?download=1")
    assert "attachment" in download.headers["content-disposition"]


@pytest.mark.asyncio
async def test_dashboard_shows_progress_qr_and_share_kit(env):
    """SPA cutover: /app is React shell; activation + public URL via JSON."""
    client, _Session, _business_id = env
    spa = await client.get("/app", headers={"Accept": "text/html"})
    assert spa.status_code == 200
    assert 'id="root"' in spa.text
    home = await client.get("/api/cabinet/home")
    assert home.status_code == 200, home.text
    body = home.json()
    assert body["next_step"] is not None or body["setup_percent"] == 100
    assert "/b/" in body["public_url"]
    qr = await client.get("/app/qr.svg")
    assert qr.status_code == 200
    assert qr.headers["content-type"].startswith("image/svg+xml")


# ------------------------------------------------------- entitlement gates ----


@pytest.mark.asyncio
async def test_start_plan_cannot_publish_reviews_or_join_waitlist(env):
    client, Session, business_id = env
    async with Session() as session:
        sub = (
            await session.execute(
                select(Subscription).where(Subscription.business_id == business_id)
            )
        ).scalar_one()
        sub.status = SubscriptionStatus.active
        sub.plan_code = PlanCode.start.value
        sub.current_period_end = None
        await session.commit()
        assert entitlements_for(sub).code == PlanCode.start.value

    r = await client.post(
        "/b/studiatest/review",
        data={"author_name": "Х", "rating": "5", "comment": "нічого"},
    )
    assert r.status_code == 302
    r = await client.post("/b/studiatest/waitlist", data={"name": "Х", "phone": "+380501112233"})
    assert r.status_code == 302

    async with Session() as session:
        assert (
            await session.execute(select(Review).where(Review.business_id == business_id))
        ).scalars().all() == []
        assert (
            await session.execute(
                select(WaitlistEntry).where(WaitlistEntry.business_id == business_id)
            )
        ).scalars().all() == []
