"""Import a product catalog from XML (OpenSlot, YML, CommerceML)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from xml.etree.ElementTree import Element

import defusedxml.ElementTree as ET  # untrusted uploads: no entity expansion / XXE
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Product
from app.services.catalog import CatalogError, assert_can_add_product, parse_price

MAX_XML_BYTES = 2 * 1024 * 1024

_ENTITY_RE = re.compile(r"<!ENTITY\b", re.IGNORECASE)
_DOCTYPE_START_RE = re.compile(r"<!DOCTYPE\b", re.IGNORECASE)
SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<catalog>
  <product>
    <name>Футболка oversize</name>
    <price>890</price>
    <category>Одяг</category>
    <description>Бавовна, унісекс</description>
    <sku>T-01</sku>
    <stock>12</stock>
  </product>
  <product>
    <name>Кепка</name>
    <price>350</price>
    <category>Аксесуари</category>
    <sku>CAP-1</sku>
    <stock>8</stock>
  </product>
</catalog>
"""


@dataclass
class ParsedProduct:
    name: str
    price: Decimal
    category: str = ""
    description: str = ""
    sku: str = ""
    stock: int = 0
    track_stock: bool = False
    is_active: bool = True
    group_id: str = ""
    color: str = ""
    modification: str = ""
    image_url: str = ""


def parse_products_xml(raw: str | bytes) -> list[ParsedProduct]:
    text = _decode(raw)
    if len(text.encode("utf-8")) > MAX_XML_BYTES:
        raise CatalogError("XML-файл завеликий (ліміт 2 МБ)")
    text = _sanitize_xml_markup(text)
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise CatalogError("Невалідний XML") from exc

    rows = _parse_root(root)
    rows = [row for row in rows if row.name]
    if not rows:
        raise CatalogError("У файлі немає товарів")
    return rows


def _sanitize_xml_markup(text: str) -> str:
    """Keep XXE out while allowing harmless DOCTYPE from 1C / YML exporters."""
    if _ENTITY_RE.search(text):
        raise CatalogError("XML із ENTITY не приймається")
    return _strip_doctype(text)


def _strip_doctype(text: str) -> str:
    match = _DOCTYPE_START_RE.search(text)
    if not match:
        return text
    start = match.start()
    i = match.end()
    depth = 0
    quote: str | None = None
    while i < len(text):
        ch = text[i]
        if quote is not None:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth = max(0, depth - 1)
        elif ch == ">" and depth == 0:
            return text[:start] + text[i + 1 :]
        i += 1
    raise CatalogError("Невалідний XML (DOCTYPE)")


async def import_parsed_products(
    db: AsyncSession,
    business,
    rows: list[ParsedProduct],
    *,
    update_by_sku: bool = True,
) -> tuple[int, int]:
    existing = list(
        (await db.execute(select(Product).where(Product.business_id == business.id))).scalars()
    )
    by_sku = {p.sku: p for p in existing if (p.sku or "").strip()}
    new_count = 0
    for row in rows:
        sku = (row.sku or "").strip()
        if update_by_sku and sku and sku in by_sku:
            continue
        new_count += 1
    if new_count:
        await assert_can_add_product(db, business, extra=new_count)

    created = 0
    updated = 0
    next_sort = (max((p.sort_order for p in existing), default=0) + 1) if existing else 0
    for row in rows:
        sku = (row.sku or "").strip()[:64]
        target = by_sku.get(sku) if update_by_sku and sku else None
        if target is None:
            product = Product(
                business_id=business.id,
                name=row.name[:255],
                price=row.price,
                category=row.category[:128],
                description=row.description[:2000],
                sku=sku,
                stock=row.stock,
                track_stock=row.track_stock,
                is_active=row.is_active,
                sort_order=next_sort,
                variant_group=(row.group_id or "")[:64],
                color=(row.color or "")[:64],
                modification=(row.modification or "")[:128],
                image_path=(row.image_url or "")[:512],
            )
            db.add(product)
            if sku:
                by_sku[sku] = product
            next_sort += 1
            created += 1
        else:
            target.name = row.name[:255]
            target.price = row.price
            if row.category:
                target.category = row.category[:128]
            if row.description:
                target.description = row.description[:2000]
            target.stock = row.stock
            target.track_stock = row.track_stock or target.track_stock
            target.is_active = row.is_active
            if row.group_id:
                target.variant_group = row.group_id[:64]
            if row.color:
                target.color = row.color[:64]
            if row.modification:
                target.modification = row.modification[:128]
            if row.image_url and not (target.image_path or "").startswith("uploads/"):
                target.image_path = row.image_url[:512]
            updated += 1
    await db.flush()
    return created, updated


