"""JSON cabinet slices for React /app strangler (appointments-only).

Thin endpoints: session + CSRF + active business_id/MemberRole.
Reuses home/services/bot/billing loaders. React cutover serves /app HTML.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.access import current_member_role
from app.core.config import get_settings
from app.core.csrf import ensure_csrf_token
from app.core.deps import DbSession, get_user_business, require_user
from app.core.security import utcnow
from app.db.models import (
    Appointment,
    Bot,
    MemberRole,
    PaymentRecord,
    PlanCode,
    Service,
    User,
    gen_webhook_secret,
)
from app.services.addons import (
    CHANNEL_LABELS,
    addon_codes_of,
    has_text_bot,
    normalize_bot_channel,
)
from app.services.billing import amount_due_uah, sync_subscription_status
from app.services.home import load_home_overview
from app.services.owner_link import owner_start_payload
from app.services.payments.checkout import card_checkout_available
from app.services.plans import (
    entitlements_for,
    get_plan,
    list_plans,
    normalize_billing_period,
    normalize_plan_code,
)
from app.services.platform import platform_payment_instructions
from app.services.telegram_admin import (
    delete_webhook_for_bot,
    is_public_base_url,
    mask_bot_token,
    set_webhook_for_bot,
    validate_bot_token,
)
from app.services.wallet import get_or_create_wallet
from app.services.workspace import role_value

router = APIRouter(tags=["spa-cabinet"])

STATUS_LABELS = {
    "pending": "Очікує",
    "confirmed": "Підтверджено",
    "completed": "Завершено",
    "cancelled": "Скасовано",
    "no_show": "Не зʼявився",
}


class ServiceCreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    price: str | float | int = "0"
    duration_minutes: int = Field(default=60, ge=5, le=24 * 60)
    description: str = ""


def _membership_role(request: Request) -> str:
    member = getattr(request.state, "membership", None)
    if member is None:
        return MemberRole.owner.value
    return role_value(member.role)


def _ctx(request: Request, business) -> dict:
    return {
        "business_id": business.id,
        "role": _membership_role(request),
        "mode": getattr(business, "mode", None) or "appointments",
        "csrf_token": ensure_csrf_token(request),
    }


def _public_url(business) -> str:
    settings = get_settings()
    return f"{settings.base_url.rstrip('/')}/b/{business.slug}"


def _rewrite_step_href(step: dict, public_url: str) -> dict:
    out = dict(step)
    href = str(out.get("href") or "")
    if href.startswith("/b/"):
        out["href"] = public_url
        out["external"] = True
    else:
        out["external"] = False
    return out


def _serialize_service(service: Service) -> dict:
    return {
        "id": service.id,
        "name": service.name,
        "description": service.description or "",
        "price": float(service.price or 0),
        "duration_minutes": int(service.duration_minutes or 60),
        "is_active": bool(service.is_active),
    }


def _serialize_appointment(appt: Appointment, tz: ZoneInfo) -> dict:
    status = appt.status.value if hasattr(appt.status, "value") else str(appt.status)
    customer = appt.customer
    starts = appt.starts_at.astimezone(tz) if appt.starts_at else None
    ends = appt.ends_at.astimezone(tz) if appt.ends_at else None
    return {
        "id": appt.id,
        "starts_at": starts.isoformat() if starts else None,
        "ends_at": ends.isoformat() if ends else None,
        "status": status,
        "status_label": STATUS_LABELS.get(status, status),
        "service_name": appt.service_label,
        "customer_name": (customer.name if customer else "") or "",
        "customer_phone": (customer.phone if customer else "") or "",
        "notes": appt.notes or "",
    }


def _parse_price(raw: str | float | int) -> Decimal | None:
    try:
        if isinstance(raw, (int, float)):
            raw = str(raw)
        text = str(raw or "0").strip().replace(",", ".")
        value = Decimal(text or "0")
    except (InvalidOperation, ValueError):
        return None
    # "NaN" / "Infinity" parse fine but break every comparison downstream.
    return value if value.is_finite() else None


@router.get("/api/cabinet/home")
async def api_cabinet_home(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    """Home summary: one primary activation next-step + booking public URL."""
    overview = await load_home_overview(db, business)
    public_url = _public_url(business)
    next_step = _rewrite_step_href(overview.next_step, public_url) if overview.next_step else None
    activation = [_rewrite_step_href(step, public_url) for step in overview.activation_steps]
    return {
        "ok": True,
        **_ctx(request, business),
        "business_name": business.name,
        "public_url": public_url,
        "public_path": f"/b/{business.slug}",
        "next_step": next_step,
        "activation_steps": activation,
        "done_steps": overview.done_steps,
        "total_steps": overview.total_steps,
        "setup_percent": overview.setup_percent,
        "services_count": overview.services_count,
        "today_appointments_count": len(overview.today_appointments),
        "tomorrow_appointments_count": len(overview.tomorrow_appointments),
        "bot_connected": overview.bot_connected,
        "has_service": overview.has_service,
        "has_schedule": overview.has_schedule,
    }


@router.get("/api/cabinet/services")
async def api_list_services(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    services = (
        (
            await db.execute(
                select(Service).where(Service.business_id == business.id).order_by(Service.id)
            )
        )
        .scalars()
        .all()
    )
    ent = entitlements_for(business.subscription)
    return {
        "ok": True,
        **_ctx(request, business),
        "services": [_serialize_service(s) for s in services],
        "max_services": ent.max_services,
        "public_url": _public_url(business),
    }


@router.post("/api/cabinet/services")
async def api_create_service(
    request: Request,
    db: DbSession,
    body: ServiceCreateBody,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    name = body.name.strip()
    if not name:
        return JSONResponse(
            {"ok": False, "error": "Вкажіть назву послуги"},
            status_code=400,
        )
    price = _parse_price(body.price)
    if price is None or price < 0:
        return JSONResponse(
            {"ok": False, "error": "Некоректна ціна"},
            status_code=400,
        )

    ent = entitlements_for(business.subscription)
    count = (
        await db.execute(
            select(func.count()).select_from(Service).where(Service.business_id == business.id)
        )
    ).scalar_one()
    if count >= ent.max_services:
        return JSONResponse(
            {
                "ok": False,
                "error": (
                    f"Ліміт послуг для тарифу: {ent.max_services}. Оновіть план у «Підписка»."
                ),
            },
            status_code=400,
        )

    service = Service(
        business_id=business.id,
        name=name[:255],
        price=price,
        duration_minutes=int(body.duration_minutes),
        description=(body.description or "").strip()[:2000],
    )
    db.add(service)
    await db.commit()
    await db.refresh(service)
    return {
        "ok": True,
        **_ctx(request, business),
        "service": _serialize_service(service),
    }


@router.get("/api/cabinet/appointments")
async def api_list_appointments(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    """Upcoming appointments (schedule list) for appointments-only cabinet."""
    tz = ZoneInfo(business.timezone)
    today = utcnow().astimezone(tz).date()
    start = datetime.combine(today, datetime.min.time(), tzinfo=tz)
    appointments = (
        (
            await db.execute(
                select(Appointment)
                .where(
                    Appointment.business_id == business.id,
                    Appointment.starts_at >= start,
                )
                .options(
                    selectinload(Appointment.service),
                    selectinload(Appointment.customer),
                )
                .order_by(Appointment.starts_at)
                .limit(200)
            )
        )
        .scalars()
        .all()
    )
    return {
        "ok": True,
        **_ctx(request, business),
        "public_url": _public_url(business),
        "timezone": business.timezone,
        "appointments": [_serialize_appointment(a, tz) for a in appointments],
    }


# --- Phase 4: bot + billing (masked token only; appointments product) ---

SUB_STATUS_LABELS = {
    "trialing": "Пробний період",
    "active": "Активна",
    "past_due": "Потрібна оплата",
    "expired": "Закінчилась",
}


class BotSaveBody(BaseModel):
    token: str = ""
    username: str = ""
    owner_telegram_id: str = ""
    require_channel_sub: bool = False
    required_channel_id: str = ""
    required_channel_link: str = ""


def _bot_payload(request: Request, business) -> dict:
    bot = business.bot
    ent = entitlements_for(business.subscription)
    token = (bot.token if bot else "") or ""
    return {
        "ok": True,
        **_ctx(request, business),
        "username": (bot.username if bot else "") or "",
        "token_masked": mask_bot_token(token) if token else "",
        "has_bot_token": bool(token.strip()),
        "is_active": bool(bot and bot.is_active and token.strip()),
        "webhook_mode": bool(bot.webhook_mode) if bot else False,
        "owner_telegram_id": (
            str(business.owner_telegram_id or "") if business.owner_telegram_id else ""
        ),
        "require_channel_sub": bool(business.require_channel_sub),
        "required_channel_id": business.required_channel_id or "",
        "required_channel_link": business.required_channel_link or "",
        "can_channel_gate": bool(ent.channel_gate),
        "can_connect_bot": has_text_bot(business.subscription),
        "public_url": _public_url(business),
        "owner_link": (
            f"https://t.me/{bot.username}?start={owner_start_payload(business.id)}"
            if bot and bot.username
            else ""
        ),
    }


@router.get("/api/cabinet/bot")
async def api_cabinet_bot(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    """Bot settings — masked token only (never raw token in JSON)."""
    if current_member_role(request) not in (MemberRole.owner, MemberRole.admin):
        return JSONResponse(
            {"ok": False, "error": "Недостатньо прав", "code": "forbidden"},
            status_code=403,
        )
    return _bot_payload(request, business)


@router.post("/api/cabinet/bot")
async def api_cabinet_bot_save(
    request: Request,
    db: DbSession,
    body: BotSaveBody,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    if current_member_role(request) not in (MemberRole.owner, MemberRole.admin):
        return JSONResponse(
            {"ok": False, "error": "Недостатньо прав", "code": "forbidden"},
            status_code=403,
        )

    bot = business.bot
    if not bot:
        bot = Bot(business_id=business.id)
        db.add(bot)

    old_token = bot.token or ""
    submitted = (body.token or "").strip()
    new_token = submitted or old_token
    token_changed = bool(submitted) and submitted != old_token
    bot.username = (body.username or "").strip().lstrip("@")
    note_gate = ""

    if submitted and token_changed:
        if not has_text_bot(business.subscription):
            return JSONResponse(
                {
                    "ok": False,
                    "error": (
                        "Telegram-бот доступний як доплата до тарифу. Оберіть канал у «Підписка»."
                    ),
                },
                status_code=400,
            )
        ok, info = await validate_bot_token(new_token)
        if not ok:
            return JSONResponse(
                {
                    "ok": False,
                    "error": (
                        "Не вдалося перевірити токен у Telegram. Скопіюйте його ще раз з BotFather."
                    ),
                },
                status_code=400,
            )
        if not bot.username and info:
            bot.username = info

    bot.token = new_token
    bot.is_active = bool(bot.token)
    if bot.token and not bot.webhook_secret:
        bot.webhook_secret = gen_webhook_secret()

    tid = (body.owner_telegram_id or "").strip()
    if tid:
        try:
            business.owner_telegram_id = int(tid)
        except ValueError:
            return JSONResponse(
                {"ok": False, "error": "Telegram ID власника має бути числом"},
                status_code=400,
            )

    ent = entitlements_for(business.subscription)
    want_gate = bool(body.require_channel_sub)
    channel_id = (body.required_channel_id or "").strip()
    channel_link = (body.required_channel_link or "").strip()
    if want_gate and not ent.channel_gate:
        business.require_channel_sub = False
        note_gate = " Перевірка каналу доступна з тарифу Pro — інші зміни збережено."
    else:
        business.require_channel_sub = want_gate
        business.required_channel_id = channel_id
        business.required_channel_link = channel_link
        if want_gate and not channel_id:
            return JSONResponse(
                {
                    "ok": False,
                    "error": "Вкажіть @username або ID каналу для перевірки підписки.",
                },
                status_code=400,
            )

    await db.commit()
    await db.refresh(bot)

    webhook_note = ""
    if bot.token:
        if is_public_base_url():
            ok, _err = await set_webhook_for_bot(bot.token, bot.id, bot.webhook_secret)
            bot.webhook_mode = ok
            if not ok:
                webhook_note = " Не вдалося увімкнути вебхук — спробуйте ще раз."
        else:
            bot.webhook_mode = False
            if token_changed:
                await delete_webhook_for_bot(bot.token)
            from app.services.telegram_admin import should_embed_bot_polling

            if should_embed_bot_polling():
                webhook_note = " Бот підхопиться локально протягом кількох секунд."
        await db.commit()
    elif token_changed and old_token:
        await delete_webhook_for_bot(old_token)
        bot.webhook_mode = False
        await db.commit()

    payload = _bot_payload(request, business)
    payload["message"] = "Налаштування бота збережено." + webhook_note + note_gate
    return payload


@router.get("/api/cabinet/billing")
async def api_cabinet_billing(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    plan: str | None = None,
    period: str | None = None,
):
    """Subscription summary for React /app/billing (appointments-only)."""
    if current_member_role(request) != MemberRole.owner:
        return JSONResponse(
            {"ok": False, "error": "Лише власник бачить підписку", "code": "forbidden"},
            status_code=403,
        )

    sub = business.subscription
    if sub:
        await sync_subscription_status(db, sub)
        await db.commit()

    wallet = await get_or_create_wallet(db, user.id)
    selected = normalize_plan_code(plan or (sub.plan_code if sub else PlanCode.pro.value))
    selected_period = normalize_billing_period(period or (sub.billing_period if sub else "monthly"))
    selected_channel = normalize_bot_channel((sub.bot_channel if sub else "none") or "none")
    selected_addons = addon_codes_of(sub) if sub else []
    selected_def = get_plan(selected)

    if selected_def.price_uah is None:
        amount, pct = None, 0
    elif sub:
        amount, pct = amount_due_uah(
            sub, selected, selected_period, selected_channel, selected_addons
        )
    else:
        amount, pct = selected_def.price_uah or 0, 0

    status = (
        sub.status.value
        if sub and hasattr(sub.status, "value")
        else (str(sub.status) if sub else "trialing")
    )

    def _due(code: str, period: str) -> int | None:
        # Exact checkout amount (plan + current add-ons - discounts), so the pay
        # button never promises one figure and the payment page charges another.
        if sub is None:
            return None
        try:
            return amount_due_uah(sub, code, period)[0]
        except ValueError:
            return None

    plans_out = [
        {
            "code": p.code,
            "name": p.name,
            "price_uah": p.price_uah,
            "price_annual_uah": p.price_annual_uah,
            "due_month_uah": _due(p.code, "monthly"),
            "due_annual_uah": _due(p.code, "annual"),
            "tagline": p.tagline,
        }
        for p in list_plans()
    ]

    recent = (
        (
            await db.execute(
                select(PaymentRecord)
                .where(PaymentRecord.business_id == business.id)
                .order_by(PaymentRecord.id.desc())
                .limit(5)
            )
        )
        .scalars()
        .all()
    )

    return {
        "ok": True,
        **_ctx(request, business),
        "plan_code": selected,
        "plan_name": selected_def.name,
        "period": selected_period,
        "channel": selected_channel,
        "channel_label": CHANNEL_LABELS.get(selected_channel, selected_channel),
        "status": status,
        "status_label": SUB_STATUS_LABELS.get(status, status),
        "amount_uah": amount,
        "discount_percent": pct,
        "trial_ends_at": (sub.trial_ends_at.isoformat() if sub and sub.trial_ends_at else None),
        "current_period_end": (
            sub.current_period_end.isoformat() if sub and sub.current_period_end else None
        ),
        "wallet_balance_uah": int(wallet.balance_uah or 0),
        "payment_instructions": platform_payment_instructions(),
        "card_checkout": card_checkout_available(),
        "plans": plans_out,
        "recent_payments": [
            {
                "id": p.id,
                "amount_uah": p.amount_uah,
                "status": p.status.value if hasattr(p.status, "value") else str(p.status),
                "plan_code": p.plan_code,
                "reject_reason": (p.reject_reason or "").strip(),
                "kind": p.kind or "subscription",
                "card_last4": p.card_last4 or "",
                "created_at": p.created_at.isoformat() if p.created_at else None,
            }
            for p in recent
        ],
    }
