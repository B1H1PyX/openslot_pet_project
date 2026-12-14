"""XML catalog import: OpenSlot format, YML (Prom/Rozetka), cabinet upload."""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select

from app.db.models import Business, Product
from app.services.catalog import CatalogError
from app.services.xml_catalog import (
    SAMPLE_XML,
    parse_products_xml,
)
from tests.test_expansion import shop_env  # noqa: F401 — reuses shop cabinet fixture

SIMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<catalog>
  <product>
    <name>Футболка oversize</name>
    <price>890.50</price>
    <category>Одяг</category>
    <description>Бавовна</description>
    <sku>T-01</sku>
    <stock>12</stock>
  </product>
  <product>
    <name>Кепка</name>
    <price>350</price>
    <sku>CAP-1</sku>
  </product>
</catalog>
"""

YML_XML = """<?xml version="1.0" encoding="UTF-8"?>
<yml_catalog date="2026-08-17 10:00">
  <shop>
    <name>Бутик</name>
    <categories>
      <category id="1">Одяг</category>
      <category id="2">Аксесуари</category>
    </categories>
    <offers>
      <offer id="SKU-9" available="true">
        <name>Джинси</name>
        <price>1490</price>
        <categoryId>1</categoryId>
        <description>Сині</description>
        <vendorCode>JNS-1</vendorCode>
      </offer>
      <offer id="HAT-2" available="false">
        <name>Капелюх</name>
        <price>420</price>
        <categoryId>2</categoryId>
      </offer>
    </offers>
  </shop>
</yml_catalog>
"""


def test_parse_simple_openslot_xml():
    rows = parse_products_xml(SIMPLE_XML)
    assert len(rows) == 2
    assert rows[0].name == "Футболка oversize"
    assert rows[0].price == Decimal("890.50")
    assert rows[0].category == "Одяг"
    assert rows[0].description == "Бавовна"
    assert rows[0].sku == "T-01"
    assert rows[0].stock == 12
    assert rows[0].track_stock is True
    assert rows[1].name == "Кепка"
    assert rows[1].price == Decimal("350")
    assert rows[1].sku == "CAP-1"
    assert rows[1].track_stock is False


def test_parse_yml_offers_with_categories():
    rows = parse_products_xml(YML_XML)
    assert len(rows) == 2
    jeans = rows[0]
    assert jeans.name == "Джинси"
    assert jeans.price == Decimal("1490")
    assert jeans.category == "Одяг"
    assert jeans.sku == "JNS-1"
    assert jeans.is_active is True
    hat = rows[1]
    assert hat.name == "Капелюх"
    assert hat.category == "Аксесуари"
    assert hat.sku == "HAT-2"
    assert hat.is_active is False


COMMERCEML_XML = """<?xml version="1.0" encoding="UTF-8"?>
<КоммерческаяИнформация>
  <Каталог>
    <Товары>
      <Товар>
        <Ид>guid-1</Ид>
        <Артикул>CM-01</Артикул>
        <Наименование>Сироватка</Наименование>
        <Описание>30 мл</Описание>
        <Группы><Ид>cat-1</Ид></Группы>
      </Товар>
    </Товары>
  </Каталог>
  <Классификатор>
    <Группы>
      <Группа><Ид>cat-1</Ид><Наименование>Догляд</Наименование></Группа>
    </Группы>
  </Классификатор>
  <ПакетПредложений>
    <Предложения>
      <Предложение>
        <Ид>guid-1</Ид>
        <Цены>
          <Цена><ЦенаЗаЕдиницу>690.00</ЦенаЗаЕдиницу></Цена>
        </Цены>
        <Количество>4</Количество>
      </Предложение>
    </Предложения>
  </ПакетПредложений>
</КоммерческаяИнформация>
"""


def test_parse_commerceml_catalog_with_offers():
    rows = parse_products_xml(COMMERCEML_XML)
    assert len(rows) == 1
    row = rows[0]
    assert row.name == "Сироватка"
    assert row.price == Decimal("690.00")
    assert row.sku == "CM-01"
    assert row.category == "Догляд"
    assert row.stock == 4
    assert row.track_stock is True


def test_parse_products_root_and_item_alias():
    xml = """
    <products>
      <item name="Кава" price="65" category="Напої" sku="C1"/>
      <item>
        <title>Чай</title>
        <price>45</price>
      </item>
    </products>
    """
    rows = parse_products_xml(xml)
    assert [r.name for r in rows] == ["Кава", "Чай"]
    assert rows[0].price == Decimal("65")
    assert rows[0].sku == "C1"


def test_parse_accepts_doctype_without_entity():
    rows = parse_products_xml(
        """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE catalog>
