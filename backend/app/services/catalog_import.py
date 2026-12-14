"""Parse product catalogs from XML, CSV, TSV, JSON, XLSX, RSS and remote URLs."""

from __future__ import annotations

import csv
import io
import ipaddress
import json
import zipfile
from decimal import Decimal
from urllib.parse import urlparse
from xml.etree.ElementTree import Element

import defusedxml.ElementTree as ET  # untrusted uploads: no entity expansion / XXE

from app.services.catalog import CatalogError, parse_price
from app.services.net_guard import UnsafeURLError, blocked_ip, safe_request
from app.services.xml_catalog import (  # noqa: F401 - re-exported for callers
    MAX_XML_BYTES,
    SAMPLE_XML,
    ParsedProduct,
    import_parsed_products,
    parse_products_xml,
)

MAX_IMPORT_BYTES = MAX_XML_BYTES

SAMPLE_CSV = (
    "name,price,category,sku,stock,description\n"
    "Футболка oversize,890,Одяг,T-01,12,Бавовна унісекс\n"
    "Кепка,350,Аксесуари,CAP-1,8,\n"
)

SAMPLE_JSON = """[
  {
    "name": "Футболка oversize",
    "price": 890,
    "category": "Одяг",
    "sku": "T-01",
    "stock": 12,
    "description": "Бавовна унісекс"
  },
  {
    "name": "Кепка",
    "price": 350,
    "category": "Аксесуари",
    "sku": "CAP-1",
    "stock": 8
  }
]
"""

_NAME_KEYS = {
    "name",
    "title",
    "product",
    "item",
    "товар",
    "назва",
    "название",
    "найменування",
    "наименование",
}
_PRICE_KEYS = {"price", "cost", "ціна", "цена", "amount", "g:price"}
_SKU_KEYS = {
    "sku",
    "id",
    "code",
    "артикул",
    "vendorcode",
    "vendor_code",
    "offer_id",
    "g:id",
}
_CAT_KEYS = {"category", "категорія", "категория", "group", "группа", "g:product_type"}
_DESC_KEYS = {"description", "desc", "опис", "описание", "g:description"}
_STOCK_KEYS = {"stock", "qty", "quantity", "count", "залишок", "остаток", "количество"}
_ACTIVE_KEYS = {"available", "active", "is_active", "в наявності"}
_GROUP_KEYS = {
    "group_id",
    "groupid",
    "variant_group",
    "група id",
    "group id",
}
_COLOR_KEYS = {"color", "colour", "колір", "цвет"}
_MOD_KEYS = {
    "modification",
    "mod",
    "модифікація",
    "модификация",
    "size",
    "розмір",
    "размер",
}
_IMAGE_KEYS = {
    "image",
    "picture",
    "image_url",
    "image url",
    "фото",
    "картинка",
    "g:image",
}


def parse_catalog_bytes(raw: bytes | str, filename: str = "") -> list[ParsedProduct]:
    data = raw.encode("utf-8") if isinstance(raw, str) else raw
    if not data:
        raise CatalogError("Порожній файл")
    if len(data) > MAX_IMPORT_BYTES:
        raise CatalogError("Файл завеликий (ліміт 2 МБ)")
    name = (filename or "").lower().split("?", 1)[0]
    if name.endswith((".xlsx", ".xls")):
        return _parse_xlsx(data)
    if name.endswith((".csv", ".tsv", ".txt")):
        return _parse_table(data, filename=name)
    if name.endswith(".json"):
        return _parse_json(data)
    if name.endswith((".xml", ".yml", ".rss")):
        return parse_products_xml(data)
    sniff = _decode(data).lstrip()
    if sniff.startswith(("{", "[")):
        return _parse_json(data)
    if sniff.startswith("<"):
        return parse_products_xml(data)
    return _parse_table(data, filename=name)


