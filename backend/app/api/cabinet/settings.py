"""Cabinet HTTP: business profile and vertical mode."""

from __future__ import annotations

from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.api.cabinet_ctx import base_ctx
from app.core.access import forbid_unless
from app.core.deps import DbSession, get_user_business, require_user
from app.core.http import templates_for
from app.core.i18n import tr
from app.core.templates_ctx import set_flash, set_flash_error
from app.db.models import MemberRole, User
from app.services.vertical import (
    COMING_SOON_MODE_MESSAGE,
    business_mode,
    mode_choices_for_form,
    mode_switch_allowed,
)

router = APIRouter(tags=["settings"])


@router.get("/settings", response_class=HTMLResponse)
async def settings_page(
    request: Request,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    blocked = forbid_unless(request, MemberRole.owner, MemberRole.admin)
    if blocked:
        return blocked
    return templates_for(request).TemplateResponse(
        request,
        "app_settings.html",
        base_ctx(
            request,
            user,
            business,
            mode_choices=mode_choices_for_form(business_mode(business)),
            coming_soon_modes=True,
        ),
    )


@router.post("/settings")
async def save_settings(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    name: str = Form(...),
    phone: str = Form(""),
    address: str = Form(""),
    instagram_url: str = Form(""),
    about: str = Form(""),
    cancellation_policy: str = Form(""),
    prepay_note: str = Form(""),
    mode: str = Form("appointments"),
    table_count: int = Form(0),
):
    blocked = forbid_unless(request, MemberRole.owner, MemberRole.admin)
    if blocked:
        return blocked
    clean_name = name.strip()
    if not clean_name:
        set_flash_error(request, tr("Назва бізнесу не може бути порожньою"))
        return RedirectResponse("/app/settings", status_code=302)

    business.name = clean_name[:255]
    business.phone = phone.strip()[:64]
    business.address = address.strip()[:255]
    instagram = instagram_url.strip()[:255]
    if instagram and urlparse(instagram).scheme not in ("http", "https"):
        # Rendered as a link on the public page: never allow javascript: and friends.
        set_flash_error(request, tr("Посилання Instagram має починатися з https://"))
        return RedirectResponse("/app/settings", status_code=302)
    business.instagram_url = instagram
    business.about = about.strip()[:2000]
    business.cancellation_policy = cancellation_policy.strip()[:2000]
    business.prepay_note = prepay_note.strip()[:2000]
    current = business_mode(business)
    wanted = (mode or "").strip() or current
    mode_blocked = not mode_switch_allowed(current=current, target=wanted)
    if mode_blocked:
        wanted = current
    allowed = {choice[0] for choice in mode_choices_for_form(current)}
    if wanted in allowed:
        business.mode = wanted
    business.table_count = max(0, min(int(table_count or 0), 80))
    await db.commit()
    if mode_blocked:
        set_flash_error(request, COMING_SOON_MODE_MESSAGE)
        return RedirectResponse("/app/settings", status_code=303)
    set_flash(request, tr("Налаштування збережено"))
    return RedirectResponse("/app/settings", status_code=302)
