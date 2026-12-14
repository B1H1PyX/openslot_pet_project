"""Shops, cafe orders, Telegram add-ons, admin platform controls."""

from __future__ import annotations

from decimal import Decimal

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.security import hash_password
from app.db.base import Base
from app.db.models import (
    Business,
    Product,
    User,
)
from app.db.session import get_db
from app.main import create_app
from app.services.addons import addon_price_uah, effective_bot_channel, has_miniapp
from app.services.billing import amount_due_uah
from app.services.orders import create_order
from app.services.plans import get_plan
from app.services.platform import set_platform_cache
from app.services.vertical_templates import NICHE_ORDER, get_template, list_templates

OWNER_EMAIL = "shop@openslot.test"
OWNER_PASSWORD = "supersecret"


@pytest_asyncio.fixture
async def shop_env(tmp_path):
    set_platform_cache({})
    db_path = tmp_path / "shop.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def override_get_db():
        async with Session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db

    from app.services.onboarding import create_business_for_user

    async with Session() as session:
        user = User(
            email=OWNER_EMAIL,
            password_hash=hash_password(OWNER_PASSWORD),
            full_name="Власник",
        )
        session.add(user)
        await session.flush()
        await create_business_for_user(
            session, user, name="Бутик Тест", mode="shop", business_type="clothing"
        )
        await session.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=False
    ) as client:
        r = await client.post(
            "/auth/login", data={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
        )
        assert r.status_code == 302
        yield client, Session

    app.dependency_overrides.clear()
    await engine.dispose()
    set_platform_cache({})


@pytest.mark.asyncio
async def test_cabinet_uses_sidebar_nav(shop_env):
    """SPA owns /app home; shop nav remains on Jinja product pages."""
    client, _ = shop_env
    r = await client.get("/app", headers={"Accept": "text/html"})
    assert r.status_code == 200
    assert 'id="root"' in r.text
    products = await client.get("/app/products")
    assert products.status_code == 200
    assert "Товари" in products.text or "товар" in products.text.lower()


@pytest.mark.asyncio
async def test_product_create_and_public_order(shop_env):
    client, Session = shop_env
    r = await client.post(
        "/app/products",
        data={
            "name": "Футболка",
            "price": "890",
            "category": "Одяг",
            "description": "oversize",
            "sku": "T1",
            "stock": "10",
        },
    )
    assert r.status_code == 302

    async with Session() as session:
        from sqlalchemy import select

        business = (await session.execute(select(Business))).scalar_one()
        product = (await session.execute(select(Product))).scalar_one()
        slug = business.slug
        assert product.name == "Футболка"

    store = await client.get(f"/b/{slug}")
    assert store.status_code == 200
    assert "Футболка" in store.text
    assert "Каталог" in store.text or "Одяг" in store.text

    order = await client.post(
        f"/b/{slug}/order",
        data={
            "name": "Олена",
            "phone": "+380501112233",
            "fulfillment": "pickup",
            f"qty_{product.id}": "2",
        },
    )
    assert order.status_code == 302

    orders_page = await client.get("/app/orders")
    assert orders_page.status_code == 200
    assert "Олена" in orders_page.text
    assert "1780" in orders_page.text or "Футболка" in orders_page.text


@pytest.mark.asyncio
async def test_qr_kit_and_crm_pages(shop_env):
    client, _ = shop_env
    qr = await client.get("/app/qr")
    assert qr.status_code == 200
    assert "QR-коди" in qr.text
    crm = await client.get("/app/crm")
    assert crm.status_code == 200
    assert "KeyCRM" in crm.text
    assert "HubSpot" in crm.text
    assert "Bitrix24" in crm.text


@pytest.mark.asyncio
async def test_addon_pricing_on_top_of_plan():
    from datetime import timedelta

    from app.core.security import utcnow
    from app.db.models import Subscription, SubscriptionStatus

    sub = Subscription(
        business_id=1,
        status=SubscriptionStatus.active,
        trial_ends_at=utcnow() + timedelta(days=1),
        plan_code="pro",
        bot_channel="text",
    )
    amount, _ = amount_due_uah(sub, "pro", "monthly", "text")
    assert amount == get_plan("pro").price_uah + addon_price_uah("text")
    both, _ = amount_due_uah(sub, "pro", "monthly", "both")
    assert both == get_plan("pro").price_uah + addon_price_uah("both")
    assert addon_price_uah("miniapp") == 150
    assert effective_bot_channel(sub) == "text"
    sub.status = SubscriptionStatus.trialing
    assert has_miniapp(sub)


def test_shop_and_cafe_templates_exist():
    ids = {t.id for t in list_templates()}
    assert "clothing_small" in ids
    assert "bakery_small" in ids
    assert "pizza_medium" in ids
    assert "flowers_medium" in ids
    assert "cosmetics_shop_large" in ids
    assert "dental_small" in ids
    cafe = get_template("cafe_small")
    assert cafe is not None
    assert cafe.mode == "hospitality"
    assert cafe.order_label
    assert cafe.suggested_products
    shop = get_template("clothing_small")
    assert shop is not None
    assert shop.mode == "shop"
    assert shop.suggested_products
    assert len(list_templates()) == len(NICHE_ORDER) * 3


@pytest.mark.asyncio
async def test_pricing_shows_channel_addons():
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/pricing")
    assert r.status_code == 200
    # Builder-first pricing: channel options are plain-UA SKUs, not legacy "Mini App".
    assert "конструктор" in r.text.lower() or "Збери свій" in r.text
    assert "Бот у Telegram" in r.text
    assert "Вітрина в Telegram" in r.text
    assert "+50" in r.text or "50" in r.text


@pytest.mark.asyncio
async def test_create_order_helper(shop_env):
    _, Session = shop_env
    async with Session() as session:
        from sqlalchemy import select
        from sqlalchemy.orm import selectinload

        business = (
            await session.execute(select(Business).options(selectinload(Business.subscription)))
        ).scalar_one()
        product = Product(
            business_id=business.id,
            name="Капучино",
            price=Decimal("65"),
            category="Напої",
            is_active=True,
        )
        session.add(product)
        await session.flush()
        order = await create_order(
            session,
            business=business,
            items=[(product, 2)],
            customer_name="Ігор",
            customer_phone="+380671112233",
            fulfillment="dine_in",
            table_label="4",
        )
        await session.commit()
        assert order.total == Decimal("130")
        assert order.table_label == "4"


TINY_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de"
    "0000000c49444154789c63f8cf00000101000518d84e0000000049454e44ae426082"
)