def validate_import_url(url: str) -> str:
    text = (url or "").strip()
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"}:
        raise CatalogError("Посилання має починатися з http:// або https://")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise CatalogError("У посиланні немає хоста")
    if host in {"localhost", "127.0.0.1", "0.0.0.0", "::1", "[::1]"}:  # noqa: S104  # nosec B104
        raise CatalogError("Локальні адреси для імпорту заборонені")
    if host.endswith(".local") or host.endswith(".internal") or host.endswith(".localhost"):
        raise CatalogError("Внутрішні домени для імпорту заборонені")
    if host == "169.254.169.254" or host.endswith(".metadata.google.internal"):
        raise CatalogError("Службові адреси заборонені")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and blocked_ip(ip):
        raise CatalogError("Приватні IP для імпорту заборонені")
    return text


async def fetch_catalog_url(url: str) -> tuple[bytes, str]:
    validate_import_url(url)
    try:
        response, data = await safe_request(
            "GET",
            url,
            max_bytes=MAX_IMPORT_BYTES,
            timeout=12.0,
            headers={"User-Agent": "OpenSlot-Catalog/1"},
        )
        response.raise_for_status()
    except UnsafeURLError as exc:
        raise CatalogError(f"Посилання відхилено: {exc}") from exc
    except Exception as exc:
        raise CatalogError("Не вдалося завантажити каталог за посиланням") from exc
    safe = url.strip()
    filename = urlparse(safe).path.rsplit("/", 1)[-1]
    ctype = (response.headers.get("content-type") or "").split(";", 1)[0]
    if "json" in ctype:
        filename = filename or "catalog.json"
    elif "csv" in ctype:
        filename = filename or "catalog.csv"
    elif "spreadsheet" in ctype or "excel" in ctype:
        filename = filename or "catalog.xlsx"
    elif "xml" in ctype or "rss" in ctype:
        filename = filename or "catalog.xml"
    return data, filename


def export_products_csv(products) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "name",
            "price",
            "category",
            "sku",
            "stock",
            "description",
            "active",
            "group_id",
            "color",
            "modification",
        ]
    )
    for product in products:
        writer.writerow(
            [
                product.name,
                str(product.price),
                product.category,
                product.sku,
                product.stock,
                product.description,
                "1" if product.is_active else "0",
                getattr(product, "variant_group", "") or "",
                getattr(product, "color", "") or "",
                getattr(product, "modification", "") or "",
            ]
        )
    return buf.getvalue()


def export_products_xml(products) -> str:
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<catalog>"]
    for product in products:
        avail = "true" if product.is_active else "false"
        lines.append("  <product>")
        lines.append(f"    <name>{_xml_escape(product.name)}</name>")
        lines.append(f"    <price>{product.price}</price>")
        if product.category:
            lines.append(f"    <category>{_xml_escape(product.category)}</category>")
        if product.description:
            lines.append(f"    <description>{_xml_escape(product.description)}</description>")
        if product.sku:
            lines.append(f"    <sku>{_xml_escape(product.sku)}</sku>")
        if getattr(product, "variant_group", ""):
            lines.append(f"    <group_id>{_xml_escape(product.variant_group)}</group_id>")
        if getattr(product, "color", ""):
            lines.append(f"    <color>{_xml_escape(product.color)}</color>")
        if getattr(product, "modification", ""):
            lines.append(f"    <modification>{_xml_escape(product.modification)}</modification>")
        if product.stock:
            lines.append(f"    <stock>{product.stock}</stock>")
        lines.append(f"    <available>{avail}</available>")
        lines.append("  </product>")
    lines.append("</catalog>")
    lines.append("")
    return "\n".join(lines)


def export_products_json(products) -> str:
    rows = [
        {
            "name": product.name,
            "price": float(product.price),
            "category": product.category,
            "sku": product.sku,
            "stock": product.stock,
            "description": product.description,
            "active": product.is_active,
            "group_id": getattr(product, "variant_group", "") or "",
            "color": getattr(product, "color", "") or "",
            "modification": getattr(product, "modification", "") or "",
        }
        for product in products
    ]
    return json.dumps(rows, ensure_ascii=False, indent=2)


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise CatalogError("Не вдалося прочитати кодування файлу")


