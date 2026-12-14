from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.api.cabinet_ctx import base_ctx as _base_ctx
from app.core.deps import DbSession, get_user_business, require_user
from app.core.http import templates_for as _t
from app.core.i18n import tr
from app.core.templates_ctx import set_flash, set_flash_error
from app.db.models import Order, OrderStatus, User
from app.services.orders import (
    ORDER_STATUS_CHOICES,
    OrderError,
    change_order_status,
    count_orders,
    list_orders,
)
from app.services.vertical import has_catalog

router = APIRouter(prefix="/app", tags=["orders"])


@router.get("/orders", response_class=HTMLResponse)
async def orders_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    status: str | None = None,
):
    if not has_catalog(business):
        set_flash_error(
            request,
            tr("Замовлення — скоро. Зараз у кабінеті доступний онлайн-запис для майстрів."),
        )
        return RedirectResponse("/app", status_code=302)
    wanted = status if status in {s.value for s in OrderStatus} else None
    orders = await list_orders(db, business.id, status=wanted)
    new_count = await count_orders(db, business.id, status=OrderStatus.new.value)
    return _t(request).TemplateResponse(
        request,
        "app_orders.html",
        _base_ctx(
            request,
            user,
            business,
            orders=orders,
            status_choices=ORDER_STATUS_CHOICES,
            current_status=wanted or "",
            new_count=new_count,
        ),
    )


@router.get("/orders/{order_id}/print", response_class=HTMLResponse)
async def order_print(
    order_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    order = (
        await db.execute(
            select(Order)
            .where(Order.id == order_id, Order.business_id == business.id)
            .options(selectinload(Order.customer), selectinload(Order.items))
        )
    ).scalar_one_or_none()
    if not order:
        set_flash_error(request, tr("Замовлення не знайдено"))
        return RedirectResponse("/app/orders", status_code=302)
    return _t(request).TemplateResponse(
        request,
        "app_order_print.html",
        _base_ctx(request, user, business, order=order),
    )


@router.post("/orders/{order_id}/status")
async def update_order_status(
    order_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    status: str = Form(...),
    return_status: str = Form(""),
):
    order = await db.get(Order, order_id)
    allowed = {s.value for s in OrderStatus}
    if not order or order.business_id != business.id:
        set_flash_error(request, tr("Замовлення не знайдено"))
    elif status not in allowed:
        set_flash_error(request, tr("Невірний статус"))
    else:
        try:
            await change_order_status(db, order, OrderStatus(status))
        except OrderError as exc:
            await db.rollback()
            set_flash_error(request, str(exc))
        else:
            await db.commit()
            set_flash(request, tr("Статус замовлення оновлено"))
    dest = "/app/orders"
    wanted = (return_status or "").strip()
    if wanted in allowed:
        dest = f"/app/orders?status={wanted}"
    return RedirectResponse(dest, status_code=302)