def _decode(raw: str | bytes) -> str:
    if isinstance(raw, str):
        return raw.strip()
    if not raw:
        raise CatalogError("Порожній XML-файл")
    if len(raw) > MAX_XML_BYTES:
        raise CatalogError("XML-файл завеликий (ліміт 2 МБ)")
    for encoding in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            return raw.decode(encoding).strip()
        except UnicodeDecodeError:
            continue
    raise CatalogError("Не вдалося прочитати кодування XML")


def _local(tag: str | None) -> str:
    if not tag:
        return ""
    if "}" in tag:
        tag = tag.rsplit("}", 1)[-1]
    return tag.lower()


def _text(el: Element | None) -> str:
    if el is None or el.text is None:
        return ""
    return el.text.strip()


def _child(el: Element, *names: str) -> Element | None:
    wanted = {n.lower() for n in names}
    for child in list(el):
        if _local(child.tag) in wanted:
            return child
    return None


def _child_text(el: Element, *names: str) -> str:
    return _text(_child(el, *names))


def _parse_root(root: Element) -> list[ParsedProduct]:
    local = _local(root.tag)
    if local in {"yml_catalog", "shop"} or _find_first(root, "offers"):
        return _parse_yml(root)
    if local in {"коммерческаяинформация", "каталог"} or _find_first(root, "товар", "предложение"):
        return _parse_commerceml(root)
    items = [
        child
        for child in root.iter()
        if _local(child.tag) in {"product", "item", "offer", "товар", "entry"} and child is not root
    ]
    if _local(root.tag) in {"product", "item", "offer", "товар", "entry"}:
        items = [root] + items
    return [_from_generic(el) for el in items]


def _find_first(root: Element, *names: str) -> Element | None:
    wanted = {n.lower() for n in names}
    for el in root.iter():
        if _local(el.tag) in wanted:
            return el
    return None


def _from_generic(el: Element) -> ParsedProduct:
    name = (
        _child_text(el, "name", "title", "наименование", "назв", "product_type")
        or (el.attrib.get("name") or el.attrib.get("title") or "").strip()
    )
    price_raw = (
        _child_text(el, "price", "цена", "ценазаединицу", "g:price")
        or el.attrib.get("price")
        or "0"
    )
    if " " in price_raw:
        price_raw = price_raw.split()[0]
    sku = (
        _child_text(el, "sku", "vendorcode", "vendor_code", "артикул", "code", "id")
        or (el.attrib.get("sku") or el.attrib.get("id") or "").strip()
    )
    category = (
        _child_text(el, "category", "категория", "группа")
        or (el.attrib.get("category") or "").strip()
    )
    description = _child_text(el, "description", "описание", "desc")
    stock_raw = (
        _child_text(el, "stock", "quantity", "count", "количество", "остаток")
        or el.attrib.get("stock")
        or ""
    )
    stock = _parse_stock(stock_raw)
    available = _child_text(el, "available", "available") or el.attrib.get("available") or "true"
    row = ParsedProduct(
        name=name.strip()[:255],
        price=parse_price(price_raw),
        category=category[:128],
        description=description[:2000],
        sku=sku[:64],
        stock=stock,
        track_stock=stock_raw != "",
        is_active=_is_available(available),
    )
    _apply_variant_fields(row, el)
    return row


