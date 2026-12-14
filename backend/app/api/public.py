from __future__ import annotations

from datetime import date, datetime
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.deps import DbSession, get_current_user
from app.core.i18n import tr
from app.core.ratelimit import public_form_limiter
from app.core.templates_ctx import brand_ctx, pop_flash, set_flash, set_flash_error
from app.db.models import Business, Customer, PortfolioImage, Product, Service, User, WaitlistEntry
from app.services.billing import business_can_accept_bookings
from app.services.booking import BookingError, create_appointment, get_available_slots
from app.services.cart import add_to_cart, cart_qty, get_cart, save_cart
from app.services.catalog import (
    group_catalog_for_display,
    group_products_by_category,
    list_products,
)
from app.services.channel_gate import channel_invite_hint
from app.services.crm import appointment_payload, order_payload, push_crm_event
from app.services.customers import CustomerError, normalize_phone
from app.services.layouts import get_layout
from app.services.orders import OrderError, create_order
from app.services.plans import entitlements_for, has_feature
from app.services.reminder_optin import remind_deep_link
from app.services.reviews import ReviewError, add_review, published_reviews, rating_summary
from app.services.service_images import public_image_url
from app.services.themes import get_theme, theme_style_attr
from app.services.vertical import (
    business_mode,
    catalog_noun,
    has_bookings,
    has_catalog,
    is_hospitality,
)

router = APIRouter(tags=["public"])


def _t(request: Request):
    return request.app.state.templates


def _channel_note(business: Business, sub) -> str | None:
    if not business.require_channel_sub:
        return None
    if not has_feature(sub, "channel_gate"):
        return None
    link = channel_invite_hint(business.required_channel_link, business.required_channel_id)
    if link:
        return tr("Для запису через Telegram потрібна підписка на канал: {link}", link=link)
    if business.required_channel_id:
        return tr(
            "Для запису через Telegram потрібна підписка на канал {channel}.",
            channel=business.required_channel_id,
        )
    return None


def _not_found(request: Request, user, message: str):
    return _t(request).TemplateResponse(
        request,
        "error.html",
        {
            "status_code": 404,
            "title": tr("Бізнес не знайдено"),
            "message": message,
            "user": user,
            **brand_ctx(),
            **pop_flash(request),
        },
        status_code=404,
    )


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _too_many(request: Request, user: Optional[User]) -> HTMLResponse:
    return _t(request).TemplateResponse(
        request,
        "error.html",
        {
            "status_code": 429,
            "title": tr("Забагато запитів"),
            "message": tr("Спробуйте ще раз за кілька хвилин."),
            "user": user,
            **brand_ctx(),
            **pop_flash(request),
        },
        status_code=429,
    )


async def _load_business(db: DbSession, slug: str) -> Business | None:
    return (
        await db.execute(
            select(Business)
            .where(Business.slug == slug, Business.is_active.is_(True))
            .options(
                selectinload(Business.services),
                selectinload(Business.subscription),
                selectinload(Business.bot),
            )
        )
    ).scalar_one_or_none()


async def _storefront_ctx(db: DbSession, business: Business) -> dict:
    """Reviews, gallery and policies — the trust layer around the slot picker."""
    ent = entitlements_for(business.subscription)
    reviews = await published_reviews(db, business.id) if ent.reviews else []
    rating = await rating_summary(db, business.id) if ent.reviews else None
    gallery = []
    if ent.portfolio_limit > 0:
        gallery = list(
            (
                await db.execute(
                    select(PortfolioImage)
                    .where(PortfolioImage.business_id == business.id)
                    .order_by(PortfolioImage.sort_order, PortfolioImage.id)
                    .limit(ent.portfolio_limit)
                )
            ).scalars()
        )
    return {
        "reviews": reviews,
        "rating": rating,
        "gallery": gallery,
        "can_review": ent.reviews,
        "can_waitlist": ent.waitlist,
        "show_branding": not ent.remove_branding,
        "mode": business_mode(business),
        "has_bookings": has_bookings(business),
        "has_catalog": has_catalog(business),
        "is_hospitality": is_hospitality(business),
        "catalog_noun": catalog_noun(business),
        "theme": get_theme(business.theme_id),
        "theme_style": theme_style_attr(business.theme_id),
        "layout_id": get_layout(getattr(business, "layout_id", None)).id,
        "public_image_url": public_image_url,
    }


