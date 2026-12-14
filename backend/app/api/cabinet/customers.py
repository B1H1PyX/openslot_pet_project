"""Cabinet HTTP: built-in CRM board, cards, tasks, notes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.api.cabinet_ctx import base_ctx
from app.core.access import crm_addon_or_redirect
from app.core.deps import DbSession, get_user_business, require_user
from app.core.http import templates_for
from app.core.i18n import tr
from app.core.templates_ctx import set_flash, set_flash_error
from app.db.models import CrmTask, Customer, User
from app.services.crm_board import (
    CRM_STAGES,
    customer_history,
    kanban_columns,
    parse_task_due,
    search_customers,
)

router = APIRouter(tags=["customers"])


@router.get("/customers", response_class=HTMLResponse)
async def customers_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    q: str = "",
):
    query = (q or "").strip()
    rows = await search_customers(db, business.id, query)
    columns = kanban_columns(rows)
    customers = [c for col in columns for c in col["customers"]]
    return templates_for(request).TemplateResponse(
        request,
        "app_customers.html",
        base_ctx(
            request,
            user,
            business,
            customers=customers,
            crm_columns=columns,
            crm_stages=CRM_STAGES,
            crm_query=query,
        ),
    )


@router.get("/customers/{customer_id}", response_class=HTMLResponse)
async def customer_card(
    customer_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    blocked = crm_addon_or_redirect(request, business)
    if blocked:
        return blocked
    customer = await db.get(Customer, customer_id)
    if not customer or customer.business_id != business.id:
        set_flash_error(request, tr("Клієнта не знайдено"))
        return RedirectResponse("/app/customers", status_code=302)
    history = await customer_history(db, customer)
    return templates_for(request).TemplateResponse(
        request,
        "app_customer.html",
        base_ctx(
            request,
            user,
            business,
            customer=customer,
            appointments=history["appointments"],
            customer_orders=history["orders"],
            tasks=history["tasks"],
            crm_stages=CRM_STAGES,
        ),
    )


@router.post("/customers/{customer_id}/stage")
async def customer_stage(
    customer_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    stage: str = Form("new"),
):
    blocked = crm_addon_or_redirect(request, business)
    if blocked:
        return blocked
    allowed = {code for code, _label in CRM_STAGES}
    customer = await db.get(Customer, customer_id)
    if not customer or customer.business_id != business.id:
        set_flash_error(request, tr("Клієнта не знайдено"))
    elif stage not in allowed:
        set_flash_error(request, tr("Невідомий етап"))
    else:
        customer.stage = stage
        await db.commit()
        set_flash(request, tr("Етап оновлено"))
    nxt = request.headers.get("referer") or "/app/customers"
    if "/app/customers/" in (nxt or ""):
        return RedirectResponse(f"/app/customers/{customer_id}", status_code=302)
    return RedirectResponse("/app/customers", status_code=302)


@router.post("/customers/{customer_id}/tasks")
async def customer_add_task(
    customer_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    title: str = Form(""),
    due_at: str = Form(""),
):
    blocked = crm_addon_or_redirect(request, business)
    if blocked:
        return blocked
    customer = await db.get(Customer, customer_id)
    if not customer or customer.business_id != business.id:
        set_flash_error(request, tr("Клієнта не знайдено"))
        return RedirectResponse("/app/customers", status_code=302)
    text = title.strip()[:255]
    if not text:
        set_flash_error(request, tr("Вкажіть назву задачі"))
        return RedirectResponse(f"/app/customers/{customer_id}", status_code=302)
    due = parse_task_due(due_at)
    db.add(
        CrmTask(
            business_id=business.id,
            customer_id=customer.id,
            title=text,
            due_at=due,
        )
    )
    await db.commit()
    set_flash(request, tr("Задачу додано"))
    return RedirectResponse(f"/app/customers/{customer_id}", status_code=302)


@router.post("/customers/{customer_id}/tasks/{task_id}/done")
async def customer_task_done(
    customer_id: int,
    task_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    blocked = crm_addon_or_redirect(request, business)
    if blocked:
        return blocked
    task = await db.get(CrmTask, task_id)
    if not task or task.business_id != business.id or task.customer_id != customer_id:
        set_flash_error(request, tr("Задачу не знайдено"))
        return RedirectResponse(f"/app/customers/{customer_id}", status_code=302)
    task.is_done = True
    await db.commit()
    set_flash(request, tr("Задачу виконано"))
    return RedirectResponse(f"/app/customers/{customer_id}", status_code=302)


@router.post("/customers/{customer_id}/notes")
async def save_customer_notes(
    customer_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    notes: str = Form(""),
    tags: str = Form(""),
    email: str = Form(""),
):
    customer = await db.get(Customer, customer_id)
    if not customer or customer.business_id != business.id:
        set_flash_error(request, tr("Клієнта не знайдено"))
    else:
        customer.notes = notes.strip()[:2000]
        customer.tags = tags.strip()[:255]
        customer.email = email.strip()[:255]
        await db.commit()
        set_flash(request, tr("Картку клієнта оновлено"))
    return RedirectResponse(f"/app/customers/{customer_id}", status_code=302)
