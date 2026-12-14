from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import utcnow
from app.db.models import (
    Appointment,
    AppointmentStatus,
    BlockedSlot,
    Business,
    Resource,
    Service,
    WorkingHours,
)
from app.services.billing import business_can_accept_bookings
from app.services.customers import get_or_create_customer


class BookingError(Exception):
    pass


async def get_default_resource(db: AsyncSession, business_id: int) -> Resource:
    result = await db.execute(
        select(Resource).where(Resource.business_id == business_id, Resource.is_active.is_(True))
    )
    resource = result.scalars().first()
    if not resource:
        raise BookingError("Немає активного ресурсу")
    return resource


def _overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return a_start < b_end and b_start < a_end


async def get_available_slots(
    db: AsyncSession,
    business: Business,
    service: Service,
    day: date,
    resource_id: int | None = None,
) -> list[datetime]:
    if not await business_can_accept_bookings(db, business.id):
        return []

    resource = (
        await db.get(Resource, resource_id)
        if resource_id
        else await get_default_resource(db, business.id)
    )
    if not resource or resource.business_id != business.id:
        raise BookingError("Невірний ресурс")

    tz = ZoneInfo(business.timezone)
    weekday = day.weekday()
    wh_result = await db.execute(
        select(WorkingHours).where(
            WorkingHours.business_id == business.id,
            WorkingHours.weekday == weekday,
        )
    )
    wh = wh_result.scalar_one_or_none()
    if not wh or wh.is_day_off:
        return []

    day_start = datetime.combine(day, wh.start_time, tzinfo=tz)
    day_end = datetime.combine(day, wh.end_time, tzinfo=tz)
    duration = timedelta(minutes=service.duration_minutes)

    ap_result = await db.execute(
        select(Appointment).where(
            Appointment.resource_id == resource.id,
            Appointment.status.not_in([AppointmentStatus.cancelled, AppointmentStatus.no_show]),
            Appointment.starts_at < day_end,
            Appointment.ends_at > day_start,
        )
    )
    appointments = list(ap_result.scalars())

    bl_result = await db.execute(
        select(BlockedSlot).where(
            BlockedSlot.business_id == business.id,
            or_(
                BlockedSlot.resource_id.is_(None),
                BlockedSlot.resource_id == resource.id,
            ),
            BlockedSlot.starts_at < day_end,
            BlockedSlot.ends_at > day_start,
        )
    )
    blocks = list(bl_result.scalars())

    slots: list[datetime] = []
    cursor = day_start
    now = utcnow().astimezone(tz)
    step = timedelta(minutes=15)
    while cursor + duration <= day_end:
        end = cursor + duration
        if cursor >= now:
            clash = any(
                _overlaps(cursor, end, a.starts_at.astimezone(tz), a.ends_at.astimezone(tz))
                for a in appointments
            ) or any(
                _overlaps(cursor, end, b.starts_at.astimezone(tz), b.ends_at.astimezone(tz))
                for b in blocks
            )
            if not clash:
                slots.append(cursor)
        cursor += step
    return slots


def _session_dialect_name(db: AsyncSession) -> str:
    bind = getattr(db, "bind", None)
    if bind is None:
        try:
            bind = db.get_bind()
        except Exception:
            bind = None
    if bind is None:
        try:
            bind = db.sync_session.get_bind()
        except Exception:
            return ""
    return getattr(getattr(bind, "dialect", None), "name", "") or ""


async def _lock_resource_for_booking(db: AsyncSession, resource_id: int) -> None:
    """Acquire a write lock on the resource row when the dialect supports it.

    SQLite limitation: ``SELECT … FOR UPDATE`` does not block concurrent writers
    the way Postgres does. Tests and local SQLite rely on the subsequent clash
    query within a single connection; deploy Postgres in production.
    """
    dialect = _session_dialect_name(db)
    if dialect == "sqlite":
        return
    # A swallowed lock error would silently re-open the double-booking race.
    await db.execute(select(Resource).where(Resource.id == resource_id).with_for_update())


async def create_appointment(
    db: AsyncSession,
    *,
    business: Business,
    service: Service,
    starts_at: datetime,
    customer_name: str,
    customer_phone: str,
    telegram_id: int | None = None,
    resource_id: int | None = None,
    customer_email: str = "",
) -> Appointment:
    if not await business_can_accept_bookings(db, business.id):
        raise BookingError("Запис тимчасово недоступний (підписка)")
    if service.business_id != business.id or not service.is_active:
        raise BookingError("Ця послуга зараз недоступна")
    if not 0 < service.duration_minutes <= 24 * 60:
        raise BookingError("Некоректна тривалість послуги")

    resource = (
        await db.get(Resource, resource_id)
        if resource_id
        else await get_default_resource(db, business.id)
    )
    if not resource or resource.business_id != business.id:
        raise BookingError("Невірний ресурс")

    tz = ZoneInfo(business.timezone)
    if starts_at.tzinfo is None:
        starts_at = starts_at.replace(tzinfo=tz)
    else:
        starts_at = starts_at.astimezone(tz)
    ends_at = starts_at + timedelta(minutes=service.duration_minutes)

    # Serialize booking creation per resource.
    # Postgres: row-level FOR UPDATE on the Resource locks concurrent writers.
    # SQLite: FOR UPDATE is a no-op; clash check below is best-effort only.
    # Production must use Postgres for true concurrent booking safety.
    await _lock_resource_for_booking(db, resource.id)

    clash_q = await db.execute(
        select(Appointment).where(
            Appointment.resource_id == resource.id,
            Appointment.status.not_in([AppointmentStatus.cancelled, AppointmentStatus.no_show]),
            Appointment.starts_at < ends_at,
            Appointment.ends_at > starts_at,
        )
    )
    if clash_q.scalars().first():
        raise BookingError("Цей час уже зайнятий")

    day = starts_at.date()
    available = await get_available_slots(db, business, service, day, resource_id=resource.id)
    ok = any(abs((s - starts_at).total_seconds()) < 1 for s in available)
    if not ok:
        raise BookingError("Обраний час недоступний")

    customer = await get_or_create_customer(
        db,
        business_id=business.id,
        name=customer_name,
        phone=customer_phone,
        telegram_id=telegram_id,
        email=customer_email,
        source="booking",
    )

    appt = Appointment(
        business_id=business.id,
        resource_id=resource.id,
        service_id=service.id,
        service_name=service.name,
        service_duration_minutes=service.duration_minutes,
        customer_id=customer.id,
        starts_at=starts_at,
        ends_at=ends_at,
        status=AppointmentStatus.confirmed,
    )
    db.add(appt)
    await db.flush()
    return appt