@router.get("/b/{slug}", response_class=HTMLResponse)
async def public_booking(
    slug: str,
    request: Request,
    db: DbSession,
    service_id: int | None = None,
    day: str | None = None,
    user: Optional[User] = Depends(get_current_user),
):
    business = await _load_business(db, slug)
    if not business:
        return _not_found(request, user, tr("Посилання для запису недійсне або бізнес вимкнено."))

    can_book = await business_can_accept_bookings(db, business.id)
    services = [s for s in business.services if s.is_active]
    products = await list_products(db, business.id, active_only=True)
    selected = next((s for s in services if s.id == service_id), None)
    table = request.query_params.get("table") or ""
    slots: list[datetime] = []
    selected_day: date | None = None
    day_error = None
    if selected and day:
        try:
            selected_day = date.fromisoformat(day)
            slots = await get_available_slots(db, business, selected, selected_day)
        except ValueError:
            day_error = tr("Некоректна дата")

    similar_services = []
    if selected:
        similar_services = [s for s in services if s.id != selected.id][:8]

    return _t(request).TemplateResponse(
        request,
        "public_booking.html",
        {
            "business": business,
            "services": services,
            "selected": selected,
            "similar_services": similar_services,
            "day": selected_day.isoformat() if selected_day else "",
            "slots": slots,
            "can_book": can_book,
            "error": day_error,
            "user": user,
            "channel_note": _channel_note(business, business.subscription),
            "products": products,
            "products_by_category": group_products_by_category(products),
            "catalog_groups": group_catalog_for_display(products),
            "cart": get_cart(request, business.id),
            "cart_qty": cart_qty,
            "table": table,
            **await _storefront_ctx(db, business),
            **brand_ctx(),
            **pop_flash(request),
        },
    )


@router.post("/b/{slug}")
async def public_booking_submit(
    slug: str,
    request: Request,
    db: DbSession,
    service_id: int = Form(...),
    slot: str = Form(...),
    name: str = Form(...),
    phone: str = Form(...),
    email: str = Form(""),
    user: Optional[User] = Depends(get_current_user),
):
    if not public_form_limiter.hit(f"book:{_client_ip(request)}"):
        return _too_many(request, user)
    business = await _load_business(db, slug)
    if not business:
        return _not_found(request, user, tr("Посилання для запису недійсне або бізнес вимкнено."))

    service = await db.get(Service, service_id)
    if not service or service.business_id != business.id or not service.is_active:
        return _t(request).TemplateResponse(
            request,
            "error.html",
            {
                "status_code": 400,
                "title": tr("Послугу не знайдено"),
                "message": tr("Оберіть послугу зі списку ще раз."),
                "user": user,
                **brand_ctx(),
                **pop_flash(request),
            },
            status_code=400,
        )

    customer = None
    known_customer = False
    try:
        try:
            starts = datetime.fromisoformat(slot)
        except ValueError as exc:
            raise BookingError(tr("Оберіть час зі списку")) from exc
        phone = normalize_phone(phone)
        known_customer = (
            await db.execute(
                select(Customer.id).where(
                    Customer.business_id == business.id, Customer.phone == phone
                )
            )
        ).first() is not None
        if starts.tzinfo is None:
            starts = starts.replace(tzinfo=ZoneInfo(business.timezone))
        appt = await create_appointment(
            db,
            business=business,
            service=service,
            starts_at=starts,
            customer_name=name.strip(),
            customer_phone=phone,
            customer_email=email.strip(),
        )
        customer = await db.get(Customer, appt.customer_id)
        if customer is not None:
            appt.customer = customer
        await db.commit()
        await push_crm_event(
            business,
            "appointment.created",
            appointment_payload(appt, customer_name=name.strip(), service_name=service.name),
        )
    except (BookingError, CustomerError) as e:
        await db.rollback()
        # Rollback expires every loaded object; touching them lazily under asyncio
        # raises MissingGreenlet, so reload what the template needs.
        business = await _load_business(db, slug)
        if business is None:
            return _not_found(
                request, user, tr("Посилання для запису недійсне або бізнес вимкнено.")
            )
        service = await db.get(Service, service_id)
        services = (
            (
                await db.execute(
                    select(Service).where(
                        Service.business_id == business.id, Service.is_active.is_(True)
                    )
                )
            )
            .scalars()
            .all()
        )
        return _t(request).TemplateResponse(
            request,
            "public_booking.html",
            {
                "business": business,
                "services": services,
                "selected": service,
                "day": "",
                "slots": [],
                "can_book": True,
                "error": str(e),
                "user": user,
                **await _storefront_ctx(db, business),
                **brand_ctx(),
                **pop_flash(request),
            },
            status_code=400,
        )

    reminder_opt_in_url = None
    reminder_opt_in_blocked = None
    if customer is None:
        customer = await db.get(Customer, appt.customer_id)
    bot = business.bot
    # A phone number alone does not prove identity: only a brand-new customer
    # gets the deep link that binds a Telegram chat to the record.
    if customer and not customer.telegram_id and not known_customer:
        if not has_feature(business.subscription, "reminders"):
            reminder_opt_in_blocked = "no_feature"
        elif not (bot and bot.is_active and (bot.username or "").strip()):
            reminder_opt_in_blocked = "no_bot"
        else:
            reminder_opt_in_url = remind_deep_link(bot.username, customer.id, business.id)

    return _t(request).TemplateResponse(
        request,
        "public_booking_success.html",
        {
            "business": business,
            "appointment": appt,
            "service": service,
            "user": user,
            "customer": customer,
            "reminder_opt_in_url": reminder_opt_in_url,
            "reminder_opt_in_blocked": reminder_opt_in_blocked,
            **await _storefront_ctx(db, business),
            **brand_ctx(),
            **pop_flash(request),
        },
    )


