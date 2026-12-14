"""T-Price style coverage for the OpenSlot subscription builder."""

from __future__ import annotations

import pytest

from app.services.platform import set_platform_cache
from app.services.subscription_builder import (
    BuilderValidationError,
    calculate,
    default_config,
    hospitality_table_map_locked,
    list_presets,
    min_price_uah,
    preset_config,
    to_entitlements,
    trial_full_snapshot,
    validate,
)
from tests.test_expansion import shop_env  # noqa: F401


@pytest.fixture(autouse=True)
def _reset_platform_cache():
    set_platform_cache({})
    yield
    set_platform_cache({})


def test_min_price_uah_rejects_empty_or_zero():
    set_platform_cache({"builder": {"min_price": ""}})
    assert min_price_uah() == 199
    set_platform_cache({"builder": {"min_price": 0}})
    assert min_price_uah() == 199
    set_platform_cache({"builder": {"min_price": "0"}})
    assert min_price_uah() == 199
    set_platform_cache({"builder": {"min_price": 50}})
    assert min_price_uah() == 199
    set_platform_cache({"builder": {"min_price": 250}})
    assert min_price_uah() == 250
    set_platform_cache({})


def test_calculate_core_min_is_deterministic():
    cfg = default_config("appointments")
    a = calculate(cfg)
    b = calculate(cfg)
    assert a["price_uah"] == b["price_uah"] == min_price_uah()
    assert a["breakdown"]["core_min"] == min_price_uah()
    assert a["breakdown"]["limits"] == 0
    assert a["breakdown"]["modules"] == 0


def test_calculate_adds_limit_steps_and_modules():
    cfg = default_config("appointments")
    cfg["limits"]["staff"] = 3  # +2 steps * 50 = 100
    cfg["limits"]["catalog"] = 15  # +2 steps * 20 = 40
    cfg["limits"]["volume"] = 150  # +2 steps * 30 = 60
    cfg["modules"]["crm"] = True
    cfg["modules"]["channel"] = "miniapp"
    priced = calculate(cfg)
    expected = min_price_uah() + 100 + 40 + 60 + 50 + 150
    assert priced["price_uah"] == expected
    assert priced["breakdown"]["limits"] == 200
    assert priced["breakdown"]["modules"] == 200


def test_client_price_field_is_ignored():
    cfg = default_config("shop")
    cfg["price_uah"] = 1
    cfg["price"] = 1
    assert calculate(cfg)["price_uah"] == min_price_uah()


def test_invalid_module_raises():
    cfg = default_config()
    cfg["modules"]["unknown_pack"] = True
    with pytest.raises(BuilderValidationError):
        validate(cfg)


def test_hospitality_table_map_locked_excluded_from_price():
    assert hospitality_table_map_locked() is True
    cfg = default_config("hospitality")
    with pytest.raises(BuilderValidationError, match="столиків"):
        validate({**cfg, "modules": {**cfg["modules"], "table_map": True}})
    # Locked module must not appear in a valid priced config / entitlements.
    priced = calculate(cfg)
    assert all(row.get("code") != "table_map" for row in priced["breakdown"]["module_rows"])
    ent = to_entitlements(cfg)
    assert not hasattr(ent, "table_map") or not getattr(ent, "table_map", False)


def test_entitlements_match_snapshot_one_to_one():
    cfg = preset_config("pro", mode="appointments")
    ent = to_entitlements(cfg)
    assert ent.code == "custom"
    assert ent.max_members == cfg["limits"]["staff"]
    assert ent.max_services == cfg["limits"]["catalog"]
    assert ent.max_monthly_volume == cfg["limits"]["volume"]
    assert ent.crm is bool(cfg["modules"]["crm"])
    assert ent.reviews is bool(cfg["modules"]["reviews"])
    assert ent.waitlist is bool(cfg["modules"]["waitlist"])
    assert ent.remove_branding is bool(cfg["modules"]["remove_branding"])
    assert ent.price_uah == calculate(cfg)["price_uah"]


def test_presets_fill_builder_without_start_as_paid():
    presets = list_presets("appointments")
    codes = {p["code"] for p in presets}
    assert codes == {"basic", "pro", "plus"}
    assert "start" not in codes
    for p in presets:
        assert p["price_uah"] >= min_price_uah()


def test_trial_snapshot_is_full():
    snap = trial_full_snapshot("appointments")
    assert snap["modules"]["channel"] == "both"
    assert snap["modules"]["crm"] is True
    assert snap["modules"]["reminders"] is True
    assert calculate(snap)["price_uah"] > min_price_uah()


