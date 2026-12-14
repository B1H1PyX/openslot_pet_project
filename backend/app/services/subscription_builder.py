"""OpenSlot subscription builder: visual module constructor pricing (server-side).

Primary pricing UX. Legacy Start/Basic/Pro remain as presets that fill the builder.
Price = core_min + limit_steps + modules. Client-sent price is ignored.
"""

from __future__ import annotations

import contextlib
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from app.db.models import BotChannel, Subscription, SubscriptionStatus
from app.services.addons import PACKS_BY_MODE
from app.services.plans import PlanDef, get_plan
from app.services.platform import cached_platform, platform_addon_price

MODES: tuple[str, ...] = ("appointments", "shop", "hospitality")

# Modules the owner can toggle (table_map is locked separately).
TOGGLE_MODULES: tuple[str, ...] = (
    "crm",
    "email",
    "reminders",
    "reviews",
    "waitlist",
    "remove_branding",
)

CHANNEL_UPGRADES: tuple[str, ...] = (
    BotChannel.text.value,
    BotChannel.miniapp.value,
    BotChannel.both.value,
)

LOCKED_MODULES: frozenset[str] = frozenset({"table_map"})

LIMIT_KEYS: tuple[str, ...] = ("staff", "catalog", "volume")

DEFAULT_MIN_PRICE = 199

DEFAULT_LIMIT_STEPS: dict[str, dict[str, int]] = {
    "staff": {"floor": 1, "step": 1, "price": 50, "max": 21},
    "catalog": {"floor": 5, "step": 5, "price": 20, "max": 200},
    "volume": {"floor": 50, "step": 50, "price": 30, "max": 2000},
}

DEFAULT_MODULE_PRICES: dict[str, int] = {
    "miniapp": 150,
    "both": 250,
    "crm": 50,
    "email": 30,
    "reminders": 20,
    "reviews": 20,
    "waitlist": 20,
    "remove_branding": 40,
}

MODULE_LABELS_UK: dict[str, str] = {
    "crm": "База клієнтів",
    "email": "Нагадування на email",
    "reminders": "Нагадування в Telegram",
    "reviews": "Відгуки",
    "waitlist": "Лист очікування",
    "remove_branding": "Без напису OpenSlot",
    "miniapp": "Вітрина в Telegram",
    "both": "Бот і вітрина в Telegram",
    "table_map": "Карта столиків",
}

LIMIT_LABELS_UK: dict[str, dict[str, str]] = {
    "appointments": {
        "staff": "Майстри / ресурси",
        "catalog": "Послуги",
        "volume": "Записи / міс",
    },
    "shop": {
        "staff": "Співробітники",
        "catalog": "Товари",
        "volume": "Замовлення / міс",
    },
    "hospitality": {
        "staff": "Зали / ресурси",
        "catalog": "Страви / позиції",
        "volume": "Замовлення / міс",
    },
}

MODE_LABELS_UK: dict[str, str] = {
    "appointments": "Запис",
    "shop": "Магазин",
    "hospitality": "Кафе / ресторан",
}

CORE_INCLUDES_UK: tuple[str, ...] = (
    "Кабінет власника",
    "Сторінка для клієнтів",
    "Бот у Telegram",
    "Базові ліміти",
)


class BuilderValidationError(ValueError):
    """Invalid builder config — API maps this to HTTP 400."""


def _builder_cfg() -> dict[str, Any]:
    data = cached_platform().get("builder") or {}
    return data if isinstance(data, dict) else {}


def min_price_uah() -> int:
    """Builder floor in UAH. Missing/invalid/below floor → DEFAULT_MIN_PRICE (≥199)."""
    raw = _builder_cfg().get("min_price")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return DEFAULT_MIN_PRICE
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_MIN_PRICE
    return value if value >= DEFAULT_MIN_PRICE else DEFAULT_MIN_PRICE


def limit_step_def(key: str) -> dict[str, int]:
    defaults = DEFAULT_LIMIT_STEPS[key]
    overlay = (_builder_cfg().get("limit_steps") or {}).get(key) or {}
    out = dict(defaults)
    for field in ("floor", "step", "price", "max"):
        if field in overlay:
            with contextlib.suppress(TypeError, ValueError):
                out[field] = max(0, int(overlay[field]))
    out["step"] = max(1, out["step"])
    out["max"] = max(out["floor"], out["max"])
    return out