@router.get("/b/{slug}/p/{product_id}", response_class=HTMLResponse)
async def public_product_page(
    slug: str,
    product_id: int,
    request: Request,
    db: DbSession,
    user: Optional[User] = Depends(get_current_user),
):
    business = await _load_business(db, slug)
    if not business:
        return _not_found(request, user, tr("Посилання недійсне."))
    product = await db.get(Product, product_id)
    if not product or product.business_id != business.id or not product.is_active:
        return _not_found(request, user, tr("Товар не знайдено."))

    catalog = await list_products(db, business.id, active_only=True)
    siblings = []
    if product.variant_group:
        siblings = [item for item in catalog if item.variant_group == product.variant_group]

    # Gallery: current photo first, then other variant photos (unique paths).
    gallery: list[dict] = []
    seen_paths: set[str] = set()
    for item in [product, *siblings]:
        path = (item.image_path or "").strip()
        if not path or path in seen_paths:
            continue
        seen_paths.add(path)
        gallery.append({"path": path, "product_id": item.id, "label": item.name})

    # Similar: same category first, one card per variant group, skip current family.
    family_ids = {item.id for item in siblings} | {product.id}
    family_groups = {
        (item.variant_group or "").strip()
        for item in siblings
        if (item.variant_group or "").strip()
    }
    if (product.variant_group or "").strip():
        family_groups.add(product.variant_group.strip())

    def _not_family(item: Product) -> bool:
        if item.id in family_ids:
            return False
        group = (item.variant_group or "").strip()
        return not group or group not in family_groups

    same_cat = [
        item
        for item in catalog
        if _not_family(item)
        and (item.category or "").strip() == (product.category or "").strip()
        and (product.category or "").strip()
    ]
    others = [item for item in catalog if _not_family(item) and item not in same_cat]
    similar = []
    seen_groups: set[str] = set()
    for item in [*same_cat, *others]:
        group = (item.variant_group or "").strip() or f"id:{item.id}"
        if group in seen_groups:
            continue
        seen_groups.add(group)
        similar.append(item)
        if len(similar) >= 8:
            break

    return _t(request).TemplateResponse(
        request,
        "public_product.html",
        {
            **await _storefront_ctx(db, business),
            "business": business,
            "product": product,
            "siblings": siblings,
            "product_gallery": gallery,
            "similar": similar,
            "cart_qty": cart_qty(get_cart(request, business.id), product.id),
            "user": user,
            "can_book": await business_can_accept_bookings(db, business.id),
            **brand_ctx(),
            **pop_flash(request),
        },
    )


def _safe_storefront_next(slug: str, candidate: str) -> str:
    dest = f"/b/{slug}"
    path = (candidate or "").strip()
    prefix = f"/b/{slug}"
    if path.startswith("//") or "://" in path or "\\" in path:
        return dest
    if path == prefix or path.startswith(prefix + "/") or path.startswith(prefix + "?"):
        return path
    return dest


@router.post("/b/{slug}/cart")
async def public_cart_add(
    slug: str,
    request: Request,
    db: DbSession,
    product_id: int = Form(...),
    qty: int = Form(1),
    next: str = Form(""),
    user: Optional[User] = Depends(get_current_user),
):
    business = await _load_business(db, slug)
    if not business:
        return _not_found(request, user, tr("Посилання недійсне."))
    product = await db.get(Product, product_id)
    if not product or product.business_id != business.id or not product.is_active:
        set_flash_error(request, tr("Товар недоступний"))
        return RedirectResponse(f"/b/{slug}", status_code=302)
    add_to_cart(request, business.id, product.id, max(1, qty))
    set_flash(request, tr("«{name}» у кошику", name=product.name))
    return RedirectResponse(_safe_storefront_next(slug, next), status_code=302)


