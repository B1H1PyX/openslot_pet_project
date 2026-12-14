from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import update

from app.api.cabinet_ctx import base_ctx as _base_ctx
from app.core.config import get_settings
from app.core.deps import DbSession, get_user_business, require_user
from app.core.http import templates_for as _t
from app.core.i18n import tr
from app.core.templates_ctx import set_flash, set_flash_error
from app.db.models import OrderItem, Product, User
from app.services.catalog import (
    CatalogError,
    assert_can_add_product,
    group_catalog_for_display,
    group_products_by_category,
    list_products,
    parse_price,
    variant_label,
)
from app.services.catalog_import import (
    MAX_IMPORT_BYTES,
    SAMPLE_CSV,
    SAMPLE_JSON,
    SAMPLE_XML,
    export_products_csv,
    export_products_json,
    export_products_xml,
    fetch_catalog_url,
    import_parsed_products,
    parse_catalog_bytes,
    validate_import_url,
)
from app.services.plans import entitlements_for
from app.services.service_images import (
    delete_service_image_file,
    public_image_url,
    save_product_image,
)
from app.services.vertical import catalog_item_noun, catalog_noun, has_catalog

router = APIRouter(prefix="/app", tags=["catalog"])


@router.get("/products", response_class=HTMLResponse)
async def products_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    edit: int | None = None,
):
    if not has_catalog(business):
        set_flash_error(
            request,
            tr("Товари й меню — скоро. Зараз у кабінеті доступний онлайн-запис для майстрів."),
        )
        return RedirectResponse("/app", status_code=302)
    products = await list_products(db, business.id)
    edit_product = next((p for p in products if p.id == edit), None)
    ent = entitlements_for(business.subscription)
    settings = get_settings()
    return _t(request).TemplateResponse(
        request,
        "app_products.html",
        _base_ctx(
            request,
            user,
            business,
            products=products,
            catalog_groups=group_catalog_for_display(products),
            edit_product=edit_product,
            can_photos=ent.service_photos,
            max_products=ent.max_products,
            max_image_mb=settings.max_service_image_mb,
            public_image_url=public_image_url,
            catalog_noun=catalog_noun(business),
            item_noun=catalog_item_noun(business),
            products_by_category=group_products_by_category(products),
            variant_label=variant_label,
        ),
    )


@router.post("/products")
async def create_product(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    name: str = Form(...),
    price: str = Form("0"),
    category: str = Form(""),
    description: str = Form(""),
    sku: str = Form(""),
    stock: int = Form(0),
    track_stock: str = Form(""),
    variant_group: str = Form(""),
    color: str = Form(""),
    modification: str = Form(""),
    image: UploadFile | None = File(None),
):
    if not has_catalog(business):
        set_flash_error(
            request,
            tr("Товари й меню — скоро. Зараз доступний онлайн-запис для майстрів."),
        )
        return RedirectResponse("/app/products", status_code=302)
    try:
        await assert_can_add_product(db, business)
        product = Product(
            business_id=business.id,
            name=name.strip()[:255],
            price=parse_price(price),
            category=category.strip()[:128],
            description=description.strip()[:2000],
            sku=sku.strip()[:64],
            stock=max(0, stock),
            track_stock=track_stock == "on",
            variant_group=variant_group.strip()[:64],
            color=color.strip()[:64],
            modification=modification.strip()[:128],
        )
    except CatalogError as exc:
        set_flash_error(request, str(exc))
        return RedirectResponse("/app/products", status_code=302)

    db.add(product)
    await db.flush()
    ent = entitlements_for(business.subscription)
    if image and image.filename:
        if not ent.service_photos:
            set_flash_error(
                request,
                tr("Фото каталогу доступні з тарифу Basic. Позицію створено без фото."),
            )
        else:
            try:
                product.image_path = await save_product_image(image, business.id, product.id)
            except ValueError as exc:
                set_flash_error(request, str(exc))
                await db.commit()
                return RedirectResponse("/app/products", status_code=302)
    await db.commit()
    set_flash(request, tr("Додано {noun}", noun=tr(catalog_item_noun(business))))
    return RedirectResponse("/app/products", status_code=302)