@pytest.mark.asyncio
async def test_builder_page_and_calculate_api(shop_env):
    client, Session = shop_env
    page = await client.get("/app/billing/builder")
    assert page.status_code == 200
    assert "Конструктор" in page.text or "Збери свій план" in page.text
    assert "Уже входить" in page.text or "База" in page.text
    assert str(min_price_uah()) in page.text
    # T-Bill-3: builder copy-gate — no Start forever / free forever framing.
    assert "0 грн назавжди" not in page.text
    assert "назавжди" not in page.text
    assert "Start безкоштовно" not in page.text
    assert "безкоштовний Start" not in page.text

    calc = await client.post(
        "/app/billing/builder/calculate",
        json=default_config("shop"),
    )
    assert calc.status_code == 200
    data = calc.json()
    assert data["ok"] is True
    assert data["price_uah"] == min_price_uah()

    bad = await client.post(
        "/app/billing/builder/calculate",
        json={"mode": "appointments", "modules": {"table_map": True, "channel": "text"}},
    )
    assert bad.status_code == 400
    assert bad.json()["ok"] is False


@pytest.mark.asyncio
async def test_builder_save_persists_snapshot(shop_env):
    client, Session = shop_env
    cfg = default_config("shop")
    cfg["modules"]["crm"] = True
    res = await client.post("/app/billing/builder/save", json=cfg)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["applied"] is True
    assert body["price_uah"] == min_price_uah() + 50

    from sqlalchemy import select

    from app.db.models import Subscription

    async with Session() as session:
        sub = (await session.execute(select(Subscription))).scalar_one()
        assert sub.builder_config["modules"]["crm"] is True
        assert sub.price_uah == body["price_uah"]


@pytest.mark.asyncio
async def test_legacy_assemble_does_not_wipe_builder_config(shop_env):
    """P0.6: addon assemble must not clear an existing builder snapshot."""
    from sqlalchemy import select

    from app.db.models import Subscription
    from app.services.billing import apply_addon_assembly

    _client, Session = shop_env
    snapshot = preset_config("pro", mode="shop")
    async with Session() as session:
        sub = (await session.execute(select(Subscription))).scalar_one()
        business_id = sub.business_id
        sub.builder_config = dict(snapshot)
        sub.pending_builder_config = None
        await session.commit()

    async with Session() as session:
        sub = (await session.execute(select(Subscription))).scalar_one()
        before = dict(sub.builder_config)
        with pytest.raises(PermissionError, match="конструктор"):
            await apply_addon_assembly(
                session,
                business_id,
                {"crm": 1, "bot_text": 1},
                period="monthly",
            )
        await session.refresh(sub)
        assert sub.builder_config == before
        assert sub.builder_config["modules"]["crm"] is True
        assert not sub.pending_builder_config


@pytest.mark.asyncio
async def test_legacy_assemble_still_works_without_builder_config(shop_env):
    """P0.6: empty builder_config — legacy assemble remains available."""
    from sqlalchemy import select

    from app.db.models import Subscription
    from app.services.billing import apply_addon_assembly

    _client, Session = shop_env
    async with Session() as session:
        sub = (await session.execute(select(Subscription))).scalar_one()
        business_id = sub.business_id
        sub.builder_config = None
        sub.pending_builder_config = None
        await session.commit()

    async with Session() as session:
        sub = await apply_addon_assembly(
            session,
            business_id,
            {"crm": 1},
            period="monthly",
        )
        await session.commit()
        assert sub.builder_config is None
        assert (sub.addon_qty or {}).get("crm") == 1 or "crm" in (sub.addon_codes or [])


@pytest.mark.asyncio
async def test_billing_page_copy_gate_and_builder_primary(shop_env):
    """T-Bill-1 + T-Bill-2: SPA /app/billing + Jinja builder keep copy gates."""
    client, _Session = shop_env
    spa = await client.get("/app/billing", headers={"Accept": "text/html"})
    assert spa.status_code == 200
    assert 'id="root"' in spa.text
    assert "Start безкоштовно" not in spa.text
    assert "0 грн назавжди" not in spa.text
    api = await client.get("/api/cabinet/billing")
    assert api.status_code == 200
    assert "функції Pro" not in api.text
    builder = await client.get("/app/billing/builder")
    assert builder.status_code == 200
    body = builder.text
    assert 'href="/app/billing/builder"' in body or "Конструктор" in body or "Збери" in body
    assert "Start безкоштовно" not in body
    assert "функції Pro" not in body