@router.post("/b/{slug}/order")
async def public_order_submit(
    slug: str,
    request: Request,
    db: DbSession,
    name: str = Form(...),
    phone: str = Form(...),
    fulfillment: str = Form("pickup"),
    table: str = Form(""),
    notes: str = Form(""),
    user: Optional[User] = Depends(get_current_user),
):
    if not public_form_limiter.hit(f"order:{_client_ip(request)}"):
        return _too_many(request, user)
    business = await _load_business(db, slug)
    if not business:
        return _not_found(request, user, tr("Посилання недійсне."))

    form = await request.form()
    products = await list_products(db, business.id, active_only=True)
    by_id = {p.id: p for p in products}
    items = []
    for product in products:
        raw = form.get(f"qty_{product.id}")
        try:
            qty = int(raw or 0)
        except (TypeError, ValueError):
            qty = 0
        if qty > 0 and product.id in by_id:
            items.append((product, qty))
    if not items:
        cart = get_cart(request, business.id)
        for product in products:
            qty = cart_qty(cart, product.id)
            if qty:
                items.append((product, qty))
    try:
        order = await create_order(
            db,
            business=business,
            items=items,
            customer_name=name,
            customer_phone=phone,
            fulfillment=fulfillment,
            table_label=table,
            notes=notes,
            source="web",
        )
        await db.commit()
        await db.refresh(order, attribute_names=["items", "customer"])
        await push_crm_event(business, "order.created", order_payload(order))
        save_cart(request, business.id, {})
    except OrderError as exc:
        set_flash_error(request, str(exc))
        return RedirectResponse(f"/b/{slug}", status_code=302)

    set_flash(
        request, tr("Замовлення №{id} прийнято · {total} грн", id=order.id, total=order.total)
    )
    return RedirectResponse(f"/b/{slug}", status_code=302)


@router.post("/b/{slug}/review")
async def public_submit_review(
    slug: str,
    request: Request,
    db: DbSession,
    author_name: str = Form(...),
    rating: str = Form("5"),
    comment: str = Form(""),
    user: Optional[User] = Depends(get_current_user),
):
    if not public_form_limiter.hit(f"review:{_client_ip(request)}"):
        return _too_many(request, user)
    business = await _load_business(db, slug)
    if not business:
        return _not_found(request, user, tr("Посилання недійсне."))

    if not has_feature(business.subscription, "reviews"):
        set_flash_error(request, tr("Заклад не приймає відгуки через OpenSlot"))
        return RedirectResponse(f"/b/{slug}", status_code=302)

    try:
        await add_review(
            db,
            business_id=business.id,
            author_name=author_name,
            rating=rating,
            comment=comment,
        )
        await db.commit()
    except ReviewError as e:
        await db.rollback()
        set_flash_error(request, str(e))
        return RedirectResponse(f"/b/{slug}#reviews", status_code=302)

    set_flash(
        request,
        tr("Дякуємо! Відгук надіслано — він зʼявиться після перевірки закладом."),
    )
    return RedirectResponse(f"/b/{slug}#reviews", status_code=302)


@router.post("/b/{slug}/waitlist")
async def public_join_waitlist(
    slug: str,
    request: Request,
    db: DbSession,
    name: str = Form(""),
    phone: str = Form(""),
    service_id: str = Form(""),
    desired_date: str = Form(""),
    note: str = Form(""),
    user: Optional[User] = Depends(get_current_user),
):
    if not public_form_limiter.hit(f"waitlist:{_client_ip(request)}"):
        return _too_many(request, user)
    business = await _load_business(db, slug)
    if not business:
        return _not_found(request, user, tr("Посилання недійсне."))

    if not has_feature(business.subscription, "waitlist"):
        set_flash_error(request, tr("Лист очікування недоступний для цього закладу"))
        return RedirectResponse(f"/b/{slug}", status_code=302)

    clean_name = name.strip()
    clean_phone = phone.strip()
    if not clean_name or not clean_phone:
        set_flash_error(request, tr("Вкажіть імʼя та телефон"))
        return RedirectResponse(f"/b/{slug}", status_code=302)

    wanted_date: date | None = None
    if desired_date:
        try:
            wanted_date = date.fromisoformat(desired_date)
        except ValueError:
            wanted_date = None

    service_pk: int | None = None
    if service_id.isascii() and service_id.isdigit() and len(service_id) <= 9:
        service = await db.get(Service, int(service_id))
        if service and service.business_id == business.id:
            service_pk = service.id

    db.add(
        WaitlistEntry(
            business_id=business.id,
            service_id=service_pk,
            customer_name=clean_name[:255],
            phone=clean_phone[:64],
            desired_date=wanted_date,
            note=note.strip()[:1000],
        )
    )
    await db.commit()
    set_flash(
        request,
        tr("Ви в листі очікування. Ми напишемо, щойно звільниться місце."),
    )
    redirect = f"/b/{slug}"
    if service_pk:
        redirect += f"?service_id={service_pk}"
    return RedirectResponse(redirect, status_code=302)