SALON_EMAIL = "salon@openslot.test"


@pytest_asyncio.fixture
async def salon_env(tmp_path):
    db_path = tmp_path / "salon.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def override_get_db():
        async with Session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db

    from app.services.onboarding import create_business_for_user

    async with Session() as session:
        user = User(
            email=SALON_EMAIL,
            password_hash=hash_password(OWNER_PASSWORD),
            full_name="Салон",
        )
        session.add(user)
        await session.flush()
        await create_business_for_user(
            session, user, name="Студія Тест", mode="appointments", business_type="beauty"
        )
        await session.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=False
    ) as client:
        r = await client.post(
            "/auth/login", data={"email": SALON_EMAIL, "password": OWNER_PASSWORD}
        )
        assert r.status_code == 302
        yield client, Session

    app.dependency_overrides.clear()
    await engine.dispose()
    set_platform_cache({})


@pytest.mark.asyncio
async def test_product_delete_keeps_order_history(shop_env):
    client, Session = shop_env
    created = await client.post(
        "/app/products",
        data={
            "name": "Худі",
            "price": "1200",
            "category": "Одяг",
            "sku": "H1",
            "stock": "3",
        },
    )
    assert created.status_code == 302

    async with Session() as session:
        from sqlalchemy import select

        from app.db.models import OrderItem

        business = (await session.execute(select(Business))).scalar_one()
        product = (await session.execute(select(Product))).scalar_one()
        product_id = product.id
        slug = business.slug

    order = await client.post(
        f"/b/{slug}/order",
        data={
            "name": "Марія",
            "phone": "+380501110011",
            "fulfillment": "pickup",
            f"qty_{product_id}": "1",
        },
    )
    assert order.status_code == 302

    deleted = await client.post(f"/app/products/{product_id}/delete")
    assert deleted.status_code == 302

    catalog = await client.get("/app/products")
    assert catalog.status_code == 200
    assert "Худі" not in catalog.text

    store = await client.get(f"/b/{slug}")
    assert store.status_code == 200
    assert "Худі" not in store.text

    orders_page = await client.get("/app/orders")
    assert orders_page.status_code == 200
    assert "Худі" in orders_page.text

    async with Session() as session:
        from sqlalchemy import select

        from app.db.models import OrderItem

        assert (await session.execute(select(Product))).scalar_one_or_none() is None
        item = (await session.execute(select(OrderItem))).scalar_one()
        assert item.product_id is None
        assert item.name == "Худі"