<catalog>
  <product><name>Чай</name><price>40</price><sku>T-1</sku></product>
</catalog>
"""
    )
    assert len(rows) == 1
    assert rows[0].name == "Чай"
    assert rows[0].price == Decimal("40")


def test_parse_accepts_yml_doctype_without_entity():
    rows = parse_products_xml(
        """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE yml_catalog SYSTEM "shops.dtd">
<yml_catalog date="2024-01-01 12:00">
  <shop>
    <offers>
      <offer id="1" available="true">
        <name>Кепка</name>
        <price>350</price>
        <currencyId>UAH</currencyId>
        <categoryId>1</categoryId>
      </offer>
    </offers>
  </shop>
</yml_catalog>
"""
    )
    assert len(rows) == 1
    assert rows[0].name == "Кепка"


def test_parse_rejects_empty_and_invalid():
    with pytest.raises(CatalogError):
        parse_products_xml("<catalog></catalog>")
    with pytest.raises(CatalogError):
        parse_products_xml("not xml at all")
    with pytest.raises(CatalogError, match="ENTITY"):
        parse_products_xml(
            """<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><catalog><product><name>&xxe;</name><price>1</price></product></catalog>"""
        )
    with pytest.raises(CatalogError, match="ENTITY"):
        parse_products_xml(
            """<?xml version="1.0"?><!DOCTYPE catalog [<!ENTITY brand "OpenSlot">]><catalog><product><name>&brand;</name><price>1</price></product></catalog>"""
        )


def test_sample_xml_is_importable():
    rows = parse_products_xml(SAMPLE_XML)
    assert len(rows) >= 2
    assert all(r.name and r.price >= 0 for r in rows)


@pytest.mark.asyncio
async def test_cabinet_xml_import_creates_and_updates_by_sku(shop_env):
    client, Session = shop_env
    page = await client.get("/app/products")
    assert page.status_code == 200
    assert "XML" in page.text
    assert "/app/products/import" in page.text

    sample = await client.get("/app/products/xml-sample")
    assert sample.status_code == 200
    assert "xml" in sample.headers.get("content-type", "")
    assert "<product" in sample.text or "<offer" in sample.text

    first = await client.post(
        "/app/products/import-xml",
        files={"xml_file": ("catalog.xml", SIMPLE_XML.encode("utf-8"), "application/xml")},
        data={"update_by_sku": "on"},
    )
    assert first.status_code == 302

    async with Session() as session:
        products = list((await session.execute(select(Product))).scalars())
        assert {p.sku: p.name for p in products} == {
            "T-01": "Футболка oversize",
            "CAP-1": "Кепка",
        }

    updated = SIMPLE_XML.replace("890.50", "990").replace("Футболка oversize", "Футболка XL")
    second = await client.post(
        "/app/products/import-xml",
        files={"xml_file": ("catalog.xml", updated.encode("utf-8"), "text/xml")},
        data={"update_by_sku": "on"},
    )
    assert second.status_code == 302

    async with Session() as session:
        products = list((await session.execute(select(Product))).scalars())
        assert len(products) == 2
        tee = next(p for p in products if p.sku == "T-01")
        assert tee.name == "Футболка XL"
        assert tee.price == Decimal("990")


YML_VARIANTS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<yml_catalog date="2026-08-17 10:00">
  <shop>
    <categories>
      <category id="1">Одяг</category>
    </categories>
    <offers>
      <offer id="101" group_id="tee-1" available="true">
        <name>Футболка</name>
        <price>890</price>
        <categoryId>1</categoryId>
        <vendorCode>T-BLK-M</vendorCode>
        <param name="Колір">Чорний</param>
        <param name="Розмір">M</param>
      </offer>
      <offer id="102" group_id="tee-1" available="true">
        <name>Футболка</name>
        <price>910</price>
        <categoryId>1</categoryId>
        <vendorCode>T-WHT-L</vendorCode>
        <param name="Цвет">Белый</param>
        <param name="Размер">L</param>
      </offer>
      <offer id="201" available="true">
        <name>Кепка</name>
        <price>350</price>
        <categoryId>1</categoryId>
        <vendorCode>CAP-1</vendorCode>
      </offer>
    </offers>
  </shop>
</yml_catalog>
"""