def _parse_json(raw: bytes) -> list[ParsedProduct]:
    try:
        data = json.loads(_decode(raw))
    except json.JSONDecodeError as exc:
        raise CatalogError("Невалідний JSON") from exc
    items: list = []
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        for key in ("products", "items", "offers", "goods", "data", "каталог", "товары"):
            val = data.get(key)
            if isinstance(val, list):
                items = val
                break
        if not items and ("name" in data or "title" in data or "назва" in data):
            items = [data]
    rows = [_from_mapping(item) for item in items if isinstance(item, dict)]
    rows = [row for row in rows if row.name]
    if not rows:
        raise CatalogError("У JSON немає товарів")
    return rows


def _parse_table(raw: bytes, filename: str = "") -> list[ParsedProduct]:
    text = _decode(raw)
    sample = text[:2048]
    delimiter = ","
    if filename.endswith(".tsv"):
        delimiter = "\t"
    elif sample.count(";") > sample.count(",") and sample.count(";") > sample.count("\t"):
        delimiter = ";"
    elif sample.count("\t") > sample.count(","):
        delimiter = "\t"
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        raise CatalogError("У таблиці немає заголовків колонок")
    rows = [_from_mapping(dict(row)) for row in reader]
    rows = [row for row in rows if row.name]
    if not rows:
        raise CatalogError("У таблиці немає товарів")
    return rows


MAX_XLSX_UNPACKED_BYTES = 20 * 1024 * 1024


def _parse_xlsx(raw: bytes) -> list[ParsedProduct]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise CatalogError("Невалідний Excel-файл") from exc
    # A few KB of zip can inflate to gigabytes: check declared sizes before reading.
    if sum(info.file_size for info in archive.infolist()) > MAX_XLSX_UNPACKED_BYTES:
        raise CatalogError("Excel-файл завеликий після розпакування")
    try:
        return _parse_xlsx_archive(archive)
    except CatalogError:
        raise
    except Exception as exc:
        raise CatalogError("Не вдалося прочитати Excel-файл") from exc


def _parse_xlsx_archive(archive: zipfile.ZipFile) -> list[ParsedProduct]:
    strings = _xlsx_shared_strings(archive)
    sheet_name = _xlsx_first_sheet(archive)
    try:
        sheet_xml = archive.read(sheet_name)
    except KeyError as exc:
        raise CatalogError("У Excel немає аркуша з товарами") from exc
    root = ET.fromstring(sheet_xml)
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    grid: dict[tuple[int, int], str] = {}
    for row in root.findall(".//m:row", ns) or root.findall(
        ".//{http://schemas.openxmlformats.org/spreadsheetml/2006/main}row"
    ):
        row_idx = int(row.attrib.get("r") or "0")
        for cell in list(row):
            if not cell.tag.endswith("c"):
                continue
            ref = cell.attrib.get("r") or ""
            col_idx = _xlsx_col_index(ref)
            if row_idx <= 0:
                row_idx = 1
            grid[(row_idx, col_idx)] = _xlsx_cell_value(cell, strings)
    if not grid:
        # fallback without namespace
        for row in root.iter():
            if not row.tag.endswith("row"):
                continue
            row_idx = int(row.attrib.get("r") or "0")
            for cell in list(row):
                if not cell.tag.endswith("c"):
                    continue
                ref = cell.attrib.get("r") or ""
                col_idx = _xlsx_col_index(ref)
                grid[(row_idx, col_idx)] = _xlsx_cell_value(cell, strings)
    if not grid:
        raise CatalogError("У Excel немає товарів")
    max_row = max(r for r, _ in grid)
    max_col = max(c for _, c in grid)
    headers = {c: grid.get((1, c), "").strip() for c in range(1, max_col + 1)}
    rows: list[ParsedProduct] = []
    for r in range(2, max_row + 1):
        mapping = {headers[c]: grid.get((r, c), "") for c in headers if headers[c]}
        parsed = _from_mapping(mapping)
        if parsed.name:
            rows.append(parsed)
    if not rows:
        raise CatalogError("У Excel немає товарів")
    return rows