@pytest.mark.asyncio
async def test_owner_catalog_shows_photo_and_public_shop_cards(shop_env):
    client, Session = shop_env
    created = await client.post(
        "/app/products",
        data={
            "name": "Кеди",
            "price": "2100",
            "category": "Взуття",
            "description": "білі",
            "sku": "S1",
            "stock": "5",
        },
        files={"image": ("kedy.png", TINY_PNG, "image/png")},
    )
    assert created.status_code == 302

    catalog = await client.get("/app/products")
    assert catalog.status_code == 200
    assert "Кеди" in catalog.text
    assert "product-card" in catalog.text
    assert "/static/uploads/products/" in catalog.text
    assert 'action="/app/products/' in catalog.text and "/delete" in catalog.text

    async with Session() as session:
        from sqlalchemy import select

        slug = (await session.execute(select(Business))).scalar_one().slug
        product = (await session.execute(select(Product))).scalar_one()
        assert product.image_path

    store = await client.get(f"/b/{slug}")
    assert store.status_code == 200
    assert "Кеди" in store.text
    assert "pb-product-card" in store.text
    assert "/static/uploads/products/" in store.text
    assert "pb-cart-bar" in store.text
    assert "pb-qty" in store.text
    assert "Онлайн-магазин" in store.text
    assert "pb-steps" not in store.text


@pytest.mark.asyncio
async def test_service_delete_unused(salon_env):
    client, Session = salon_env
    created = await client.post(
        "/app/services",
        data={"name": "Стрижка", "price": "400", "duration_minutes": "45"},
    )
    assert created.status_code == 302

    async with Session() as session:
        from sqlalchemy import select

        from app.db.models import Service

        service = (await session.execute(select(Service))).scalar_one()
        service_id = service.id

    listed = await client.get("/api/cabinet/services")
    assert listed.status_code == 200
    assert "Стрижка" in [s["name"] for s in listed.json()["services"]]

    deleted = await client.post(f"/app/services/{service_id}/delete")
    assert deleted.status_code == 302

    listed2 = await client.get("/api/cabinet/services")
    assert listed2.status_code == 200
    assert listed2.json()["services"] == []

    async with Session() as session:
        from sqlalchemy import select

        from app.db.models import Service

        assert (await session.execute(select(Service))).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_service_delete_keeps_appointment_history(salon_env):
    client, Session = salon_env
    created = await client.post(
        "/app/services",
        data={"name": "Фарбування", "price": "900", "duration_minutes": "90"},
    )
    assert created.status_code == 302

    async with Session() as session:
        from datetime import date, timedelta

        from sqlalchemy import select
        from sqlalchemy.orm import selectinload

        from app.db.models import Service
        from app.services.booking import create_appointment, get_available_slots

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
            day += timedelta(days=1)
        assert slots
        await create_appointment(
            session,
            business=business,
            service=service,
            starts_at=slots[0],
            customer_name="Оксана",
            customer_phone="+380671234567",
        )
        await session.commit()
        service_id = service.id

    deleted = await client.post(f"/app/services/{service_id}/delete")
    assert deleted.status_code == 302

    services_page = await client.get("/api/cabinet/services")
    assert services_page.status_code == 200
    assert "Фарбування" not in [s["name"] for s in services_page.json()["services"]]

    appointments = await client.get("/api/cabinet/appointments")
    assert appointments.status_code == 200
    labels = " ".join(
        f"{a.get('service_name', '')} {a.get('customer_name', '')}"
        for a in appointments.json()["appointments"]
    )
    assert "Фарбування" in labels
    assert "Оксана" in labels

    async with Session() as session:
        from sqlalchemy import select

        from app.db.models import Appointment, Service

        assert (await session.execute(select(Service))).scalar_one_or_none() is None
        appt = (await session.execute(select(Appointment))).scalar_one()
        assert appt.service_id is None
        assert appt.service_label == "Фарбування"


@pytest.mark.asyncio
async def test_bot_builder_saves_theme_and_layout_to_miniapp(shop_env):
    client, Session = shop_env
    page = await client.get("/app/bot-builder")
    assert page.status_code == 200
    assert "data-miniapp-preview" in page.text
    assert 'data-preview-pane="miniapp"' in page.text
    assert 'data-preview-pane="text"' in page.text
    assert "data-builder-form" in page.text
    assert 'name="theme_id"' in page.text
    assert "data-theme-accent" in page.text
    assert "data-theme-bg" in page.text
    assert "Night" in page.text
    assert "Плитки" in page.text
    assert "/static/js/preview.js" in page.text

    save = await client.post(
        "/app/bot-builder",
        data={
            "current_step": "welcome",
            "preview_channel": "miniapp",
            "bot_display_name": "Бутик",
            "theme_id": "night",
            "layout_id": "tiles",
            "text_welcome": "Привіт",
            "nav_back": "Назад",
            "nav_cancel": "Скасувати",
            "btn_catalog": "Каталог",
        },
    )
    assert save.status_code == 302

    async with Session() as session:
        from sqlalchemy import select

        business = (await session.execute(select(Business))).scalar_one()
        assert business.theme_id == "night"
        assert business.layout_id == "tiles"
        slug = business.slug

    preview = await client.get("/app/bot-builder?channel=miniapp")
    assert preview.status_code == 200
    assert "--theme-bg:#0b1220" in preview.text.replace(" ", "")
    assert "ma-layout-tiles" in preview.text
    assert 'value="night"' in preview.text and "checked" in preview.text

    mini = await client.get(f"/m/{slug}")
    assert mini.status_code == 200
    assert "--theme-bg:#0b1220" in mini.text.replace(" ", "")
    assert "ma-layout-tiles" in mini.text

    public = await client.get(f"/b/{slug}")
    assert public.status_code == 200
    compact_public = public.text.replace(" ", "")
    assert "--theme-bg:#0b1220" in compact_public
    assert "pb-layout-tiles" in public.text or "ma-layout-tiles" in public.text