COMMERCEML_VARIANTS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<КоммерческаяИнформация>
  <Каталог>
    <Товары>
      <Товар>
        <Ид>guid-tee</Ид>
        <Артикул>TEE</Артикул>
        <Наименование>Футболка</Наименование>
        <Описание>Бавовна</Описание>
        <Группы><Ид>cat-1</Ид></Группы>
      </Товар>
    </Товары>
  </Каталог>
  <Классификатор>
    <Группы>
      <Группа><Ид>cat-1</Ид><Наименование>Одяг</Наименование></Группа>
    </Группы>
  </Классификатор>
  <ПакетПредложений>
    <Предложения>
      <Предложение>
        <Ид>guid-tee#v1</Ид>
        <Артикул>TEE-BLK</Артикул>
        <Цены><Цена><ЦенаЗаЕдиницу>890</ЦенаЗаЕдиницу></Цена></Цены>
        <Количество>3</Количество>
        <ХарактеристикиТовара>
          <ХарактеристикаТовара>
            <Наименование>Цвет</Наименование>
            <Значение>Черный</Значение>
          </ХарактеристикаТовара>
          <ХарактеристикаТовара>
            <Наименование>Модификация</Наименование>
            <Значение>M</Значение>
          </ХарактеристикаТовара>
        </ХарактеристикиТовара>
      </Предложение>
      <Предложение>
        <Ид>guid-tee#v2</Ид>
        <Артикул>TEE-WHT</Артикул>
        <Цены><Цена><ЦенаЗаЕдиницу>910</ЦенаЗаЕдиницу></Цена></Цены>
        <Количество>1</Количество>
        <ХарактеристикиТовара>
          <ХарактеристикаТовара>
            <Наименование>Колір</Наименование>
            <Значение>Білий</Значение>
          </ХарактеристикаТовара>
          <ХарактеристикаТовара>
            <Наименование>Модифікація</Наименование>
            <Значение>L</Значение>
          </ХарактеристикаТовара>
        </ХарактеристикиТовара>
      </Предложение>
    </Предложения>
  </ПакетПредложений>
</КоммерческаяИнформация>
"""


def test_parse_yml_group_id_color_and_size():
    rows = parse_products_xml(YML_VARIANTS_XML)
    assert len(rows) == 3
    black, white, cap = rows
    assert black.group_id == "tee-1"
    assert black.color == "Чорний"
    assert black.modification == "M"
    assert black.sku == "T-BLK-M"
    assert white.group_id == "tee-1"
    assert white.color == "Белый"
    assert white.modification == "L"
    assert cap.group_id == ""
    assert cap.color == ""
    assert cap.modification == ""


def test_parse_yml_picture_url():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<yml_catalog>
  <shop>
    <offers>
      <offer id="1" available="true">
        <name>Сумка</name>
        <price>450</price>
        <vendorCode>BAG1</vendorCode>
        <picture>https://cdn.example/bag.jpg</picture>
      </offer>
    </offers>
  </shop>
</yml_catalog>
"""
    rows = parse_products_xml(xml)
    assert rows[0].image_url == "https://cdn.example/bag.jpg"


def test_parse_openslot_xml_variant_fields():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<catalog>
  <product>
    <name>Футболка</name>
    <price>890</price>
    <sku>T-BLK-M</sku>
    <group_id>tee-1</group_id>
    <color>Чорний</color>
    <modification>M</modification>
  </product>