def _parse_yml(root: Element) -> list[ParsedProduct]:
    categories: dict[str, str] = {}
    for cat in root.iter():
        if _local(cat.tag) != "category":
            continue
        cat_id = (cat.attrib.get("id") or "").strip()
        if cat_id:
            categories[cat_id] = _text(cat) or cat_id
    rows: list[ParsedProduct] = []
    for offer in root.iter():
        if _local(offer.tag) != "offer":
            continue
        row = _from_generic(offer)
        cat_id = _child_text(offer, "categoryid", "category_id") or offer.attrib.get(
            "categoryId", ""
        )
        if cat_id and categories.get(cat_id):
            row.category = categories[cat_id][:128]
        if not row.sku:
            row.sku = (offer.attrib.get("id") or "")[:64]
        vendor = _child_text(offer, "vendorcode", "vendor_code")
        if vendor:
            row.sku = vendor[:64]
        _apply_variant_fields(row, offer)
        if not row.group_id:
            row.group_id = (offer.attrib.get("group_id") or offer.attrib.get("groupId") or "")[:64]
        rows.append(row)
    return rows


def _parse_commerceml(root: Element) -> list[ParsedProduct]:
    groups: dict[str, str] = {}
    for group in root.iter():
        if _local(group.tag) != "группа":
            continue
        gid = _child_text(group, "ид")
        gname = _child_text(group, "наименование")
        if gid and gname:
            groups[gid] = gname

    parents: dict[str, Element] = {}
    for el in root.iter():
        if _local(el.tag) != "товар":
            continue
        pid = _child_text(el, "ид")
        if pid:
            parents[pid] = el
            parents[pid.split("#", 1)[0]] = el

    offers = [el for el in root.iter() if _local(el.tag) == "предложение"]
    variant_parents = {
        _child_text(offer, "ид").split("#", 1)[0]
        for offer in offers
        if "#" in _child_text(offer, "ид")
    }

    rows: list[ParsedProduct] = []
    if variant_parents:
        for offer in offers:
            oid = _child_text(offer, "ид")
            parent_id = oid.split("#", 1)[0] if oid else ""
            parent = parents.get(oid) or parents.get(parent_id)
            source = parent if parent is not None else offer
            rows.append(_commerceml_row(source, offer, groups, parent_id if "#" in oid else ""))
        for pid, el in parents.items():
            if "#" in pid or pid in variant_parents:
                continue
            if any(r.sku == _child_text(el, "артикул", "sku") for r in rows):
                continue
            offer = next(
                (item for item in offers if _child_text(item, "ид").split("#", 1)[0] == pid),
                None,
            )
            rows.append(_commerceml_row(el, offer, groups, ""))
        return [row for row in rows if row.name]

    offer_by_id: dict[str, Element] = {}
    for offer in offers:
        oid = _child_text(offer, "ид")
        if oid:
            offer_by_id[oid.split("#", 1)[0]] = offer
            offer_by_id[oid] = offer

    products = [el for el in root.iter() if _local(el.tag) == "товар"]
    if not products:
        products = offers

    for el in products:
        pid = _child_text(el, "ид")
        offer = offer_by_id.get(pid) if pid else None
        if offer is None and pid:
            offer = offer_by_id.get(pid.split("#", 1)[0])
        rows.append(_commerceml_row(el, offer, groups, ""))
    return rows


def _commerceml_row(
    el: Element,
    offer: Element | None,
    groups: dict[str, str],
    group_id: str,
) -> ParsedProduct:
    name = _child_text(el, "наименование", "name") or (
        _child_text(offer, "наименование", "name") if offer is not None else ""
    )
    sku = (
        (_child_text(offer, "артикул", "sku") if offer is not None else "")
        or _child_text(el, "артикул", "sku")
        or _child_text(el, "ид")
    )
    description = _child_text(el, "описание", "description")
    price_el = None
    stock_raw = _child_text(el, "количество", "stock")
    if offer is not None:
        price_el = _find_first(offer, "ценазаединицу")
        stock_raw = stock_raw or _child_text(offer, "количество")
        sku = _child_text(offer, "артикул", "sku") or sku
    elif _find_first(el, "ценазаединицу") is not None:
        price_el = _find_first(el, "ценазаединицу")
    cat_id = ""
    groups_el = _child(el, "группы")
    if groups_el is not None:
        cat_id = _child_text(groups_el, "ид")
    params = {}
    params.update(_commerceml_chars(el))
    if offer is not None:
        params.update(_commerceml_chars(offer))
    color, modification = _split_variant_fields(params)
    return ParsedProduct(
        name=(name or "").strip()[:255],
        price=parse_price(_text(price_el) or "0"),
        category=groups.get(cat_id, "")[:128],
        description=(description or "")[:2000],
        sku=(sku or "")[:64],
        stock=_parse_stock(stock_raw),
        track_stock=bool(stock_raw),
        is_active=True,
        group_id=(group_id or "")[:64],
        color=color,
        modification=modification,
    )