@pytest.mark.asyncio
async def test_bot_builder_storefront_preview_is_visible_without_channel_query(shop_env):
    client, _Session = shop_env
    page = await client.get("/app/bot-builder")
    assert page.status_code == 200
    opener = page.text.split('data-preview-pane="miniapp"', 1)[1].split(">", 1)[0]
    assert "hidden" not in opener
    assert "preview.js?" in page.text

    save = await client.post(
        "/app/bot-builder",
        data={
            "current_step": "welcome",
            "preview_channel": "text",
            "bot_display_name": "Бутик",
            "theme_id": "sand",
            "layout_id": "list",
            "text_welcome": "Привіт",
            "nav_back": "Назад",
            "nav_cancel": "Скасувати",
            "btn_catalog": "Каталог",
        },
    )
    assert save.status_code == 302
    assert "channel=miniapp" in (save.headers.get("location") or "")


@pytest.mark.asyncio
async def test_marketing_and_app_shells_expose_site_theme_toggle():
    """Marketing: ghost toggle in header. No floating theme island."""
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            home = await client.get("/")
            login = await client.get("/auth/login", headers={"Accept": "text/html"})
    assert home.status_code == 200
    assert "data-theme-toggle" in home.text
    assert "openslot-theme" in home.text
    assert "theme-toggle-ghost" in home.text
    assert "mkt-header" in home.text
    assert "theme-island" not in home.text
    assert "theme-fab" not in home.text
    assert "data-theme-island" not in home.text
    # /auth/login is SPA shell after cutover
    assert login.status_code == 200
    assert 'id="root"' in login.text


@pytest.mark.asyncio
async def test_cabinet_theme_toggle_in_profile_and_settings_not_island(shop_env):
    """SPA /app shell + Jinja settings keep theme controls (no floating island)."""
    client, _Session = shop_env
    home = await client.get("/app", headers={"Accept": "text/html"})
    settings = await client.get("/app/settings")
    assert home.status_code == 200
    assert 'id="root"' in home.text
    assert "theme-island" not in home.text
    assert "theme-fab" not in home.text
    assert settings.status_code == 200
    assert "data-app-settings-theme" in settings.text
    assert "data-theme-toggle" in settings.text


def test_storefront_themes_are_visibly_distinct():
    from app.services.themes import THEMES, get_theme, theme_style_attr

    teal = get_theme("teal")
    night = get_theme("night")
    sand = get_theme("sand")
    clay = get_theme("clay")
    assert teal.vars["--theme-accent"] != night.vars["--theme-accent"]
    assert teal.vars["--theme-bg"] != night.vars["--theme-bg"]
    assert sand.vars["--theme-accent"] != teal.vars["--theme-accent"]
    assert clay.vars["--theme-accent"] != sand.vars["--theme-accent"]
    assert clay.vars["--theme-accent"] != teal.vars["--theme-accent"]
    style = theme_style_attr("night").replace(" ", "")
    assert "--theme-bg:#0b1220" in style
    assert "--accent:#2dd4bf" in style
    accents = {theme.vars["--theme-accent"] for theme in THEMES.values()}
    assert len(accents) >= 6


@pytest.mark.asyncio
async def test_public_booking_and_miniapp_consume_theme_aliases(shop_env):
    from sqlalchemy import select

    client, Session = shop_env
    async with Session() as session:
        business = (await session.execute(select(Business))).scalar_one()
        business.theme_id = "sand"
        await session.commit()
        slug = business.slug

    page = await client.get(f"/b/{slug}")
    assert page.status_code == 200
    compact = page.text.replace(" ", "")
    assert "--theme-accent:" in compact
    assert "--accent:" in compact

    mini = await client.get(f"/m/{slug}")
    assert mini.status_code == 200
    assert "--accent:" in mini.text.replace(" ", "")
