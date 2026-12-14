"""Public Telegram Mini App storefront: /m/{slug}."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.deps import DbSession, get_current_user
from app.core.i18n import tr
from app.core.ratelimit import public_form_limiter
from app.core.templates_ctx import brand_ctx, pop_flash, set_flash, set_flash_error
from app.db.models import Business, Product, User
from app.services.addons import has_miniapp
from app.services.billing import business_can_accept_bookings
from app.services.cart import add_to_cart, get_cart, save_cart
from app.services.catalog import (
    cluster_product_variants,
    group_catalog_for_display,
    list_products,
)
from app.services.crm import order_payload, push_crm_event
from app.services.layouts import get_layout
from app.services.orders import OrderError, create_order
from app.services.plans import entitlements_for
from app.services.service_images import public_image_url
from app.services.themes import get_theme, theme_style_attr
from app.services.vertical import business_mode, catalog_noun, has_bookings, is_hospitality

router = APIRouter(tags=["miniapp"])


def _t(request: Request):
    return request.app.state.templates


async def _load_business(db: DbSession, slug: str) -> Business | None:
    return (
        await db.execute(
            select(Business)
            .where(Business.slug == slug, Business.is_active.is_(True))
            .options(selectinload(Business.subscription), selectinload(Business.bot))
        )
    ).scalar_one_or_none()


def _miniapp_allowed(business: Business) -> bool:
    return has_miniapp(business.subscription)


@router.get("/m/{slug}", response_class=HTMLResponse)
async def miniapp_home(
    slug: str,
    request: Request,
    db: DbSession,
    user: User | None = Depends(get_current_user),
    table: str = "",
):
    business = await _load_business(db, slug)
    if not business:
        return _t(request).TemplateResponse(
            request,
            "error.html",
            {
                "status_code": 404,
                "title": tr("Mini App не знайдено"),
                "message": tr("Посилання недійсне або бізнес вимкнено."),
                "user": user,
                **brand_ctx(),
                **pop_flash(request),
            },
            status_code=404,
        )

    products = await list_products(db, business.id, active_only=True)
    cart = get_cart(request, business.id)
    cart_count = sum(cart.values())
    theme = get_theme(business.theme_id)
    layout = get_layout(getattr(business, "layout_id", None))
    grouped: dict[str, list] = {}
    for product in products:
        grouped.setdefault(product.category or tr("Меню"), []).append(product)
    return _t(request).TemplateResponse(
        request,
        "miniapp.html",
        {
            "business": business,
            "user": user,
            "products": products,
            "products_by_category": grouped.items(),
            "catalog_groups": group_catalog_for_display(products),
            "catalog_clusters": cluster_product_variants(products),
            "cart": cart,
            "cart_count": cart_count,
            "table": table,
            "can_use": _miniapp_allowed(business),
            "can_book": await business_can_accept_bookings(db, business.id),
            "mode": business_mode(business),
            "catalog_noun": catalog_noun(business),
            "has_bookings": has_bookings(business),
            "is_hospitality": is_hospitality(business),
            "theme": theme,
            "layout_id": layout.id,
            "theme_style": theme_style_attr(business.theme_id),
            "show_branding": not entitlements_for(business.subscription).remove_branding,
            "public_image_url": public_image_url,
            **brand_ctx(),
            **pop_flash(request),
        },
    )


@router.post("/m/{slug}/cart")
async def miniapp_add_cart(
    slug: str,
    request: Request,
    db: DbSession,
    product_id: int = Form(...),
    qty: int = Form(1),
    table: str = Form(""),
):
    business = await _load_business(db, slug)
    if not business:
        return RedirectResponse(f"/m/{slug}", status_code=302)
    product = await db.get(Product, product_id)
    if not product or product.business_id != business.id or not product.is_active:
        set_flash_error(request, tr("Товар недоступний"))
        return RedirectResponse(f"/m/{slug}", status_code=302)
    add_to_cart(request, business.id, product.id, max(1, qty))
    set_flash(request, tr("Додано: {name}", name=product.name))
    suffix = f"?table={table}" if table else ""
    return RedirectResponse(f"/m/{slug}{suffix}", status_code=302)


@router.post("/m/{slug}/checkout")
async def miniapp_checkout(
    slug: str,
    request: Request,
    db: DbSession,
    name: str = Form(...),
    phone: str = Form(...),
    fulfillment: str = Form("pickup"),
    table: str = Form(""),
    notes: str = Form(""),
):
    client_ip = request.client.host if request.client else "unknown"
    if not public_form_limiter.hit(f"miniapp:{client_ip}"):
        set_flash_error(request, tr("Забагато замовлень. Спробуйте за кілька хвилин."))
        return RedirectResponse(f"/m/{slug}", status_code=302)
    business = await _load_business(db, slug)
    if not business:
        return RedirectResponse(f"/m/{slug}", status_code=302)
    if not _miniapp_allowed(business):
        set_flash_error(request, tr("Mini App доступний після підключення каналу в підписці."))
        return RedirectResponse(f"/m/{slug}", status_code=302)

    cart = get_cart(request, business.id)
    products = {p.id: p for p in await list_products(db, business.id, active_only=True)}
    items = []
    for key, qty in cart.items():
        product = products.get(int(key))
        if product:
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
            source="miniapp",
        )
        await db.commit()
        await db.refresh(order, attribute_names=["items"])
        await push_crm_event(business, "order.created", order_payload(order))
    except OrderError as exc:
        set_flash_error(request, str(exc))
        return RedirectResponse(f"/m/{slug}", status_code=302)

    save_cart(request, business.id, {})
    set_flash(
        request, tr("Замовлення №{id} прийнято · {total} грн", id=order.id, total=order.total)
    )
    return RedirectResponse(f"/m/{slug}", status_code=302)
