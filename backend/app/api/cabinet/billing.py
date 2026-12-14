"""Cabinet HTTP: addon assembly, wallet, and payment requests."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select

from app.api.cabinet_ctx import base_ctx
from app.core.access import forbid_unless
from app.core.config import get_settings
from app.core.deps import DbSession, get_user_business, require_user
from app.core.http import templates_for
from app.core.i18n import tr
from app.core.security import utcnow
from app.core.templates_ctx import set_flash, set_flash_error
from app.db.models import MemberRole, PaymentRecord, PaymentStatus, PlanCode, User
from app.services.acquiring import acquiring_state, liqpay_checkout
from app.services.addons import (
    CHANNEL_LABELS,
    FEATURE_ORDER,
    addon_codes_of,
    addon_price_uah,
    feature_addons_price_for_period,
    list_channel_addons,
    list_feature_addons,
    normalize_addon_codes,
    normalize_bot_channel,
)
from app.services.billing import (
    activate_free_plan,
    amount_due_uah,
    apply_addon_assembly,
    pay_assembly_from_wallet,
    request_assembly_payment,
    request_balance_topup,
    request_manual_payment,
    sync_subscription_status,
)
from app.services.billing_catalog import (
    addon_qty_price_uah,
    catalog_for_template,
    merge_qty,
    qty_from_form,
)
from app.services.plans import (
    entitlements_for,
    get_plan,
    list_plans,
    normalize_billing_period,
    normalize_plan_code,
    period_months,
)
from app.services.platform import platform_payment_instructions
from app.services.wallet import WalletError, get_or_create_wallet

router = APIRouter(tags=["billing"])


@router.get("/billing", response_class=HTMLResponse)
async def billing_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    plan: str | None = None,
    period: str | None = None,
):
    blocked = forbid_unless(request, MemberRole.owner)
    if blocked:
        return blocked
    settings = get_settings()
    sub = business.subscription
    if sub:
        await sync_subscription_status(db, sub)
        await db.commit()
    wallet = await get_or_create_wallet(db, user.id)
    selected = normalize_plan_code(plan or (sub.plan_code if sub else PlanCode.pro.value))
    selected_period = normalize_billing_period(period or (sub.billing_period if sub else "monthly"))
    selected_channel = normalize_bot_channel(
        request.query_params.get("channel") or (sub.bot_channel if sub else "none")
    )
    raw_addons = request.query_params.getlist("addon")
    if raw_addons:
        selected_addons = normalize_addon_codes(raw_addons)
    elif sub and sub.status.value != "trialing":
        selected_addons = addon_codes_of(sub)
    else:
        selected_addons = list(FEATURE_ORDER) if sub and sub.status.value == "trialing" else []
    addon_qs = "".join(f"&addon={code}" for code in selected_addons)
    feature_addon_toggles = {}
    for code in FEATURE_ORDER:
        if code in selected_addons:
            feature_addon_toggles[code] = "".join(
                f"&addon={item}" for item in selected_addons if item != code
            )
        else:
            feature_addon_toggles[code] = addon_qs + f"&addon={code}"
    selected_def = get_plan(selected)
    if selected_def.price_uah is None:
        amount, pct = None, 0
    else:
        amount, pct = (
            amount_due_uah(sub, selected, selected_period, selected_channel, selected_addons)
            if sub
            else (
                (selected_def.price_uah or 0)
                + addon_price_uah(selected_channel)
                + feature_addons_price_for_period(selected_addons, 1),
                0,
            )
        )
    query_qty = qty_from_form(request.query_params)
    current_qty = merge_qty(
        getattr(sub, "addon_qty", None) if sub else None,
        wallet.account_addons,
    )
    selected_qty = query_qty or current_qty
    assembly_amount = addon_qty_price_uah(selected_qty, period_months(selected_period))
    acq = acquiring_state()
    liqpay = None
    if acq["live"] and acq["provider"] == "liqpay" and amount:
        liqpay = liqpay_checkout(
            amount_uah=amount,
            description=f"OpenSlot {selected_def.name}",
            order_id=f"os-{business.id}-{int(utcnow().timestamp())}",
            result_url=f"{settings.base_url.rstrip('/')}/app/billing",
        )
    recent_payments = (
        (
            await db.execute(
                select(PaymentRecord)
                .where(PaymentRecord.business_id == business.id)
                .order_by(PaymentRecord.id.desc())
                .limit(10)
            )
        )
        .scalars()
        .all()
    )
    latest_rejected = next(
        (
            p
            for p in recent_payments
            if p.status == PaymentStatus.rejected and (p.reject_reason or "").strip()
        ),
        None,
    )

    return templates_for(request).TemplateResponse(
        request,
        "app_billing.html",
        base_ctx(
            request,
            user,
            business,
            subscription=sub,
            amount=amount,
            discount_percent=pct,
            payment_instructions=platform_payment_instructions(),
            base_url=settings.base_url,
            plans=list_plans(),
            selected_plan=selected,
            selected_period=selected_period,
            selected_channel=selected_channel,
            channel_addons=list_channel_addons(),
            feature_addons=list_feature_addons(),
            selected_addons=selected_addons,
            addon_qs=addon_qs,
            feature_addon_toggles=feature_addon_toggles,
            channel_labels=CHANNEL_LABELS,
            addon_price=addon_price_uah(selected_channel)
            + feature_addons_price_for_period(selected_addons, 1),
            annual_months_free=settings.annual_months_free,
            entitlements=entitlements_for(sub, account_qty=wallet.account_addons),
            acquiring=acq,
            liqpay=liqpay,
            catalog_skus=catalog_for_template(),
            selected_qty=selected_qty,
            assembly_amount=assembly_amount,
            wallet_balance=int(wallet.balance_uah or 0),
            recent_payments=recent_payments,
            latest_rejected=latest_rejected,
        ),
    )


@router.post("/billing/pay")
async def billing_pay(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    plan_code: str = Form(PlanCode.pro.value),
    period: str = Form("monthly"),
    bot_channel: str = Form("none"),
    pay_source: str = Form("invoice"),
):
    blocked = forbid_unless(request, MemberRole.owner)
    if blocked:
        return blocked
    form = await request.form()
    has_qty_fields = any(str(key).startswith("qty_") for key in form)
    qty = qty_from_form(form) if has_qty_fields else {}
    billing_period = normalize_billing_period(period)
    if has_qty_fields:
        try:
            monthly = addon_qty_price_uah(qty)
            if pay_source == "wallet":
                await pay_assembly_from_wallet(
                    db,
                    business_id=business.id,
                    user_id=user.id,
                    qty=qty,
                    period=billing_period,
                )
                await db.commit()
                set_flash(request, tr("Збірку оплачено з балансу"))
            elif monthly <= 0:
                await apply_addon_assembly(
                    db,
                    business.id,
                    qty,
                    period=billing_period,
                    user_id=user.id,
                )
                await db.commit()
                set_flash(request, tr("Безкоштовну збірку активовано"))
            else:
                await request_assembly_payment(db, business.id, user.id, qty, billing_period)
                await db.commit()
                set_flash(request, tr("Заявку на оплату збірки надіслано"))
        except PermissionError as e:
            set_flash_error(request, str(e))
            return RedirectResponse("/app/billing/builder", status_code=302)
        except (ValueError, WalletError) as e:
            set_flash_error(request, str(e))
        return RedirectResponse("/app/billing", status_code=302)

    code = normalize_plan_code(plan_code)
    channel = normalize_bot_channel(bot_channel)
    addons = normalize_addon_codes(form.getlist("addon"))
    plan = get_plan(code)
    try:
        if plan.price_uah is None:
            raise ValueError(tr("Тариф Business має індивідуальну ціну — зв'яжіться з нами"))
        if (
            (plan.price_uah or 0) <= 0
            and addon_price_uah(channel) <= 0
            and feature_addons_price_for_period(addons, 1) <= 0
        ):
            await activate_free_plan(db, business.id, code, bot_channel=channel, addon_codes=addons)
            await db.commit()
            set_flash(request, tr("Тариф {plan} активовано безкоштовно", plan=plan.name))
        else:
            await request_manual_payment(
                db,
                business.id,
                user.id,
                plan_code=code,
                period=billing_period,
                bot_channel=channel,
                addon_codes=addons,
            )
            await db.commit()
            set_flash(
                request,
                tr(
                    "Заявку на оплату тарифу {plan} ({period}) надіслано",
                    plan=plan.name,
                    period=tr("рік" if billing_period == "annual" else "місяць"),
                ),
            )
    except ValueError as e:
        set_flash_error(request, str(e))
    addon_qs = "".join(f"&addon={item}" for item in addons)
    return RedirectResponse(
        f"/app/billing?plan={code}&period={billing_period}&channel={channel}{addon_qs}",
        status_code=302,
    )


@router.post("/billing/topup")
async def billing_topup(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    amount_uah: int = Form(0),
):
    blocked = forbid_unless(request, MemberRole.owner)
    if blocked:
        return blocked
    try:
        await request_balance_topup(db, business.id, user.id, int(amount_uah or 0))
        await db.commit()
        set_flash(request, tr("Заявку на поповнення балансу надіслано"))
    except ValueError as e:
        set_flash_error(request, str(e))
    return RedirectResponse("/app/billing", status_code=302)
