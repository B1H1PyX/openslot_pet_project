"""Built-in CRM board: search, kanban columns, tasks."""

from __future__ import annotations

from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Appointment, CrmTask, Customer, Order
from app.services.customers import CRM_STAGE_CODES, CRM_STAGES


async def search_customers(db: AsyncSession, business_id: int, query: str = "") -> list[Customer]:
    stmt = select(Customer).where(Customer.business_id == business_id)
    needle = (query or "").strip()
    if needle:
        like = f"%{needle}%"
        stmt = stmt.where(
            or_(
                Customer.name.ilike(like),
                Customer.phone.ilike(like),
                Customer.email.ilike(like),
            )
        )
    return list((await db.execute(stmt.order_by(Customer.name, Customer.id))).scalars().all())


def kanban_columns(customers: list[Customer] | list[dict]) -> list[dict]:
    rows = []
    for customer in customers:
        if isinstance(customer, dict):
            rows.append(customer)
            continue
        rows.append(
            {
                "id": customer.id,
                "name": customer.name,
                "phone": customer.phone,
                "email": customer.email,
                "notes": customer.notes,
                "tags": customer.tags,
                "source": customer.source,
                "stage": customer.stage or "new",
            }
        )
    return [
        {
            "code": code,
            "label": label,
            "customers": [row for row in rows if row["stage"] == code],
        }
        for code, label in CRM_STAGES
    ]


async def customer_history(db: AsyncSession, customer: Customer) -> dict:
    appointments = (
        (
            await db.execute(
                select(Appointment)
                .where(Appointment.customer_id == customer.id)
                .options(selectinload(Appointment.service))
                .order_by(Appointment.starts_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    orders = (
        (
            await db.execute(
                select(Order)
                .where(Order.customer_id == customer.id)
                .options(selectinload(Order.items))
                .order_by(Order.id.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    tasks = (
        (
            await db.execute(
                select(CrmTask)
                .where(CrmTask.customer_id == customer.id)
                .order_by(CrmTask.is_done, CrmTask.id.desc())
            )
        )
        .scalars()
        .all()
    )
    return {
        "appointments": appointments,
        "orders": orders,
        "tasks": tasks,
    }


def parse_task_due(raw: str) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


__all__ = [
    "CRM_STAGES",
    "CRM_STAGE_CODES",
    "search_customers",
    "kanban_columns",
    "customer_history",
    "parse_task_due",
]
