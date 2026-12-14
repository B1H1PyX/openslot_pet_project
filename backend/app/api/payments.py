"""Card checkout routes backed by the sandbox payment gateway.

``/pay/{order_id}`` plays the role of a PSP's hosted payment page. In production
that page lives on the provider's domain and card data never reaches this server;
the sandbox keeps it local but still never stores or logs the card number or CVV.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from app.api.cabinet_ctx import base_ctx
from app.core.access import forbid_unless
from app.core.deps import DbSession, get_user_business, require_user
from app.core.http import templates_for
from app.core.i18n import TranslatedLabels, tr
from app.core.ratelimit import RateLimiter
from app.core.templates_ctx import set_flash_error
from app.db.models import Business, MemberRole, PaymentRecord, PaymentStatus, User
from app.services.addons import normalize_addon_codes
from app.services.billing_catalog import qty_from_form
from app.services.payments import SignatureError, get_gateway
from app.services.payments.cards import CardValidationError, parse_card
from app.services.payments.checkout import (
    CheckoutError,
    OrderSpec,
    apply_callback,
    get_order,
    is_expired,
    pay_with_card,
    start_checkout,
)
from app.services.payments.sandbox import TEST_CARDS
from app.services.plans import get_plan

logger = logging.getLogger("app.api.payments")
router = APIRouter(tags=["payments"])

# Card-testing protection: a handful of tries per order is plenty for a human.
card_attempt_limiter = RateLimiter(max_attempts=5, window_seconds=600)

KIND_TITLES = TranslatedLabels({"topup": "Поповнення балансу", "assembly": "Збірка аддонів"})


def order_title(payment: PaymentRecord) -> str:
    if (payment.kind or "") == "topup":
        return KIND_TITLES["topup"]
    if payment.addon_qty is not None:
        return KIND_TITLES["assembly"]
    return tr("Тариф {plan}", plan=get_plan(payment.plan_code).name)


def _int_or_zero(raw: object) -> int:
    text = str(raw or "").strip()
    return int(text) if text.isascii() and text.isdigit() and len(text) <= 9 else 0


def spec_from_form(form) -> OrderSpec:
    kind = str(form.get("kind") or "plan")
    period = str(form.get("period") or "monthly")
    if kind == "topup":
        return OrderSpec(kind="topup", topup_uah=_int_or_zero(form.get("amount_uah")))
    if kind == "assembly":
        return OrderSpec(kind="assembly", period=period, qty=qty_from_form(form))
    addons = form.getlist("addon") if hasattr(form, "getlist") else []
    channel = form.get("bot_channel")
    return OrderSpec(
        kind="plan",
        plan_code=str(form.get("plan_code") or ""),
        period=period,
        bot_channel=str(channel) if channel else None,
        addon_codes=tuple(normalize_addon_codes(addons)) if addons else None,
    )


async def _owned_order(db: DbSession, order_id: str, business: Business) -> PaymentRecord:
    payment = await get_order(db, order_id)
    # Same 404 for "missing" and "someone else's" so order ids cannot be probed.
    if payment is None or payment.business_id != business.id:
        raise HTTPException(status_code=404, detail="Замовлення не знайдено")
    return payment


async def _begin(
    request: Request, db: DbSession, user: User, business: Business, spec: OrderSpec
) -> Response:
    back = "/app/billing/builder" if spec.kind == "assembly" else "/app/billing"
    try:
        payment = await start_checkout(db, business.id, user.id, spec, get_gateway())
    except ValueError as exc:
        await db.rollback()
        set_flash_error(request, str(exc))
        return RedirectResponse(back, status_code=303)
    await db.commit()
    return RedirectResponse(f"/pay/{payment.order_id}", status_code=303)


@router.post("/app/billing/checkout")
async def checkout_start(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business: Business = Depends(get_user_business),
) -> Response:
    blocked = forbid_unless(request, MemberRole.owner)
    if blocked:
        return blocked
    return await _begin(request, db, user, business, spec_from_form(await request.form()))


@router.post("/api/cabinet/billing/checkout")
async def api_checkout_start(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business: Business = Depends(get_user_business),
) -> JSONResponse:
    """JSON twin of ``/app/billing/checkout`` for the React cabinet."""
    if forbid_unless(request, MemberRole.owner):
        return JSONResponse(
            {"ok": False, "error": tr("Лише власник оплачує підписку"), "code": "forbidden"},
            status_code=403,
        )
    try:
        body = await request.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    if body.get("kind") == "topup":
        spec = OrderSpec(kind="topup", topup_uah=_int_or_zero(body.get("amount_uah")))
    else:
        spec = OrderSpec(
            kind="plan",
            plan_code=str(body.get("plan_code") or ""),
            period=str(body.get("period") or "monthly"),
        )
    try:
        payment = await start_checkout(db, business.id, user.id, spec, get_gateway())
    except ValueError as exc:
        await db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=422)
    await db.commit()
    return JSONResponse({"ok": True, "redirect": f"/pay/{payment.order_id}"})


def _render_checkout(
    request: Request,
    user: User,
    business: Business,
    payment: PaymentRecord,
    error: str = "",
    status_code: int = 200,
) -> HTMLResponse:
    return templates_for(request).TemplateResponse(
        request,
        "pay_checkout.html",
        base_ctx(
            request,
            user,
            business,
            payment=payment,
            order_title=order_title(payment),
            test_cards=TEST_CARDS,
            card_error=error,
        ),
        status_code=status_code,
    )


@router.get("/pay/{order_id}", response_class=HTMLResponse)
async def checkout_page(
    order_id: str,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business: Business = Depends(get_user_business),
) -> Response:
    blocked = forbid_unless(request, MemberRole.owner)
    if blocked:
        return blocked
    payment = await _owned_order(db, order_id, business)
    if payment.status != PaymentStatus.pending or is_expired(payment):
        return RedirectResponse(f"/pay/{order_id}/result", status_code=303)
    return _render_checkout(request, user, business, payment)


@router.post("/pay/{order_id}", response_class=HTMLResponse)
async def checkout_submit(
    order_id: str,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business: Business = Depends(get_user_business),
    card_number: str = Form(""),
    card_expiry: str = Form(""),
    card_cvv: str = Form(""),
) -> Response:
    blocked = forbid_unless(request, MemberRole.owner)
    if blocked:
        return blocked
    payment = await _owned_order(db, order_id, business)
    if not card_attempt_limiter.hit(order_id):
        return _render_checkout(
            request,
            user,
            business,
            payment,
            error=tr("Забагато спроб. Спробуйте пізніше."),
            status_code=429,
        )
    try:
        card = parse_card(card_number, card_expiry, card_cvv)
        await pay_with_card(db, payment, card, get_gateway())
    except (CardValidationError, CheckoutError) as exc:
        # Both errors fire before any write, so there is nothing to roll back.
        # Re-render without echoing card fields back into the HTML.
        return _render_checkout(request, user, business, payment, error=str(exc), status_code=422)
    await db.commit()
    return RedirectResponse(f"/pay/{order_id}/result", status_code=303)


@router.get("/pay/{order_id}/result", response_class=HTMLResponse)
async def checkout_result(
    order_id: str,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business: Business = Depends(get_user_business),
) -> Response:
    blocked = forbid_unless(request, MemberRole.owner)
    if blocked:
        return blocked
    payment = await _owned_order(db, order_id, business)
    expired = payment.status == PaymentStatus.pending and is_expired(payment)
    return templates_for(request).TemplateResponse(
        request,
        "pay_result.html",
        base_ctx(
            request,
            user,
            business,
            payment=payment,
            order_title=order_title(payment),
            is_topup=(payment.kind or "") == "topup",
            subscription=business.subscription,
            expired=expired,
        ),
    )


@router.post("/pay/{order_id}/retry")
async def checkout_retry(
    order_id: str,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business: Business = Depends(get_user_business),
) -> Response:
    """Start a fresh order with the same contents; prices are recomputed."""
    blocked = forbid_unless(request, MemberRole.owner)
    if blocked:
        return blocked
    payment = await _owned_order(db, order_id, business)
    return await _begin(request, db, user, business, OrderSpec.from_payment(payment))


@router.post("/payments/webhook/sandbox")
async def sandbox_webhook(
    db: DbSession,
    data: str = Form(""),
    signature: str = Form(""),
) -> JSONResponse:
    """Server-to-server callback, same contract a real PSP would call."""
    try:
        payment = await apply_callback(db, data, signature, get_gateway())
    except SignatureError:
        logger.warning("Rejected sandbox callback with invalid signature")
        return JSONResponse({"detail": "invalid signature"}, status_code=400)
    except CheckoutError as exc:
        await db.rollback()
        return JSONResponse({"detail": str(exc)}, status_code=409)
    await db.commit()
    return JSONResponse({"order_id": payment.order_id, "status": payment.status.value})