def _commerceml_chars(el: Element) -> dict[str, str]:
    params: dict[str, str] = {}
    for node in el.iter():
        if _local(node.tag) != "характеристикатовара":
            continue
        name = _child_text(node, "наименование", "name")
        value = _child_text(node, "значение", "value")
        if name and value:
            params[name] = value
    return params


_COLOR_PARAM_NAMES = {
    "колір",
    "цвет",
    "color",
    "colour",
    "окрас",
}
_MOD_PARAM_NAMES = {
    "модифікація",
    "модификация",
    "modification",
    "variant",
    "розмір",
    "размер",
    "size",
    "смак",
    "вкус",
    "flavor",
    "flavour",
    "об'єм",
    "обʼєм",
    "объем",
    "volume",
}


def _norm_param_name(name: str) -> str:
    return (name or "").strip().lower().replace("ё", "е")


def _split_variant_fields(
    params: dict[str, str], *, color: str = "", modification: str = ""
) -> tuple[str, str]:
    extras: list[str] = []
    for name, value in params.items():
        key = _norm_param_name(name)
        text = (value or "").strip()
        if not text:
            continue
        if key in _COLOR_PARAM_NAMES and not color:
            color = text
        elif key in _MOD_PARAM_NAMES:
            extras.append(text)
    if not modification:
        modification = " · ".join(dict.fromkeys(extras))
    return color[:64], modification[:128]


def _collect_params(el: Element) -> dict[str, str]:
    params: dict[str, str] = {}
    for child in list(el):
        local = _local(child.tag)
        if local == "param":
            name = (child.attrib.get("name") or child.attrib.get("Наименование") or "").strip()
            value = _text(child) or (child.attrib.get("value") or "").strip()
            if name and value:
                params[name] = value
    return params


def _apply_variant_fields(row: ParsedProduct, el: Element) -> None:
    group = (
        el.attrib.get("group_id")
        or el.attrib.get("groupId")
        or _child_text(el, "group_id", "groupid", "group", "variant_group")
    )
    color = _child_text(el, "color", "колір", "цвет")
    modification = _child_text(
        el,
        "modification",
        "модификация",
        "модифікація",
        "size",
        "розмір",
        "размер",
    )
    color, modification = _split_variant_fields(
        _collect_params(el), color=color, modification=modification
    )
    if group:
        row.group_id = group[:64]
    if color:
        row.color = color[:64]
    if modification:
        row.modification = modification[:128]
    picture = _first_picture(el)
    if picture:
        row.image_url = picture[:512]


def _first_picture(el: Element) -> str:
    for child in list(el):
        local = _local(child.tag)
        if local in {"picture", "image", "img", "g:image"}:
            url = _text(child) or (child.attrib.get("url") or "").strip()
            if url.startswith("http://") or url.startswith("https://"):
                return url
    attr = (el.attrib.get("picture") or el.attrib.get("image") or "").strip()
    if attr.startswith("http://") or attr.startswith("https://"):
        return attr
    return ""


def _parse_stock(raw: str) -> int:
    text = (raw or "").replace(",", ".").strip()
    if not text:
        return 0
    try:
        return max(0, int(Decimal(text)))
    except Exception:
        return 0


def _is_available(raw: str) -> bool:
    value = (raw or "true").strip().lower()
    return value not in {"false", "0", "no", "n", "off"}