def module_price_uah(code: str) -> int:
    prices = _builder_cfg().get("modules") or {}
    if code in prices:
        try:
            return max(0, int(prices[code]))
        except (TypeError, ValueError):
            pass
    if code in ("miniapp", "both"):
        legacy = platform_addon_price(code)
        if legacy:
            return legacy
    if code in ("crm", "email"):
        legacy = platform_addon_price(code)
        if legacy:
            return legacy
    return DEFAULT_MODULE_PRICES.get(code, 0)


def hospitality_table_map_locked() -> bool:
    """Table-map stays locked until Resource UI is ready.

    Keep in sync with ``marketing.hospitality_resource_ui_ready`` — both flip
    together when owner-facing Resource CRUD ships.
    """
    return True


def default_config(mode: str | None = None) -> dict[str, Any]:
    m = normalize_mode(mode)
    floors = {key: limit_step_def(key)["floor"] for key in LIMIT_KEYS}
    return {
        "mode": m,
        "limits": floors,
        "modules": {
            "channel": BotChannel.text.value,
            "crm": False,
            "email": False,
            "reminders": False,
            "reviews": False,
            "waitlist": False,
            "remove_branding": False,
        },
    }


def normalize_mode(mode: str | None) -> str:
    key = (mode or "appointments").strip()
    if key not in MODES:
        return "appointments"
    return key


def normalize_channel(channel: str | None) -> str:
    key = (channel or BotChannel.text.value).strip()
    if key not in CHANNEL_UPGRADES:
        return BotChannel.text.value
    return key


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on", "checked"}
    return bool(value)


