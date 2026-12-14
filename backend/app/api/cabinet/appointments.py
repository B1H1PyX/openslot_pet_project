"""Cabinet HTTP: upcoming appointments and status changes."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.cabinet_ctx import base_ctx
from app.core.deps import DbSession, get_user_business, require_user
from app.core.http import templates_for
from app.core.i18n import tr
from app.core.security import utcnow
from app.core.templates_ctx import APPOINTMENT_STATUS_CHOICES, set_flash, set_flash_error
from app.db.models import Appointment, AppointmentStatus, BlockedSlot, User

router = APIRouter(tags=["appointments"])


async def _business_appointment(
    db: DbSession, business_id: int, appointment_id: int
) -> Appointment | None:
    appt = await db.get(Appointment, appointment_id)
    if appt and appt.business_id == business_id:
        return appt
    return None


# Allowed status changes from the cabinet. Cancelled is final.
_CLOSED = {AppointmentStatus.completed, AppointmentStatus.no_show}
STATUS_TRANSITIONS: dict[AppointmentStatus, set[AppointmentStatus]] = {
    AppointmentStatus.pending: {AppointmentStatus.confirmed, AppointmentStatus.cancelled},
    AppointmentStatus.confirmed: {AppointmentStatus.cancelled} | _CLOSED,
    AppointmentStatus.completed: _CLOSED - {AppointmentStatus.completed},
    AppointmentStatus.no_show: _CLOSED - {AppointmentStatus.no_show},
    AppointmentStatus.cancelled: set(),
}


@router.get("/appointments", response_class=HTMLResponse)
async def appointments_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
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
    return templates_for(request).TemplateResponse(
        request,
        "app_appointments.html",
        base_ctx(
            request,
            user,
            business,
            appointments=appointments,
            tz=tz,
            status_choices=APPOINTMENT_STATUS_CHOICES,
        ),
    )


@router.post("/appointments/{appointment_id}/cancel")
async def cancel_appointment(
    appointment_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    appt = await _business_appointment(db, business.id, appointment_id)
    if not appt:
        set_flash_error(request, tr("Запис не знайдено"))
    elif AppointmentStatus.cancelled not in STATUS_TRANSITIONS[appt.status]:
        set_flash_error(request, tr("Скасувати можна лише активний запис"))
    else:
        appt.status = AppointmentStatus.cancelled
        await db.commit()
        set_flash(request, tr("Запис скасовано"))
    return RedirectResponse("/app/appointments", status_code=302)


@router.post("/appointments/{appointment_id}/status")
async def update_appointment_status(
    appointment_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    status: str = Form(...),
):
    appt = await _business_appointment(db, business.id, appointment_id)
    allowed = {s.value for s in AppointmentStatus}
    if not appt:
        set_flash_error(request, tr("Запис не знайдено"))
    elif status not in allowed:
        set_flash_error(request, tr("Невірний статус"))
    elif AppointmentStatus(status) not in STATUS_TRANSITIONS[appt.status]:
        # Re-opening a cancelled visit could silently double-book a re-sold slot.
        set_flash_error(request, tr("Такий перехід статусу недоступний"))
    else:
        appt.status = AppointmentStatus(status)
        await db.commit()
        set_flash(request, tr("Статус оновлено"))
    return RedirectResponse("/app/appointments", status_code=302)


@router.post("/appointments/{appointment_id}/reschedule")
async def reschedule_appointment(
    appointment_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    starts_at: str = Form(...),
):
    appt = await _business_appointment(db, business.id, appointment_id)
    if not appt:
        set_flash_error(request, tr("Запис не знайдено"))
        return RedirectResponse("/app/appointments", status_code=302)

    if appt.status in (
        AppointmentStatus.cancelled,
        AppointmentStatus.completed,
        AppointmentStatus.no_show,
    ):
        set_flash_error(request, tr("Цей запис не можна перенести"))
        return RedirectResponse("/app/appointments", status_code=302)

    tz = ZoneInfo(business.timezone)
    try:
        naive = datetime.strptime(starts_at.strip(), "%Y-%m-%dT%H:%M")
    except ValueError:
        set_flash_error(request, tr("Невірний формат дати/часу"))
        return RedirectResponse("/app/appointments", status_code=302)

    new_start = naive.replace(tzinfo=tz)
    duration = appt.duration_minutes
    new_end = new_start + timedelta(minutes=duration)
    clash = (
        (
            await db.execute(
                select(Appointment).where(
                    Appointment.resource_id == appt.resource_id,
                    Appointment.id != appt.id,
                    Appointment.status.not_in(
                        [AppointmentStatus.cancelled, AppointmentStatus.no_show]
                    ),
                    Appointment.starts_at < new_end,
                    Appointment.ends_at > new_start,
                )
            )
        )
        .scalars()
        .first()
    )
    if clash:
        set_flash_error(request, tr("Цей час уже зайнятий"))
        return RedirectResponse("/app/appointments", status_code=302)

    block_clash = (
        (
            await db.execute(
                select(BlockedSlot).where(
                    BlockedSlot.business_id == business.id,
                    BlockedSlot.starts_at < new_end,
                    BlockedSlot.ends_at > new_start,
                )
            )
        )
        .scalars()
        .first()
    )
    if block_clash:
        set_flash_error(request, tr("Цей час заблоковано"))
        return RedirectResponse("/app/appointments", status_code=302)

    appt.starts_at = new_start
    appt.ends_at = new_end
    appt.reminder_sent_at = None
    if appt.status == AppointmentStatus.pending:
        appt.status = AppointmentStatus.confirmed
    await db.commit()
    set_flash(request, tr("Запис перенесено"))
    return RedirectResponse("/app/appointments", status_code=302)
