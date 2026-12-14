"""Customer orders for shops and cafe menus."""

from __future__ import annotations

import contextlib
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import (
    FulfillmentType,
    Order,
    OrderItem,
    OrderStatus,
    Product,
)
from app.services.billing import business_can_accept_bookings
from app.services.customers import (
    CustomerError,
    get_or_create_customer,
)

FULFILLMENT_LABELS = {
    FulfillmentType.pickup.value: "Самовивіз",
    FulfillmentType.delivery.value: "Доставка",
    FulfillmentType.dine_in.value: "За столиком",
}

ORDER_STATUS_LABELS = {
    OrderStatus.new.value: "Нове",
    OrderStatus.confirmed.value: "Підтверджено",
    OrderStatus.preparing.value: "Готується",
    OrderStatus.ready.value: "Готове",
    OrderStatus.completed.value: "Виконано",
    OrderStatus.cancelled.value: "Скасовано",
}

ORDER_STATUS_CHOICES = tuple(ORDER_STATUS_LABELS.items())


class OrderError(CustomerError):
    pass


async def create_order(
    db: AsyncSession,
    *,
    business,
    items: list[tuple[Product, int]],
    customer_name: str,
    customer_phone: str,
    fulfillment: str = FulfillmentType.pickup.value,
    table_label: str = "",
    notes: str = "",
    telegram_id: int | None = None,
    source: str = "web",
    customer_email: str = "",
) -> Order:
    if not await business_can_accept_bookings(db, business.id):
        raise OrderError("Прийом замовлень тимчасово недоступний (підписка)")
    if not items:
        raise OrderError("Кошик порожній")

    allowed = {f.value for f in FulfillmentType}
    if fulfillment not in allowed:
        fulfillment = FulfillmentType.pickup.value

    customer = await get_or_create_customer(
        db,
        business_id=business.id,
        name=customer_name,
        phone=customer_phone,
        telegram_id=telegram_id,
        source=source,
        email=customer_email,
    )

    order = Order(
        business_id=business.id,
        customer_id=customer.id,
        status=OrderStatus.new,
        fulfillment=fulfillment,
        table_label=(table_label or "").strip()[:64],
        notes=(notes or "").strip()[:1000],
        source=source,
        telegram_id=telegram_id,
        total=Decimal("0"),
    )
    db.add(order)
    await db.flush()

    total = Decimal("0")
    for product, qty in items:
        if product.business_id != business.id or not product.is_active:
            raise OrderError("Товар недоступний")
        qty = max(1, int(qty))
        if product.track_stock:
            # Conditional UPDATE: two concurrent orders cannot both take the last item.
            taken = await db.execute(
                update(Product)
                .where(Product.id == product.id, Product.stock >= qty)
                .values(stock=Product.stock - qty)
                .execution_options(synchronize_session=False)
            )
            if taken.rowcount != 1:
                raise OrderError(f"Недостатньо «{product.name}» на складі")
            await db.refresh(product, attribute_names=["stock"])
        line = (product.price or Decimal("0")) * qty
        db.add(
            OrderItem(
                order_id=order.id,
                product_id=product.id,
                name=product.name,
                qty=qty,
                unit_price=product.price or Decimal("0"),
            )
        )
        total += line
    order.total = total
    await db.flush()
    await db.refresh(order, attribute_names=["items", "customer"])
    await notify_owner_new_order(db, business, order)
    return order


async def notify_owner_new_order(db: AsyncSession, business, order: Order) -> None:
    from app.db.models import Bot
    from app.services.telegram_notify import send_telegram_message

    owner_id = getattr(business, "owner_telegram_id", None)
    if not owner_id:
        return
    bot = (
        await db.execute(select(Bot).where(Bot.business_id == business.id, Bot.is_active.is_(True)))
    ).scalar_one_or_none()
    token = bot.token if bot and bot.token else ""
    if not token:
        return
    bits = [f"Нове замовлення №{order.id} · {order.total} грн"]
    for item in order.items:
        bits.append(f"— {item.name} ×{item.qty}")
    if order.customer:
        bits.append(f"{order.customer.name} {order.customer.phone}")
    await send_telegram_message(token, int(owner_id), "\n".join(bits))


async def list_orders(
    db: AsyncSession,
    business_id: int,
    *,
    limit: int = 200,
    status: str | None = None,
) -> list[Order]:
    query = select(Order).where(Order.business_id == business_id)
    if status:
        with contextlib.suppress(ValueError):
            query = query.where(Order.status == OrderStatus(status))
    return list(
        (
            await db.execute(
                query.options(
                    selectinload(Order.customer),
                    selectinload(Order.items),
                )
                .order_by(Order.id.desc())
                .limit(limit)
            )
        ).scalars()
    )


async def count_orders(db: AsyncSession, business_id: int, *, status: str | None = None) -> int:
    from sqlalchemy import func

    query = select(func.count()).select_from(Order).where(Order.business_id == business_id)
    if status:
        with contextlib.suppress(ValueError):
            query = query.where(Order.status == OrderStatus(status))
    return (await db.execute(query)).scalar_one()


async def change_order_status(db: AsyncSession, order: Order, new_status: OrderStatus) -> None:
    """Move an order along; cancelling returns tracked stock, and cancelled is final."""
    if order.status == new_status:
        return
    if order.status == OrderStatus.cancelled:
        raise OrderError("Скасоване замовлення не можна відновити")
    if new_status == OrderStatus.cancelled:
        items = (
            (await db.execute(select(OrderItem).where(OrderItem.order_id == order.id)))
            .scalars()
            .all()
        )
        for item in items:
            if item.product_id is None:
                continue
            await db.execute(
                update(Product)
                .where(Product.id == item.product_id, Product.track_stock.is_(True))
                .values(stock=Product.stock + item.qty)
                .execution_options(synchronize_session=False)
            )
    order.status = new_status