@router.get("/products/xml-sample")
async def products_xml_sample(
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    _ = user, business
    return Response(
        content=SAMPLE_XML,
        media_type="application/xml; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="openslot-catalog.xml"'},
    )


@router.get("/products/csv-sample")
async def products_csv_sample(
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    _ = user, business
    return Response(
        content=SAMPLE_CSV,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="openslot-catalog.csv"'},
    )


@router.get("/products/json-sample")
async def products_json_sample(
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    _ = user, business
    return Response(
        content=SAMPLE_JSON,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="openslot-catalog.json"'},
    )


def _export_response(products, fmt: str) -> Response:
    if fmt == "json":
        return Response(
            content=export_products_json(products),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="catalog.json"'},
        )
    if fmt == "xml":
        return Response(
            content=export_products_xml(products),
            media_type="application/xml; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="catalog.xml"'},
        )
    return Response(
        content=export_products_csv(products),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="catalog.csv"'},
    )


@router.get("/products/export.csv")
async def export_products_csv_route(
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    _ = user
    products = await list_products(db, business.id)
    return _export_response(products, "csv")


@router.get("/products/export.xml")
async def export_products_xml_route(
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    _ = user
    products = await list_products(db, business.id)
    return _export_response(products, "xml")


@router.get("/products/export.json")
async def export_products_json_route(
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    _ = user
    products = await list_products(db, business.id)
    return _export_response(products, "json")


async def _run_import(request: Request, db, business, raw: bytes, filename: str, update: bool):
    if not has_catalog(business):
        set_flash_error(
            request,
            tr("Імпорт доступний для магазину або кафе. Змініть тип бізнесу в налаштуваннях."),
        )
        return RedirectResponse("/app/products", status_code=302)
    try:
        rows = parse_catalog_bytes(raw, filename)
        created, updated = await import_parsed_products(db, business, rows, update_by_sku=update)
        await db.commit()
    except CatalogError as exc:
        set_flash_error(request, str(exc))
        return RedirectResponse("/app/products", status_code=302)
    bits = []
    if created:
        bits.append(tr("додано {n}", n=created))
    if updated:
        bits.append(tr("оновлено {n}", n=updated))
    set_flash(
        request,
        tr("Каталог імпортовано: {summary}", summary=", ".join(bits) or tr("без змін")),
    )
    return RedirectResponse("/app/products", status_code=302)


@router.post("/products/import")
async def import_products_file(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    catalog_file: UploadFile | None = File(None),
    xml_file: UploadFile | None = File(None),
    update_by_sku: str = Form(""),
):
    _ = user
    upload = catalog_file if catalog_file and catalog_file.filename else xml_file
    if upload is None or not upload.filename:
        set_flash_error(request, tr("Оберіть файл каталогу"))
        return RedirectResponse("/app/products", status_code=302)
    raw = await upload.read(MAX_IMPORT_BYTES + 1)
    if len(raw) > MAX_IMPORT_BYTES:
        set_flash_error(request, tr("Файл завеликий (ліміт 2 МБ)"))
        return RedirectResponse("/app/products", status_code=302)
    return await _run_import(request, db, business, raw, upload.filename, update_by_sku == "on")


@router.post("/products/import-xml")
async def import_products_xml(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    xml_file: UploadFile | None = File(None),
    catalog_file: UploadFile | None = File(None),
    update_by_sku: str = Form(""),
):
    return await import_products_file(
        request,
        db,
        user,
        business,
        catalog_file=catalog_file,
        xml_file=xml_file,
        update_by_sku=update_by_sku,
    )


@router.post("/products/import-url")
async def import_products_url(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    catalog_url: str = Form(""),
    update_by_sku: str = Form(""),
):
    _ = user
    try:
        validate_import_url(catalog_url)
        raw, filename = await fetch_catalog_url(catalog_url)
    except CatalogError as exc:
        set_flash_error(request, str(exc))
        return RedirectResponse("/app/products", status_code=302)
    return await _run_import(request, db, business, raw, filename, update_by_sku == "on")


@router.post("/products/{product_id}/edit")
async def edit_product(
    product_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    name: str = Form(...),
    price: str = Form("0"),
    category: str = Form(""),
    description: str = Form(""),
    sku: str = Form(""),
    stock: int = Form(0),
    track_stock: str = Form(""),
    variant_group: str = Form(""),
    color: str = Form(""),
    modification: str = Form(""),
    remove_image: str = Form(""),
    image: UploadFile | None = File(None),
):
    product = await db.get(Product, product_id)
    if not product or product.business_id != business.id:
        set_flash_error(request, tr("Позицію не знайдено"))
        return RedirectResponse("/app/products", status_code=302)
    try:
        product.name = name.strip()[:255]
        product.price = parse_price(price)
        product.category = category.strip()[:128]
        product.description = description.strip()[:2000]
        product.sku = sku.strip()[:64]
        product.stock = max(0, stock)
        product.track_stock = track_stock == "on"
        product.variant_group = variant_group.strip()[:64]
        product.color = color.strip()[:64]
        product.modification = modification.strip()[:128]
    except CatalogError as exc:
        set_flash_error(request, str(exc))
        return RedirectResponse(f"/app/products?edit={product.id}", status_code=302)

    ent = entitlements_for(business.subscription)
    if remove_image == "1" and product.image_path:
        delete_service_image_file(product.image_path)
        product.image_path = ""
    if image and image.filename:
        if not ent.service_photos:
            set_flash_error(request, tr("Фото каталогу доступні з тарифу Basic"))
        else:
            try:
                if product.image_path:
                    delete_service_image_file(product.image_path)
                product.image_path = await save_product_image(image, business.id, product.id)
            except ValueError as exc:
                set_flash_error(request, str(exc))
                await db.commit()
                return RedirectResponse(f"/app/products?edit={product.id}", status_code=302)
    await db.commit()
    set_flash(request, tr("Позицію оновлено"))
    return RedirectResponse("/app/products", status_code=302)


@router.post("/products/{product_id}/toggle")
async def toggle_product(
    product_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    product = await db.get(Product, product_id)
    if product and product.business_id == business.id:
        product.is_active = not product.is_active
        await db.commit()
        set_flash(
            request,
            tr("Позицію увімкнено") if product.is_active else "Позицію вимкнено",
        )
    return RedirectResponse("/app/products", status_code=302)


@router.post("/products/{product_id}/delete")
async def delete_product(
    product_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    _ = user
    product = await db.get(Product, product_id)
    if not product or product.business_id != business.id:
        set_flash_error(request, tr("Позицію не знайдено"))
        return RedirectResponse("/app/products", status_code=302)
    if product.image_path:
        delete_service_image_file(product.image_path)
    await db.execute(
        update(OrderItem).where(OrderItem.product_id == product.id).values(product_id=None)
    )
    await db.delete(product)
    await db.commit()
    set_flash(request, tr("Позицію видалено"))
    return RedirectResponse("/app/products", status_code=302)