</catalog>
"""
    rows = parse_products_xml(xml)
    assert rows[0].group_id == "tee-1"
    assert rows[0].color == "Чорний"
    assert rows[0].modification == "M"


def test_parse_commerceml_modifications_as_separate_offers():
    rows = parse_products_xml(COMMERCEML_VARIANTS_XML)
    assert len(rows) == 2
    assert {r.sku for r in rows} == {"TEE-BLK", "TEE-WHT"}
    black = next(r for r in rows if r.sku == "TEE-BLK")
    white = next(r for r in rows if r.sku == "TEE-WHT")
    assert black.group_id == "guid-tee"
    assert black.name == "Футболка"
    assert black.color == "Черный"
    assert black.modification == "M"
    assert black.price == Decimal("890")
    assert black.stock == 3
    assert white.color == "Білий"
    assert white.modification == "L"
    assert white.category == "Одяг"


def test_cluster_product_variants_groups_by_group_id():
    from types import SimpleNamespace

    from app.services.catalog import cluster_product_variants

    products = [
        SimpleNamespace(
            id=1,
            name="Футболка",
            category="Одяг",
            variant_group="tee-1",
            color="Чорний",
            modification="M",
        ),
        SimpleNamespace(
            id=2,
            name="Футболка",
            category="Одяг",
            variant_group="tee-1",
            color="Білий",
            modification="L",
        ),
        SimpleNamespace(
            id=3,
            name="Кепка",
            category="Одяг",
            variant_group="",
            color="",
            modification="",
        ),
    ]
    groups = cluster_product_variants(products)
    assert len(groups) == 2
    assert groups[0].key == "tee-1"
    assert groups[0].is_group is True
    assert [p.color for p in groups[0].products] == ["Чорний", "Білий"]
    assert groups[0].colors == ["Чорний", "Білий"]
    assert groups[0].modifications == ["M", "L"]
    assert groups[1].is_group is False
    assert groups[1].products[0].name == "Кепка"


@pytest.mark.asyncio
async def test_yml_import_groups_variants_on_storefront(shop_env):
    client, Session = shop_env
    imported = await client.post(
        "/app/products/import-xml",
        files={
            "xml_file": (
                "prom.yml",
                YML_VARIANTS_XML.encode("utf-8"),
                "application/xml",
            )
        },
        data={"update_by_sku": "on"},
    )
    assert imported.status_code == 302

    async with Session() as session:
        products = list((await session.execute(select(Product))).scalars())
        assert len(products) == 3
        black = next(p for p in products if p.sku == "T-BLK-M")
        assert black.variant_group == "tee-1"
        assert black.color == "Чорний"
        assert black.modification == "M"
        business = (await session.execute(select(Business))).scalar_one()
        slug = business.slug

    cabinet = await client.get("/app/products")
    assert cabinet.status_code == 200
    assert "product-variant-group" in cabinet.text
    assert "Чорний" in cabinet.text

    store = await client.get(f"/b/{slug}")
    assert store.status_code == 200
    assert "pb-variant-group" in store.text
    assert "Чорний" in store.text
    assert "Белый" in store.text
    exported = await client.get("/app/products/export.xml")
    assert exported.status_code == 200
    assert "tee-1" in exported.text
    assert "Чорний" in exported.text
    assert "<modification>M</modification>" in exported.text


@pytest.mark.asyncio
async def test_yml_picture_imported_on_product(shop_env):
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<yml_catalog>
  <shop>
    <offers>
      <offer id="1" available="true">
        <name>Сумка фото</name>
        <price>450</price>
        <vendorCode>BAG-PIC</vendorCode>
        <picture>https://cdn.example/bag.jpg</picture>
      </offer>
    </offers>
  </shop>
</yml_catalog>
"""
    client, Session = shop_env
    imported = await client.post(
        "/app/products/import-xml",
        files={"xml_file": ("prom.yml", xml.encode("utf-8"), "application/xml")},
        data={"update_by_sku": "on"},
    )
    assert imported.status_code == 302
    async with Session() as session:
        product = (await session.execute(select(Product))).scalar_one()
        assert product.image_path == "https://cdn.example/bag.jpg"
        slug = (await session.execute(select(Business))).scalar_one().slug
    page = await client.get(f"/b/{slug}")
    assert "https://cdn.example/bag.jpg" in page.text


@pytest.mark.asyncio
async def test_cabinet_xml_import_rejects_appointments_mode(shop_env):
    client, Session = shop_env
    async with Session() as session:
        business = (await session.execute(select(Business))).scalar_one()
        business.mode = "appointments"
        await session.commit()

    r = await client.post(
        "/app/products/import-xml",
        files={"xml_file": ("catalog.xml", SIMPLE_XML.encode("utf-8"), "application/xml")},
    )
    assert r.status_code == 302
    async with Session() as session:
        count = len(list((await session.execute(select(Product))).scalars()))
        assert count == 0