def _snap_limit(key: str, raw: Any) -> int:
    step_def = limit_step_def(key)
    floor = step_def["floor"]
    step = step_def["step"]
    ceiling = step_def["max"]
    if raw is None or raw == "":
        return floor
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise BuilderValidationError(f"Некоректний ліміт «{key}»") from exc
    if value < floor:
        value = floor
    if value > ceiling:
        value = ceiling
    # Snap down to nearest step from floor.
    offset = value - floor
    snapped = floor + (offset // step) * step
    return min(ceiling, max(floor, snapped))


def validate(config: Mapping[str, Any] | None) -> dict[str, Any]:
    """Normalize and validate a builder config. Raises BuilderValidationError."""
    if not isinstance(config, Mapping):
        raise BuilderValidationError("Очікується об'єкт конфігурації")

    mode = normalize_mode(config.get("mode"))
    raw_limits = config.get("limits") or {}
    if not isinstance(raw_limits, Mapping):
        raise BuilderValidationError("limits має бути об'єктом")

    limits: dict[str, int] = {}
    for key in LIMIT_KEYS:
        if key not in raw_limits:
            limits[key] = limit_step_def(key)["floor"]
        else:
            limits[key] = _snap_limit(key, raw_limits[key])

    raw_modules = config.get("modules") or {}
    if not isinstance(raw_modules, Mapping):
        raise BuilderValidationError("modules має бути об'єктом")

    # Reject unknown keys that look like attempts to enable locked modules.
    unknown = set(raw_modules) - set(TOGGLE_MODULES) - {"channel"} - LOCKED_MODULES
    if unknown:
        raise BuilderValidationError(f"Невідомі опції: {', '.join(sorted(unknown))}")

    if (
        "table_map" in raw_modules
        and _as_bool(raw_modules.get("table_map"))
        and hospitality_table_map_locked()
    ):
        raise BuilderValidationError("Опція «Карта столиків» поки недоступна (скоро)")

    modules: dict[str, Any] = {
        "channel": normalize_channel(raw_modules.get("channel")),
    }
    for code in TOGGLE_MODULES:
        modules[code] = _as_bool(raw_modules.get(code, False))

    return {"mode": mode, "limits": limits, "modules": modules}


def _limit_steps_cost(limits: Mapping[str, int]) -> tuple[int, list[dict[str, Any]]]:
    total = 0
    rows: list[dict[str, Any]] = []
    for key in LIMIT_KEYS:
        step_def = limit_step_def(key)
        floor = step_def["floor"]
        step = step_def["step"]
        unit_price = step_def["price"]
        value = int(limits.get(key, floor))
        steps = max(0, (value - floor) // step)
        cost = steps * unit_price
        total += cost
        rows.append(
            {
                "key": key,
                "value": value,
                "floor": floor,
                "steps": steps,
                "unit_price": unit_price,
                "amount": cost,
            }
        )
    return total, rows


def _modules_cost(modules: Mapping[str, Any]) -> tuple[int, list[dict[str, Any]]]:
    total = 0
    rows: list[dict[str, Any]] = []
    channel = normalize_channel(modules.get("channel"))
    if channel == BotChannel.miniapp.value:
        amount = module_price_uah("miniapp")
        total += amount
        rows.append(
            {
                "key": "channel",
                "code": "miniapp",
                "label": MODULE_LABELS_UK["miniapp"],
                "amount": amount,
            }
        )
    elif channel == BotChannel.both.value:
        amount = module_price_uah("both")
        total += amount
        rows.append(
            {
                "key": "channel",
                "code": "both",
                "label": MODULE_LABELS_UK["both"],
                "amount": amount,
            }
        )

    for code in TOGGLE_MODULES:
        if not modules.get(code):
            continue
        amount = module_price_uah(code)
        total += amount
        rows.append(
            {
                "key": code,
                "code": code,
                "label": MODULE_LABELS_UK.get(code, code),
                "amount": amount,
            }
        )
    return total, rows


def calculate(config: Mapping[str, Any] | None) -> dict[str, Any]:
    """Server-side price. Ignores any client-supplied price field."""
    normalized = validate(config)
    core = min_price_uah()
    limits_cost, limit_rows = _limit_steps_cost(normalized["limits"])
    modules_cost, module_rows = _modules_cost(normalized["modules"])
    total = core + limits_cost + modules_cost
    return {
        "config": normalized,
        "price_uah": total,
        "breakdown": {
            "core_min": core,
            "limits": limits_cost,
            "modules": modules_cost,
            "limit_rows": limit_rows,
            "module_rows": module_rows,
        },
    }


def to_entitlements(config: Mapping[str, Any] | None) -> PlanDef:
    """Derive PlanDef entitlements 1:1 from a validated builder snapshot."""
    normalized = validate(config)
    mode = normalized["mode"]
    limits = normalized["limits"]
    modules = normalized["modules"]
    channel = modules["channel"]

    catalog = int(limits["catalog"])
    staff = int(limits["staff"])
    volume = int(limits["volume"])

    max_services = catalog if mode == "appointments" else max(catalog, 5)
    max_products = catalog if mode in ("shop", "hospitality") else max(catalog, 5)

    # Photos / templates follow common paid modules (not separate toggles in builder).
    has_growth = any(modules.get(k) for k in ("reminders", "reviews", "waitlist", "crm", "email"))

    return replace(
        get_plan("start"),
        code="custom",
        name="Збірка",
        tagline="План зібраний у конструкторі",
        price_uah=calculate(normalized)["price_uah"],
        max_services=max_services,
        max_products=max_products,
        max_members=staff,
        max_projects=1,
        max_blocks=max(20, volume // 2),
        portfolio_limit=10 if modules.get("reviews") else 0,
        service_photos=has_growth,
        templates=has_growth,
        template_limit=99 if has_growth else 1,
        channel_gate=channel in (BotChannel.text.value, BotChannel.both.value),
        remove_branding=bool(modules.get("remove_branding")),
        reminders=bool(modules.get("reminders") or modules.get("email")),
        reviews=bool(modules.get("reviews")),
        waitlist=bool(modules.get("waitlist")),
        catalog=True,
        orders=mode in ("shop", "hospitality"),
        crm=bool(modules.get("crm")),
        qr_kit=True,
        referrals=True,
        priority_support=False,
        cta_label="Зібрати план",
        cta_href="/app/billing/builder",
        max_monthly_volume=volume,
    )


def trial_full_snapshot(mode: str | None = None) -> dict[str, Any]:
    """14-day trial ships with a full Pro-like builder snapshot."""
    base = preset_config("pro", mode=mode)
    # Unlock the rich channel for trial exploration.
    base["modules"]["channel"] = BotChannel.both.value
    for code in TOGGLE_MODULES:
        base["modules"][code] = True
    return validate(base)


def preset_config(preset: str, mode: str | None = None) -> dict[str, Any]:
    """Legacy Start/Basic/Pro/Plus as presets that fill the builder (not primary UX)."""
    code = (preset or "").strip().lower()
    m = normalize_mode(mode)
    pack = dict(PACKS_BY_MODE.get(m) or PACKS_BY_MODE["appointments"])

    if code in ("", "core", "min"):
        cfg = default_config(m)
        cfg["modules"]["channel"] = BotChannel.text.value
        return validate(cfg)

    if code == "start":
        # Free forever Start — floor limits, text bot only, no paid modules.
        cfg = default_config(m)
        cfg["modules"]["channel"] = BotChannel.text.value
        return validate(cfg)

    plan = get_plan(code if code in ("basic", "pro", "plus", "business") else "pro")
    staff = max(limit_step_def("staff")["floor"], int(plan.max_members))
    catalog = max(
        limit_step_def("catalog")["floor"],
        int(plan.max_services if m == "appointments" else plan.max_products),
    )
    # Map plan richness → monthly volume steps.
    volume_map = {"basic": 100, "pro": 300, "plus": 800, "business": 2000}
    volume = max(limit_step_def("volume")["floor"], volume_map.get(code, 300))

    channel = pack.get("channel") or BotChannel.text.value
    addons = set(pack.get("addons") or ())

    modules = {
        "channel": normalize_channel(channel),
        "crm": "crm" in addons or bool(plan.crm),
        "email": "email" in addons,
        "reminders": bool(plan.reminders),
        "reviews": bool(plan.reviews),
        "waitlist": bool(plan.waitlist),
        "remove_branding": bool(plan.remove_branding),
    }
    cfg = {
        "mode": m,
        "limits": {
            "staff": _snap_limit("staff", staff),
            "catalog": _snap_limit("catalog", catalog),
            "volume": _snap_limit("volume", volume),
        },
        "modules": modules,
    }
    return validate(cfg)


def list_presets(mode: str | None = None) -> list[dict[str, Any]]:
    """Presets for the constructor UI (labels only — not the main marketing path)."""
    m = normalize_mode(mode)
    out: list[dict[str, Any]] = []
    for code, label, hint in (
        ("basic", "Basic", "Один майстер або маленький магазин"),
        ("pro", "Pro", "Команда й більше записів"),
        ("plus", "Plus", "Кілька точок або мережа"),
    ):
        cfg = preset_config(code, mode=m)
        priced = calculate(cfg)
        out.append(
            {
                "code": code,
                "label": label,
                "hint": hint,
                "config": cfg,
                "price_uah": priced["price_uah"],
            }
        )
    return out


def builder_ui_catalog(mode: str | None = None) -> dict[str, Any]:
    """Payload for the Jinja builder page / live calculate bootstrap."""
    m = normalize_mode(mode)
    labels = LIMIT_LABELS_UK[m]
    limit_meta = []
    for key in LIMIT_KEYS:
        step_def = limit_step_def(key)
        limit_meta.append(
            {
                "key": key,
                "label": labels[key],
                "floor": step_def["floor"],
                "step": step_def["step"],
                "price": step_def["price"],
                "max": step_def["max"],
            }
        )
    module_cards = []
    for code in TOGGLE_MODULES:
        module_cards.append(
            {
                "code": code,
                "label": MODULE_LABELS_UK[code],
                "price_uah": module_price_uah(code),
                "locked": False,
                "coming_soon": False,
            }
        )
    table_map_locked = hospitality_table_map_locked()
    module_cards.append(
        {
            "code": "table_map",
            "label": MODULE_LABELS_UK["table_map"],
            "price_uah": 0,
            "locked": table_map_locked,
            "coming_soon": table_map_locked,
            "hint": "Скоро — коли з’явиться зручне керування столиками",
            "mode_only": "hospitality",
        }
    )
    channel_options = [
        {
            "code": BotChannel.text.value,
            "label": "Бот у Telegram",
            "hint": "Уже входить",
            "price_uah": 0,
            "included": True,
        },
        {
            "code": BotChannel.miniapp.value,
            "label": MODULE_LABELS_UK["miniapp"],
            "hint": "Каталог і запис у Telegram",
            "price_uah": module_price_uah("miniapp"),
            "included": False,
        },
        {
            "code": BotChannel.both.value,
            "label": MODULE_LABELS_UK["both"],
            "hint": "Бот і вітрина разом",
            "price_uah": module_price_uah("both"),
            "included": False,
        },
    ]
    return {
        "modes": [{"code": c, "label": MODE_LABELS_UK[c]} for c in MODES],
        "core_includes": list(CORE_INCLUDES_UK),
        "min_price_uah": min_price_uah(),
        "limits": limit_meta,
        "modules": module_cards,
        "channels": channel_options,
        "presets": list_presets(m),
        "table_map_locked": table_map_locked,
    }


def config_from_subscription(sub: Subscription | None, mode: str | None = None) -> dict[str, Any]:
    if sub is not None:
        pending = getattr(sub, "pending_builder_config", None)
        active = getattr(sub, "builder_config", None)
        raw = pending or active
        if isinstance(raw, dict) and raw:
            try:
                return validate(raw)
            except BuilderValidationError:
                pass
        # Legacy fallback: map plan + addons into a builder snapshot.
        plan_code = getattr(sub, "plan_code", None) or "pro"
        if plan_code in ("basic", "pro", "plus", "business", "start"):
            return preset_config(plan_code, mode=mode)
    return default_config(mode)


def apply_config_to_subscription(
    sub: Subscription,
    config: Mapping[str, Any],
    *,
    immediate: bool | None = None,
) -> dict[str, Any]:
    """Persist builder snapshot. Mid-cycle changes go to pending_builder_config."""
    normalized = validate(config)
    priced = calculate(normalized)
    modules = normalized["modules"]
    channel = modules["channel"]

    if immediate is None:
        immediate = _should_apply_immediately(sub)

    if immediate:
        sub.builder_config = normalized
        sub.pending_builder_config = None
        sub.price_uah = priced["price_uah"]
        sub.plan_code = "custom"
        sub.bot_channel = channel
        sub.addon_codes = [code for code in ("crm", "email") if modules.get(code)]
    else:
        sub.pending_builder_config = normalized

    return {
        "applied": immediate,
        "config": normalized if immediate else dict(sub.builder_config or {}),
        "pending": None if immediate else normalized,
        "price_uah": priced["price_uah"],
        "breakdown": priced["breakdown"],
    }


def _should_apply_immediately(sub: Subscription) -> bool:
    if sub.status in (
        SubscriptionStatus.trialing,
        SubscriptionStatus.expired,
    ):
        return True
    if sub.status == SubscriptionStatus.active and not sub.current_period_end:
        return True
    # Free forever / no paid period yet.
    return bool(int(getattr(sub, "price_uah", 0) or 0) <= 0 and not sub.current_period_end)


def promote_pending_builder_config(sub: Subscription) -> bool:
    """Apply pending snapshot at period boundary. Returns True if applied."""
    pending = getattr(sub, "pending_builder_config", None)
    if not isinstance(pending, dict) or not pending:
        return False
    try:
        normalized = validate(pending)
    except BuilderValidationError:
        sub.pending_builder_config = None
        return False
    priced = calculate(normalized)
    sub.builder_config = normalized
    sub.pending_builder_config = None
    sub.price_uah = priced["price_uah"]
    sub.plan_code = "custom"
    sub.bot_channel = normalized["modules"]["channel"]
    sub.addon_codes = [code for code in ("crm", "email") if normalized["modules"].get(code)]
    return True


def snapshot_for_entitlements(sub: Subscription | None) -> dict[str, Any] | None:
    if not sub:
        return None
    raw = getattr(sub, "builder_config", None)
    if isinstance(raw, dict) and raw:
        return raw
    return None