def _xlsx_shared_strings(archive: zipfile.ZipFile) -> list[str]:
    names = {n.lower(): n for n in archive.namelist()}
    path = names.get("xl/sharedstrings.xml")
    if not path:
        return []
    root = ET.fromstring(archive.read(path))
    out: list[str] = []
    for si in root.iter():
        if not si.tag.endswith("si"):
            continue
        parts = [el.text or "" for el in si.iter() if el.tag.endswith("t")]
        out.append("".join(parts))
    return out


def _xlsx_first_sheet(archive: zipfile.ZipFile) -> str:
    for name in archive.namelist():
        lower = name.lower()
        if lower.startswith("xl/worksheets/sheet") and lower.endswith(".xml"):
            return name
    raise CatalogError("У Excel немає аркуша з товарами")


def _xlsx_col_index(ref: str) -> int:
    letters = "".join(ch for ch in ref if ch.isalpha())
    n = 0
    for ch in letters.upper():
        n = n * 26 + (ord(ch) - 64)
    return n or 1


def _xlsx_cell_value(cell: Element, strings: list[str]) -> str:
    kind = cell.attrib.get("t", "")
    if kind == "inlineStr":
        parts = [el.text or "" for el in cell.iter() if el.tag.endswith("t")]
        return "".join(parts).strip()
    value = ""
    for el in list(cell):
        if el.tag.endswith("v") and el.text:
            value = el.text
            break
    if kind == "s":
        try:
            return strings[int(value)]
        except (ValueError, IndexError):
            return value
    return (value or "").strip()


def _from_mapping(data: dict) -> ParsedProduct:
    norm = {_norm_key(k): ("" if v is None else str(v).strip()) for k, v in data.items()}
    name = _pick(norm, _NAME_KEYS)
    price_raw = _pick(norm, _PRICE_KEYS) or "0"
    price_raw = price_raw.replace("UAH", "").replace("грн", "").replace("₴", "").strip()
    sku = _pick(norm, _SKU_KEYS)
    category = _pick(norm, _CAT_KEYS)
    description = _pick(norm, _DESC_KEYS)
    stock_raw = _pick(norm, _STOCK_KEYS)
    available = _pick(norm, _ACTIVE_KEYS) or "true"
    stock = 0
    if stock_raw:
        try:
            stock = max(0, int(Decimal(stock_raw.replace(",", "."))))
        except Exception:
            stock = 0
    image = _pick(norm, _IMAGE_KEYS)[:512]
    if image and not (image.startswith("http://") or image.startswith("https://")):
        image = ""
    return ParsedProduct(
        name=name[:255],
        price=parse_price(price_raw or "0"),
        category=category[:128],
        description=description[:2000],
        sku=sku[:64],
        stock=stock,
        track_stock=bool(stock_raw),
        is_active=_is_available(available),
        group_id=_pick(norm, _GROUP_KEYS)[:64],
        color=_pick(norm, _COLOR_KEYS)[:64],
        modification=_pick(norm, _MOD_KEYS)[:128],
        image_url=image,
    )


def _norm_key(key: object) -> str:
    text = str(key or "").strip().lower().replace("\ufeff", "")
    return " ".join(text.replace("_", " ").split())


def _pick(norm: dict[str, str], keys: set[str]) -> str:
    for key in keys:
        if key in norm and norm[key]:
            return norm[key]
    return ""


def _is_available(raw: str) -> bool:
    value = (raw or "true").strip().lower()
    return value not in {"false", "0", "no", "n", "off", "ні", "нет"}


def _xml_escape(text: str) -> str:
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
