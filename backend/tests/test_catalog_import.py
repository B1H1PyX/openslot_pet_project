"""CSV / JSON / Excel / RSS catalog import and URL safety."""

from __future__ import annotations

import io
import zipfile
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.db.models import Product
from app.services.catalog import CatalogError
from app.services.catalog_import import (
    parse_catalog_bytes,
    validate_import_url,
)
from app.services.xml_catalog import parse_products_xml
from tests.test_expansion import shop_env  # noqa: F401

CSV_UA = "назва;ціна;категорія;артикул;залишок\nСироватка;690;Догляд;CM-01;4\n"

JSON_WRAP = (
    """{"products": [{"name": "Кепка", "price": 350, "sku": "CAP-1", "category": "Аксесуари"}]}"""
)

GOOGLE_RSS = """<?xml version="1.0"?>
<rss version="2.0" xmlns:g="http://base.google.com/ns/1.0">
  <channel>
    <item>
      <title>Футболка RSS</title>
      <g:price>890 UAH</g:price>
      <g:id>RSS-1</g:id>
      <g:product_type>Одяг</g:product_type>
    </item>
  </channel>
</rss>
"""


def _xlsx_bytes() -> bytes:
    rows_xml = []
    data = [
        ("name", "price", "sku"),
        ("Джинси XLSX", "1490", "JNS-X"),
    ]
    for r, row in enumerate(data, start=1):
        cells = []
        for c, value in enumerate(row, start=1):
            ref = f"{chr(64 + c)}{r}"
            if r == 1 or c != 2:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{value}</t></is></c>')
            else:
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
        rows_xml.append(f'<row r="{r}">{"".join(cells)}</row>')
    sheet = (
        '<?xml version="1.0"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(rows_xml)}</sheetData></worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def test_parse_semicolon_csv():
    rows = parse_catalog_bytes(CSV_UA.encode("utf-8"), "price.csv")
    assert len(rows) == 1
    assert rows[0].name == "Сироватка"
    assert rows[0].price == Decimal("690")
    assert rows[0].sku == "CM-01"
    assert rows[0].category == "Догляд"


def test_parse_csv_group_color_modification():
    raw = "name,price,sku,group_id,color,modification\nФутболка,890,T-BLK-M,tee-1,Чорний,M\n"
    rows = parse_catalog_bytes(raw.encode("utf-8"), "variants.csv")
    assert rows[0].group_id == "tee-1"
    assert rows[0].color == "Чорний"
    assert rows[0].modification == "M"


def test_parse_json_products_wrapper():
    rows = parse_catalog_bytes(JSON_WRAP.encode("utf-8"), "catalog.json")
    assert rows[0].name == "Кепка"
    assert rows[0].sku == "CAP-1"


def test_parse_xlsx_inline_strings():
    rows = parse_catalog_bytes(_xlsx_bytes(), "catalog.xlsx")
    assert rows[0].name == "Джинси XLSX"
    assert rows[0].price == Decimal("1490")
    assert rows[0].sku == "JNS-X"


def test_parse_google_merchant_rss():
    rows = parse_products_xml(GOOGLE_RSS)
    assert rows[0].name == "Футболка RSS"
    assert rows[0].price == Decimal("890")
    assert rows[0].sku == "RSS-1"


def test_reject_localhost_import_url():
    with pytest.raises(CatalogError):
        validate_import_url("http://127.0.0.1/catalog.xml")
    with pytest.raises(CatalogError):
        validate_import_url("https://localhost/x.csv")
    with pytest.raises(CatalogError):
        validate_import_url("ftp://files.example/x.xml")


@pytest.mark.asyncio
async def test_cabinet_csv_import(shop_env):
    client, Session = shop_env
    page = await client.get("/app/products")
    assert "Імпорт каталогу" in page.text
    assert "/app/products/import" in page.text
    r = await client.post(
        "/app/products/import",
        files={"catalog_file": ("goods.csv", CSV_UA.encode("utf-8"), "text/csv")},
        data={"update_by_sku": "on"},
    )
    assert r.status_code == 302
    async with Session() as session:
        product = (await session.execute(select(Product))).scalar_one()
        assert product.name == "Сироватка"
        assert product.sku == "CM-01"
