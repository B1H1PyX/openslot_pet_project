"""Product catalog for shops and cafe menus."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Product
from app.services.plans import entitlements_for


class CatalogError(ValueError):
    pass


def parse_price(raw: str | None) -> Decimal:
    text = (raw or "0").replace(",", ".").strip()
    try:
        value = Decimal(text or "0")
    except InvalidOperation as exc:
        raise CatalogError("Невірна ціна") from exc
    if not value.is_finite():
        raise CatalogError("Невірна ціна")
    if value < 0:
        raise CatalogError("Ціна не може бути відʼємною")
    return value


def group_products_by_category(products: list[Product]) -> list[tuple[str, list[Product]]]:
    grouped: dict[str, list[Product]] = {}
    order: list[str] = []
    for product in products:
        cat = (product.category or "").strip() or "Інше"
        if cat not in grouped:
            grouped[cat] = []
            order.append(cat)
        grouped[cat].append(product)
    return [(cat, grouped[cat]) for cat in order]


def variant_label(product) -> str:
    bits = [
        (getattr(product, "color", None) or "").strip(),
        (getattr(product, "modification", None) or "").strip(),
    ]
    return " · ".join(bit for bit in bits if bit)


@dataclass
class ProductCluster:
    key: str
    name: str
    products: list

    @property
    def is_group(self) -> bool:
        return len(self.products) > 1

    @property
    def primary(self):
        return self.products[0]

    @property
    def colors(self) -> list[str]:
        seen: list[str] = []
        for product in self.products:
            color = (getattr(product, "color", None) or "").strip()
            if color and color not in seen:
                seen.append(color)
        return seen

    @property
    def modifications(self) -> list[str]:
        seen: list[str] = []
        for product in self.products:
            mod = (getattr(product, "modification", None) or "").strip()
            if mod and mod not in seen:
                seen.append(mod)
        return seen

    def variant_label(self, product) -> str:
        return variant_label(product) or product.name


def cluster_product_variants(products: list) -> list[ProductCluster]:
    clusters: dict[str, ProductCluster] = {}
    ordered: list[ProductCluster] = []
    for product in products:
        key = (
            getattr(product, "variant_group", None) or getattr(product, "group_id", None) or ""
        ).strip()
        if not key:
            ordered.append(
                ProductCluster(
                    key=f"id:{getattr(product, 'id', len(ordered))}",
                    name=product.name,
                    products=[product],
                )
            )
            continue
        existing = clusters.get(key)
        if existing:
            existing.products.append(product)
            continue
        cluster = ProductCluster(key=key, name=product.name, products=[product])
        clusters[key] = cluster
        ordered.append(cluster)
    return ordered


def group_catalog_for_display(products: list[Product]) -> list[tuple[str, list[ProductCluster]]]:
    return [
        (cat, cluster_product_variants(items))
        for cat, items in group_products_by_category(products)
    ]


async def list_products(
    db: AsyncSession, business_id: int, *, active_only: bool = False
) -> list[Product]:
    query = select(Product).where(Product.business_id == business_id)
    if active_only:
        query = query.where(Product.is_active.is_(True))
    query = query.order_by(Product.sort_order, Product.id)
    return list((await db.execute(query)).scalars())


async def product_count(db: AsyncSession, business_id: int) -> int:
    return (
        await db.execute(
            select(func.count()).select_from(Product).where(Product.business_id == business_id)
        )
    ).scalar_one()


async def assert_can_add_product(db: AsyncSession, business, extra: int = 1) -> None:
    ent = entitlements_for(business.subscription)
    count = await product_count(db, business.id)
    if count + extra > ent.max_products:
        raise CatalogError(
            f"Ліміт товарів/позицій меню для тарифу: {ent.max_products}. Оновіть план у «Підписка»."
        )
