"""Subscription builder: primary pricing UX (visual module constructor)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.api.cabinet_ctx import base_ctx
from app.core.access import forbid_unless
from app.core.deps import DbSession, get_user_business, require_user
from app.core.http import templates_for
from app.core.i18n import tr
from app.core.templates_ctx import set_flash, set_flash_error
from app.db.models import MemberRole, User
from app.services.billing import sync_subscription_status
from app.services.subscription_builder import (
    BuilderValidationError,
    apply_config_to_subscription,
    builder_ui_catalog,
    calculate,
    config_from_subscription,
    list_presets,
    preset_config,
    validate,
)
from app.services.vertical import business_mode
from app.services.wallet import get_or_create_wallet

router = APIRouter(tags=["billing-builder"])


async def _read_config_payload(request: Request) -> dict:
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        try:
            body = await request.json()
        except Exception as exc:  # noqa: BLE001
            raise BuilderValidationError(tr("Некоректний JSON")) from exc
        if not isinstance(body, dict):
            raise BuilderValidationError(tr("Очікується JSON-об'єкт"))
        # Ignore client-sent price entirely.
        body.pop("price_uah", None)
        body.pop("price", None)
        if "config" in body and isinstance(body["config"], dict):
            cfg = dict(body["config"])
            cfg.pop("price_uah", None)
            cfg.pop("price", None)
            if body.get("preset"):
                cfg["_preset"] = body["preset"]
            if body.get("mode") and "mode" not in cfg:
                cfg["mode"] = body["mode"]
            return cfg
        if body.get("preset"):
            mode = body.get("mode")
            return preset_config(str(body["preset"]), mode=mode)
        return body

    form = await request.form()
    if form.get("preset"):
        return preset_config(str(form.get("preset")), mode=form.get("mode"))
    raw = form.get("config")
    if raw:
        try:
            data = json.loads(str(raw))
        except json.JSONDecodeError as exc:
            raise BuilderValidationError(tr("Некоректний JSON у полі config")) from exc
        if not isinstance(data, dict):
            raise BuilderValidationError(tr("config має бути об'єктом"))
        data.pop("price_uah", None)
        return data

    modules = {
        "channel": form.get("channel") or "text",
        "crm": form.get("crm") in ("on", "1", "true"),
        "email": form.get("email") in ("on", "1", "true"),
        "reminders": form.get("reminders") in ("on", "1", "true"),
        "reviews": form.get("reviews") in ("on", "1", "true"),
        "waitlist": form.get("waitlist") in ("on", "1", "true"),
        "remove_branding": form.get("remove_branding") in ("on", "1", "true"),
    }
    if form.get("table_map") in ("on", "1", "true"):
        modules["table_map"] = True
    return {
        "mode": form.get("mode") or "appointments",
        "limits": {
            "staff": form.get("staff"),
            "catalog": form.get("catalog"),
            "volume": form.get("volume"),
        },
        "modules": modules,
    }


@router.get("/billing/builder", response_class=HTMLResponse)
async def builder_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    preset: str | None = None,
):
    blocked = forbid_unless(request, MemberRole.owner)
    if blocked:
        return blocked
    sub = business.subscription
    if sub:
        await sync_subscription_status(db, sub)
        await db.commit()
    mode = business_mode(business)
    if preset:
        try:
            current = preset_config(preset, mode=mode)
        except BuilderValidationError:
            current = config_from_subscription(sub, mode=mode)
    else:
        current = config_from_subscription(sub, mode=mode)
    priced = calculate(current)
    catalog = builder_ui_catalog(current["mode"])
    wallet = await get_or_create_wallet(db, user.id)
    pending = getattr(sub, "pending_builder_config", None) if sub else None
    presets = list_presets(current["mode"])
    presets_for_ui = [
        {**p, "config_json": json.dumps(p["config"], ensure_ascii=False)} for p in presets
    ]
    presets_map_json = json.dumps({p["code"]: p["config"] for p in presets}, ensure_ascii=False)
    return templates_for(request).TemplateResponse(
        request,
        "app_billing_builder.html",
        base_ctx(
            request,
            user,
            business,
            subscription=sub,
            builder=catalog,
            builder_config=current,
            builder_config_json=json.dumps(current, ensure_ascii=False),
            builder_price=priced["price_uah"],
            builder_breakdown=priced["breakdown"],
            builder_presets=presets_for_ui,
            builder_presets_json=presets_map_json,
            pending_builder_config=pending,
            wallet_balance=int(wallet.balance_uah or 0),
            min_price_uah=catalog["min_price_uah"],
        ),
    )


@router.post("/billing/builder/calculate")
async def builder_calculate(request: Request, user: User = Depends(require_user)):
    try:
        payload = await _read_config_payload(request)
        if payload.get("_preset"):
            payload = preset_config(str(payload["_preset"]), mode=payload.get("mode"))
        result = calculate(payload)
    except BuilderValidationError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
    return JSONResponse(
        {
            "ok": True,
            "price_uah": result["price_uah"],
            "breakdown": result["breakdown"],
            "config": result["config"],
        }
    )


@router.post("/billing/builder/save")
async def builder_save(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    blocked = forbid_unless(request, MemberRole.owner)
    if blocked:
        return blocked
    sub = business.subscription
    wants_json = "application/json" in (request.headers.get("content-type") or "").lower()
    if not sub:
        if wants_json:
            return JSONResponse({"ok": False, "error": tr("Немає підписки")}, status_code=400)
        set_flash_error(request, tr("Немає підписки"))
        return RedirectResponse("/app/billing/builder", status_code=302)
    try:
        payload = await _read_config_payload(request)
        if payload.get("_preset"):
            payload = preset_config(str(payload["_preset"]), mode=payload.get("mode"))
        # Force server-side validate+price; never trust client price.
        validate(payload)
        result = apply_config_to_subscription(sub, payload)
        await db.commit()
    except BuilderValidationError as exc:
        if wants_json:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        set_flash_error(request, str(exc))
        return RedirectResponse("/app/billing/builder", status_code=302)
    except Exception as exc:  # noqa: BLE001
        if wants_json:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        set_flash_error(request, str(exc))
        return RedirectResponse("/app/billing/builder", status_code=302)

    if wants_json:
        return JSONResponse(
            {
                "ok": True,
                "applied": result["applied"],
                "price_uah": result["price_uah"],
                "breakdown": result["breakdown"],
                "config": result["config"],
                "pending": result["pending"],
            }
        )

    if result["applied"]:
        set_flash(
            request,
            tr("Збірку збережено · {price} грн/міс", price=result["price_uah"]),
        )
    else:
        set_flash(
            request,
            tr(
                "Зміни застосуються з наступного періоду · {price} грн/міс",
                price=result["price_uah"],
            ),
        )
    return RedirectResponse("/app/billing/builder", status_code=302)


@router.get("/billing/builder/preset/{code}")
async def builder_preset_redirect(
    code: str,
    request: Request,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    blocked = forbid_unless(request, MemberRole.owner)
    if blocked:
        return blocked
    return RedirectResponse(
        f"/app/billing/builder?preset={code}",
        status_code=302,
    )
