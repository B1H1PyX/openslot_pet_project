"""Cabinet HTTP facade: home plus bounded-context routers."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from app.api.cabinet import (
    appointments_router,
    billing_router,
    builder_router,
    channels_router,
    customers_router,
    growth_router,
    ops_router,
    settings_router,
)
from app.api.cabinet_ctx import base_ctx
from app.core.config import get_settings
from app.core.deps import DbSession, get_user_business, require_user
from app.core.http import templates_for
from app.db.models import User
from app.services.billing import sync_subscription_status
from app.services.home import load_home_overview
from app.services.qr import booking_qr_svg
from app.services.share_kit import share_snippets
from app.services.vertical import business_mode

router = APIRouter(prefix="/app", tags=["dashboard"])
router.include_router(appointments_router)
router.include_router(customers_router)
router.include_router(ops_router)
router.include_router(channels_router)
router.include_router(settings_router)
router.include_router(growth_router)
router.include_router(builder_router)
router.include_router(billing_router)


@router.get("", response_class=HTMLResponse)
async def app_home(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    sub = business.subscription
    if sub:
        await sync_subscription_status(db, sub)
        await db.commit()

    overview = await load_home_overview(db, business)
    settings = get_settings()
    public_url = f"{settings.base_url.rstrip('/')}/b/{business.slug}"
    return templates_for(request).TemplateResponse(
        request,
        "app_home.html",
        base_ctx(
            request,
            user,
            business,
            subscription=sub,
            today_appointments=overview.today_appointments,
            tomorrow_appointments=overview.tomorrow_appointments,
            public_url=public_url,
            base_url=settings.base_url,
            today=overview.today,
            tomorrow=overview.tomorrow,
            services_count=overview.services_count,
            products_count=overview.products_count,
            today_orders=overview.today_orders,
            bot_connected=overview.bot_connected,
            has_service=overview.has_service,
            has_schedule=overview.has_schedule,
            setup_complete=overview.setup_complete,
            checklist=overview.checklist,
            next_step=overview.next_step,
            setup_percent=overview.setup_percent,
            done_steps=overview.done_steps,
            total_steps=overview.total_steps,
            activation_steps=overview.activation_steps,
            reviews_pending=overview.reviews_pending,
            waitlist_open=overview.waitlist_open,
            open_crm_tasks=overview.open_crm_tasks,
            rating=overview.rating,
            portfolio_count=overview.portfolio_count,
            qr_svg=booking_qr_svg(public_url, scale=5),
            share_snippets=share_snippets(business.name, public_url, mode=business_mode(business)),
        ),
    )
