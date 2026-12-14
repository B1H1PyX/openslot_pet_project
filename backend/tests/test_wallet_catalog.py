"""Addon-assembled subscription, wallet balance, and referral bonuses."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.security import utcnow
from app.db.models import Subscription, SubscriptionStatus, User
from app.services.billing_catalog import (
    addon_qty_price_uah,
    entitlements_from_qty,
    parse_addon_qty,
    qty_from_form,
    sku_price_uah,
)
from app.services.plans import entitlements_for
from app.services.platform import platform_payment_instructions, set_platform_cache
from app.services.wallet import (
    WalletError,
    credit_wallet,
    debit_wallet,
    get_or_create_wallet,
)
from tests.test_expansion import shop_env  # noqa: F401


def test_payment_instructions_drop_manual_pay_cta():
    set_platform_cache(
        {
            "payment_instructions": "Картка 4149.\nНатисніть «Я оплатив».",
        }
    )
    try:
        text = platform_payment_instructions()
        assert "Я оплатив" not in text
        assert "4149" in text
    finally:
        set_platform_cache({})


def test_product_pack_costs_twenty_and_adds_hundred_items():
    assert sku_price_uah("extra_products") == 20
    qty = parse_addon_qty({"extra_products": 2})
    assert addon_qty_price_uah(qty) == 40
    ent = entitlements_from_qty(qty)
    assert ent.max_products == 8 + 200


def test_extra_project_costs_hundred_and_adds_one_slot():
    assert sku_price_uah("extra_project") == 100
    ent = entitlements_from_qty({"extra_project": 1})
    assert ent.max_projects == 1 + 1


def test_feature_addon_form_values_are_on_or_off():
    assert qty_from_form({"qty_crm": "1", "qty_extra_products": "2"}) == {
        "crm": 1,
        "extra_products": 2,
    }
    assert qty_from_form({"qty_crm": "on", "qty_email": "true"}) == {"crm": 1, "email": 1}
    assert qty_from_form({"qty_extra_products": "3"}) == {"extra_products": 3}
    assert "crm" not in qty_from_form({"qty_extra_products": "1"})


def test_crm_flag_is_a_feature_addon():
    ent = entitlements_from_qty({"crm": 1})
    assert ent.crm is False  # webhook flag stays plan-based; builtin CRM is add-on
    from app.services.addons import has_builtin_crm

    sub = Subscription(
        business_id=1,
        status=SubscriptionStatus.active,
        trial_ends_at=utcnow() + timedelta(days=1),
        plan_code="start",
        addon_qty={"crm": 1},
    )
    assert has_builtin_crm(sub) is True
    sub.addon_qty = {}
    sub.addon_codes = []
    assert has_builtin_crm(sub) is False


def test_active_qty_overrides_stored_plan_limits():
    sub = Subscription(
        business_id=1,
        status=SubscriptionStatus.active,
        trial_ends_at=utcnow() - timedelta(days=1),
        plan_code="start",
        addon_qty={"extra_services": 1, "photos": 1, "reviews": 1},
    )
    ent = entitlements_for(sub)
    assert ent.max_services == 1 + 5
    assert ent.service_photos is True
    assert ent.reviews is True


def test_trial_still_gets_pro_even_with_empty_qty():
    sub = Subscription(
        business_id=1,
        status=SubscriptionStatus.trialing,
        trial_ends_at=utcnow() + timedelta(days=7),
        plan_code="pro",
        addon_qty={},
    )
    ent = entitlements_for(sub)
    assert ent.code == "pro"
    assert ent.channel_gate is True


def test_admin_can_override_pack_price_and_unit():
    set_platform_cache(
        {
            "catalog": {
                "prices": {"extra_products": 25},
                "units": {"extra_products": 50},
            }
        }
    )
    try:
        assert sku_price_uah("extra_products") == 25
        ent = entitlements_from_qty({"extra_products": 2})
        assert ent.max_products == 8 + 100
        assert addon_qty_price_uah({"extra_products": 2}) == 50
    finally:
        set_platform_cache({})


@pytest.mark.asyncio
async def test_wallet_credit_debit_and_insufficient(tmp_path):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from app.db.base import Base

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'w.db'}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with Session() as db:
        user = User(email="w@test.local", password_hash="x", full_name="W")
        db.add(user)
        await db.flush()
        wallet = await credit_wallet(db, user.id, 100, kind="signup_bonus", note="старт")
        assert wallet.balance_uah == 100
        wallet = await debit_wallet(db, user.id, 40, kind="spend", note="аддони")
        assert wallet.balance_uah == 60
        with pytest.raises(WalletError):
            await debit_wallet(db, user.id, 61, kind="spend", note="забагато")
        from app.db.models import WalletLedger

        ledgers = (await db.execute(select(WalletLedger))).scalars().all()
        assert len(ledgers) == 2
    await engine.dispose()


@pytest.mark.asyncio
async def test_register_credits_signup_bonus(shop_env):
    from app.services.wallet import get_or_create_wallet

    client, Session = shop_env
    r = await client.post(
        "/auth/register",
        data={
            "email": "bonus@openslot.test",
            "password": "supersecret",
            "full_name": "Бонус",
            "business_name": "Студія Бонус",
        },
    )
    assert r.status_code == 302
    async with Session() as db:
        user = (
            await db.execute(select(User).where(User.email == "bonus@openslot.test"))
        ).scalar_one()
        wallet = await get_or_create_wallet(db, user.id)
        assert wallet.balance_uah == 100


@pytest.mark.asyncio
async def test_referral_credits_both_wallets(shop_env):
    client, Session = shop_env
    home = await client.get("/app/referrals")
    assert home.status_code == 200
    async with Session() as db:
        from app.db.models import ReferralCode

        code = (await db.execute(select(ReferralCode))).scalar_one().code
        referrer = (await db.execute(select(User))).scalar_one()
        before = (await get_or_create_wallet(db, referrer.id)).balance_uah

    r = await client.post(
        "/auth/register",
        data={
            "email": "ref@openslot.test",
            "password": "supersecret",
            "full_name": "Реферал",
            "business_name": "Кафе Реф",
            "referral_code": code,
        },
    )
    assert r.status_code == 302
    async with Session() as db:
        referrer = (
            await db.execute(select(User).where(User.email == "shop@openslot.test"))
        ).scalar_one()
        referee = (
            await db.execute(select(User).where(User.email == "ref@openslot.test"))
        ).scalar_one()
        ref_wallet = await get_or_create_wallet(db, referrer.id)
        new_wallet = await get_or_create_wallet(db, referee.id)
        assert ref_wallet.balance_uah == before + 50
        assert new_wallet.balance_uah == 100 + 50


@pytest.mark.asyncio
async def test_pay_assembly_from_wallet(shop_env):
    from app.db.models import Business, Subscription
    from app.services.addons import has_builtin_crm
    from app.services.wallet import credit_wallet

    client, Session = shop_env
    async with Session() as db:
        user = (await db.execute(select(User))).scalar_one()
        await credit_wallet(db, user.id, 200, kind="admin_adjust", note="тест")
        # P0.6: legacy assemble only when no builder snapshot (trial has one).
        sub = (await db.execute(select(Subscription))).scalar_one()
        sub.builder_config = None
        sub.pending_builder_config = None
        await db.commit()

    r = await client.post(
        "/app/billing/pay",
        data={
            "period": "monthly",
            "pay_source": "wallet",
            "qty_extra_products": "1",
            "qty_crm": "1",
            "qty_extra_project": "1",
        },
    )
    assert r.status_code == 302
    async with Session() as db:
        business = (await db.execute(select(Business))).scalar_one()
        await db.refresh(business, ["subscription"])
        sub = business.subscription
        assert sub.addon_qty["extra_products"] == 1
        assert sub.addon_qty["crm"] == 1
        assert has_builtin_crm(sub) is True
        user = (await db.execute(select(User))).scalar_one()
        wallet = await get_or_create_wallet(db, user.id)
        assert wallet.account_addons.get("extra_project") == 1
        assert wallet.balance_uah == 200 - 20 - 50 - 100
        ent = entitlements_for(sub, account_qty=wallet.account_addons)
        assert ent.max_products == 8 + 100
        assert ent.max_projects >= 2


@pytest.mark.asyncio
async def test_legacy_wallet_assemble_blocked_when_builder_config_exists(shop_env):
    """P0.6: cabinet legacy assemble must not wipe trial/builder snapshot."""
    from app.db.models import Subscription
    from app.services.wallet import credit_wallet

    client, Session = shop_env
    async with Session() as db:
        user = (await db.execute(select(User))).scalar_one()
        await credit_wallet(db, user.id, 500, kind="admin_adjust", note="тест")
        sub = (await db.execute(select(Subscription))).scalar_one()
        assert sub.builder_config  # trial snapshot from onboarding
        before = dict(sub.builder_config)
        await db.commit()

    r = await client.post(
        "/app/billing/pay",
        data={
            "period": "monthly",
            "pay_source": "wallet",
            "qty_crm": "1",
        },
    )
    assert r.status_code == 302
    assert r.headers.get("location") == "/app/billing/builder"
    async with Session() as db:
        sub = (await db.execute(select(Subscription))).scalar_one()
        assert sub.builder_config == before
        wallet = await get_or_create_wallet(db, (await db.execute(select(User))).scalar_one().id)
        # wallet not charged when assemble refused
        assert wallet.balance_uah == 500


@pytest.mark.asyncio
async def test_billing_page_uses_toggle_for_yes_no_addons(shop_env):
    """SPA /app/billing is summary; addon qty toggles remain on Jinja builder."""
    client, _Session = shop_env
    spa = await client.get("/app/billing", headers={"Accept": "text/html"})
    assert spa.status_code == 200
    assert 'id="root"' in spa.text
    assert "Я оплатив" not in spa.text
    builder = await client.get("/app/billing/builder")
    assert builder.status_code == 200
    body = builder.text
    assert "Я оплатив" not in body
    assert "ручний переказ" not in body.lower()
    assert "оплата вручну" not in body.lower()
    # Builder still exposes assembly controls (qty / checkbox) for add-ons.
    assert ("qty_" in body) or ("checkbox" in body) or ("addon" in body.lower())
