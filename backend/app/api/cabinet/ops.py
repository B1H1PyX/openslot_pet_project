"""Cabinet HTTP: blocked slots, services, and working hours."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select, update

from app.api.cabinet_ctx import base_ctx
from app.core.config import get_settings
from app.core.deps import DbSession, get_user_business, require_user
from app.core.http import templates_for
from app.core.i18n import tr
from app.core.security import utcnow
from app.core.templates_ctx import set_flash, set_flash_error
from app.db.models import Appointment, BlockedSlot, Service, User, WaitlistEntry, WorkingHours
from app.services.plans import entitlements_for
from app.services.service_images import (
    delete_service_image_file,
    public_image_url,
    save_service_image,
)

router = APIRouter(tags=["ops"])


MAX_SERVICE_PRICE = Decimal("999999")


def _validate_service_fields(name: str, price: str, duration_minutes: int) -> tuple[str, Decimal]:
    """Reject values that would crash slot maths or show nonsense on the storefront."""
    clean_name = (name or "").strip()
    if not clean_name or len(clean_name) > 255:
        raise ValueError(tr("Вкажіть назву послуги (до 255 символів)"))
    try:
        amount = Decimal((price or "0").strip().replace(",", "."))
    except InvalidOperation as exc:
        raise ValueError(tr("Ціна має бути числом")) from exc
    if not amount.is_finite() or amount < 0 or amount > MAX_SERVICE_PRICE:
        raise ValueError(tr("Ціна має бути від 0 до 999 999 грн"))
    if not 5 <= duration_minutes <= 720:
        raise ValueError(tr("Тривалість — від 5 до 720 хвилин"))
    return clean_name, amount.quantize(Decimal("0.01"))


@router.get("/blocks", response_class=HTMLResponse)
async def blocks_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    tz = ZoneInfo(business.timezone)
    now = utcnow().astimezone(tz)
    blocks = (
        (
            await db.execute(
                select(BlockedSlot)
                .where(
                    BlockedSlot.business_id == business.id,
                    BlockedSlot.ends_at >= now,
                )
                .order_by(BlockedSlot.starts_at)
                .limit(200)
            )
        )
        .scalars()
        .all()
    )
    ent = entitlements_for(business.subscription)
    return templates_for(request).TemplateResponse(
        request,
        "app_blocks.html",
        base_ctx(
            request,
            user,
            business,
            blocks=blocks,
            tz=tz,
            max_blocks=ent.max_blocks,
        ),
    )


@router.post("/blocks")
async def create_block(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    starts_at: str = Form(...),
    ends_at: str = Form(...),
    reason: str = Form(""),
):
    tz = ZoneInfo(business.timezone)
    try:
        start = datetime.strptime(starts_at.strip(), "%Y-%m-%dT%H:%M").replace(tzinfo=tz)
        end = datetime.strptime(ends_at.strip(), "%Y-%m-%dT%H:%M").replace(tzinfo=tz)
    except ValueError:
        set_flash_error(request, tr("Невірний формат дати/часу"))
        return RedirectResponse("/app/blocks", status_code=302)

    if end <= start:
        set_flash_error(request, tr("Кінець має бути пізніше за початок"))
        return RedirectResponse("/app/blocks", status_code=302)

    ent = entitlements_for(business.subscription)
    blocks_count = (
        await db.execute(
            select(func.count())
            .select_from(BlockedSlot)
            .where(
                BlockedSlot.business_id == business.id,
                BlockedSlot.ends_at >= utcnow().astimezone(tz),
            )
        )
    ).scalar_one()
    if blocks_count >= ent.max_blocks:
        set_flash_error(
            request,
            tr("Ліміт блоків для тарифу ({n}). Оновіть план у «Підписка».", n=ent.max_blocks),
        )
        return RedirectResponse("/app/blocks", status_code=302)

    db.add(
        BlockedSlot(
            business_id=business.id,
            starts_at=start,
            ends_at=end,
            reason=reason.strip()[:255],
        )
    )
    await db.commit()
    set_flash(request, tr("Слот заблоковано"))
    return RedirectResponse("/app/blocks", status_code=302)


@router.post("/blocks/{block_id}/delete")
async def delete_block(
    block_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    block = await db.get(BlockedSlot, block_id)
    if block and block.business_id == business.id:
        await db.delete(block)
        await db.commit()
        set_flash(request, tr("Блокування видалено"))
    else:
        set_flash_error(request, tr("Блокування не знайдено"))
    return RedirectResponse("/app/blocks", status_code=302)


@router.get("/services", response_class=HTMLResponse)
async def services_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    edit: int | None = None,
):
    services = (
        (
            await db.execute(
                select(Service).where(Service.business_id == business.id).order_by(Service.id)
            )
        )
        .scalars()
        .all()
    )
    edit_service = next((s for s in services if s.id == edit), None)
    ent = entitlements_for(business.subscription)
    settings = get_settings()
    return templates_for(request).TemplateResponse(
        request,
        "app_services.html",
        base_ctx(
            request,
            user,
            business,
            services=services,
            edit_service=edit_service,
            can_photos=ent.service_photos,
            max_services=ent.max_services,
            max_image_mb=settings.max_service_image_mb,
            public_image_url=public_image_url,
        ),
    )


@router.post("/services")
async def create_service(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    name: str = Form(...),
    price: str = Form("0"),
    duration_minutes: int = Form(60),
    description: str = Form(""),
    image: UploadFile | None = File(None),
):
    ent = entitlements_for(business.subscription)
    count = (
        await db.execute(
            select(func.count()).select_from(Service).where(Service.business_id == business.id)
        )
    ).scalar_one()
    if count >= ent.max_services:
        set_flash_error(
            request,
            tr("Ліміт послуг для тарифу: {n}. Оновіть план у «Підписка».", n=ent.max_services),
        )
        return RedirectResponse("/app/services", status_code=302)

    try:
        clean_name, clean_price = _validate_service_fields(name, price, duration_minutes)
    except ValueError as exc:
        set_flash_error(request, str(exc))
        return RedirectResponse("/app/services", status_code=302)
    service = Service(
        business_id=business.id,
        name=clean_name,
        price=clean_price,
        duration_minutes=duration_minutes,
        description=description.strip(),
    )
    db.add(service)
    await db.flush()

    if image and image.filename:
        if not ent.service_photos:
            set_flash_error(
                request,
                tr("Фото послуг доступні з тарифу Pro. Послугу створено без фото."),
            )
        else:
            try:
                service.image_path = await save_service_image(image, business.id, service.id)
            except ValueError as e:
                set_flash_error(request, str(e))
                await db.commit()
                return RedirectResponse("/app/services", status_code=302)

    await db.commit()
    set_flash(request, tr("Послугу додано"))
    return RedirectResponse("/app/services", status_code=302)


@router.post("/services/{service_id}/edit")
async def edit_service(
    service_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    name: str = Form(...),
    price: str = Form("0"),
    duration_minutes: int = Form(60),
    description: str = Form(""),
    remove_image: str = Form(""),
    image: UploadFile | None = File(None),
):
    service = await db.get(Service, service_id)
    if not service or service.business_id != business.id:
        set_flash_error(request, tr("Послугу не знайдено"))
        return RedirectResponse("/app/services", status_code=302)

    try:
        clean_name, clean_price = _validate_service_fields(name, price, duration_minutes)
    except ValueError as exc:
        set_flash_error(request, str(exc))
        return RedirectResponse("/app/services", status_code=302)
    service.name = clean_name
    service.price = clean_price
    service.duration_minutes = duration_minutes
    service.description = description.strip()
    ent = entitlements_for(business.subscription)

    if remove_image == "1" and service.image_path:
        delete_service_image_file(service.image_path)
        service.image_path = ""

    if image and image.filename:
        if not ent.service_photos:
            set_flash_error(request, tr("Фото послуг доступні з тарифу Pro"))
        else:
            try:
                if service.image_path:
                    delete_service_image_file(service.image_path)
                service.image_path = await save_service_image(image, business.id, service.id)
            except ValueError as e:
                set_flash_error(request, str(e))
                await db.commit()
                return RedirectResponse(f"/app/services?edit={service.id}", status_code=302)

    await db.commit()
    set_flash(request, tr("Послугу оновлено"))
    return RedirectResponse("/app/services", status_code=302)


@router.post("/services/{service_id}/toggle")
async def toggle_service(
    service_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    service = await db.get(Service, service_id)
    if service and service.business_id == business.id:
        service.is_active = not service.is_active
        await db.commit()
        set_flash(
            request,
            tr("Послугу увімкнено") if service.is_active else "Послугу вимкнено",
        )
    return RedirectResponse("/app/services", status_code=302)


@router.post("/services/{service_id}/delete")
async def delete_service(
    service_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    _ = user
    service = await db.get(Service, service_id)
    if not service or service.business_id != business.id:
        set_flash_error(request, tr("Послугу не знайдено"))
        return RedirectResponse("/app/services", status_code=302)

    appointments = (
        (await db.execute(select(Appointment).where(Appointment.service_id == service.id)))
        .scalars()
        .all()
    )
    for appt in appointments:
        appt.service_name = service.name
        appt.service_duration_minutes = service.duration_minutes
        appt.service_id = None

    await db.execute(
        update(WaitlistEntry).where(WaitlistEntry.service_id == service.id).values(service_id=None)
    )
    if service.image_path:
        delete_service_image_file(service.image_path)
    await db.delete(service)
    await db.commit()
    set_flash(request, tr("Послугу видалено"))
    return RedirectResponse("/app/services", status_code=302)


@router.get("/schedule", response_class=HTMLResponse)
async def schedule_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    hours = (
        (
            await db.execute(
                select(WorkingHours)
                .where(WorkingHours.business_id == business.id)
                .order_by(WorkingHours.weekday)
            )
        )
        .scalars()
        .all()
    )
    days = [tr(d) for d in ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд")]
    return templates_for(request).TemplateResponse(
        request,
        "app_schedule.html",
        base_ctx(request, user, business, hours=hours, days=days),
    )


@router.post("/schedule")
async def update_schedule(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    form = await request.form()
    hours = (
        (await db.execute(select(WorkingHours).where(WorkingHours.business_id == business.id)))
        .scalars()
        .all()
    )
    for wh in hours:
        wh.is_day_off = form.get(f"off_{wh.weekday}") == "on"
        try:
            start_raw = str(form.get(f"start_{wh.weekday}") or "").strip()
            end_raw = str(form.get(f"end_{wh.weekday}") or "").strip()
            start = datetime.strptime(start_raw, "%H:%M").time() if start_raw else wh.start_time
            end = datetime.strptime(end_raw, "%H:%M").time() if end_raw else wh.end_time
        except ValueError:
            await db.rollback()
            set_flash_error(request, tr("Час вказуйте у форматі ГГ:ХХ"))
            return RedirectResponse("/app/schedule", status_code=302)
        if not wh.is_day_off and end <= start:
            await db.rollback()
            set_flash_error(request, tr("Кінець робочого дня має бути пізніше за початок"))
            return RedirectResponse("/app/schedule", status_code=302)
        wh.start_time, wh.end_time = start, end
    await db.commit()
    set_flash(request, tr("Графік збережено"))
    return RedirectResponse("/app/schedule", status_code=302)
