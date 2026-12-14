"""Cabinet HTTP: Telegram bot, templates, QR kit, external CRM."""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm.attributes import flag_modified

from app.api.cabinet_ctx import base_ctx
from app.core.access import forbid_unless
from app.core.config import get_settings
from app.core.deps import DbSession, get_user_business, require_user
from app.core.http import templates_for
from app.core.i18n import tr
from app.core.templates_ctx import set_flash, set_flash_error
from app.db.models import (
    Bot,
    BotUiConfig,
    MemberRole,
    Product,
    Service,
    User,
    gen_webhook_secret,
)
from app.services.addons import PACKS_BY_MODE, has_text_bot, pack_for_mode
from app.services.bot_flow import merge_config, steps_for_mode
from app.services.crm import CRM_BY_ID, CRM_PROVIDERS, crm_groups
from app.services.layouts import get_layout, list_layouts
from app.services.net_guard import UnsafeURLError, check_url_shape
from app.services.plans import entitlements_for
from app.services.qr import booking_qr_svg
from app.services.telegram_admin import (
    delete_webhook_for_bot,
    is_public_base_url,
    mask_bot_token,
    set_webhook_for_bot,
    validate_bot_token,
)
from app.services.themes import get_theme, list_themes, theme_style_attr
from app.services.vertical import business_mode, is_hospitality
from app.services.vertical_templates import (
    FREE_TEMPLATE_ID,
    SIZES,
    build_template_bot_config,
    get_template,
    list_sizes,
    list_templates,
    template_step_overrides,
)

router = APIRouter(tags=["channels"])


@router.get("/bot", response_class=HTMLResponse)
async def bot_settings(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    blocked = forbid_unless(request, MemberRole.owner, MemberRole.admin)
    if blocked:
        return blocked
    ent = entitlements_for(business.subscription)
    return templates_for(request).TemplateResponse(
        request,
        "app_bot.html",
        base_ctx(
            request,
            user,
            business,
            bot=business.bot,
            token_masked=mask_bot_token(business.bot.token)
            if business.bot and business.bot.token
            else "",
            has_bot_token=bool(business.bot and (business.bot.token or "").strip()),
            can_channel_gate=ent.channel_gate,
        ),
    )


@router.post("/bot")
async def save_bot(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    token: str = Form(""),
    username: str = Form(""),
    owner_telegram_id: str = Form(""),
    require_channel_sub: str = Form(""),
    required_channel_id: str = Form(""),
    required_channel_link: str = Form(""),
):
    blocked = forbid_unless(request, MemberRole.owner, MemberRole.admin)
    if blocked:
        return blocked
    bot = business.bot
    if not bot:
        bot = Bot(business_id=business.id)
        db.add(bot)

    old_token = bot.token or ""
    submitted = token.strip()
    # Blank field = keep current token (never echo secrets in HTML / view-source).
    new_token = submitted or old_token
    token_changed = bool(submitted) and submitted != old_token
    bot.username = username.strip().lstrip("@")

    if submitted and token_changed:
        if not has_text_bot(business.subscription):
            set_flash_error(
                request,
                tr("Текстовий Telegram-бот — доплата до тарифу. Оберіть канал у «Підписка»."),
            )
            return RedirectResponse("/app/bot", status_code=302)
        ok, info = await validate_bot_token(new_token)
        if not ok:
            set_flash_error(
                request,
                tr(
                    "Не вдалося перевірити токен через Telegram (getMe). "
                    "Перевірте, що він скопійований правильно з BotFather."
                ),
            )
            return RedirectResponse("/app/bot", status_code=302)
        if not bot.username and info:
            bot.username = info

    bot.token = new_token
    bot.is_active = bool(bot.token)
    if bot.token and not bot.webhook_secret:
        bot.webhook_secret = gen_webhook_secret()
    tid = owner_telegram_id.strip()
    if tid:
        try:
            business.owner_telegram_id = int(tid)
        except ValueError:
            set_flash_error(request, tr("Owner Telegram ID має бути числом"))
            return RedirectResponse("/app/bot", status_code=302)

    ent = entitlements_for(business.subscription)
    want_gate = require_channel_sub == "on"
    channel_id = required_channel_id.strip()
    channel_link = required_channel_link.strip()
    if want_gate and not ent.channel_gate:
        set_flash_error(
            request,
            tr("Перевірка каналу доступна з тарифу Pro. Інші налаштування збережено."),
        )
        business.require_channel_sub = False
    else:
        business.require_channel_sub = want_gate
        business.required_channel_id = channel_id
        business.required_channel_link = channel_link
        if want_gate and not channel_id:
            set_flash_error(
                request,
                tr("Вкажіть @username або ID каналу для перевірки підписки."),
            )
            return RedirectResponse("/app/bot", status_code=302)

    await db.commit()
    await db.refresh(bot)

    # OpenSlot hosts the bot itself: webhook if publicly reachable, otherwise
    # long-polling (embedded in the API when EMBED_BOT_POLLING=true).
    webhook_note = ""
    if bot.token:
        if is_public_base_url():
            ok, err = await set_webhook_for_bot(bot.token, bot.id, bot.webhook_secret)
            bot.webhook_mode = ok
            if not ok:
                webhook_note = " " + tr("Увага: не вдалося увімкнути вебхук, спробуйте ще раз.")
        else:
            bot.webhook_mode = False
            if token_changed:
                await delete_webhook_for_bot(bot.token)
            from app.services.telegram_admin import should_embed_bot_polling

            if should_embed_bot_polling():
                webhook_note = " " + tr(
                    "Бот підхопиться локальним опитуванням API протягом кількох секунд."
                )
        await db.commit()
    elif token_changed and old_token:
        await delete_webhook_for_bot(old_token)
        bot.webhook_mode = False
        await db.commit()

    set_flash(request, tr("Налаштування бота збережено.") + webhook_note)
    return RedirectResponse("/app/bot", status_code=302)


@router.get("/templates", response_class=HTMLResponse)
async def templates_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    ent = entitlements_for(business.subscription)
    free_template = get_template(FREE_TEMPLATE_ID)
    return templates_for(request).TemplateResponse(
        request,
        "app_templates.html",
        base_ctx(
            request,
            user,
            business,
            templates=list_templates(),
            sizes=list_sizes(),
            can_templates=ent.templates,
            free_template=free_template,
            applied_template_id=business.applied_template_id or "",
            packs_by_mode=PACKS_BY_MODE,
        ),
    )


@router.post("/templates/{template_id}/apply")
async def apply_template(
    template_id: str,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    seed_services: str = Form(""),
):
    blocked = forbid_unless(request, MemberRole.owner, MemberRole.admin)
    if blocked:
        return blocked
    template = get_template(template_id)
    if not template:
        set_flash_error(request, tr("Шаблон не знайдено"))
        return RedirectResponse("/app/templates", status_code=302)

    ent = entitlements_for(business.subscription)
    if not ent.templates and template.id != FREE_TEMPLATE_ID:
        free_template = get_template(FREE_TEMPLATE_ID)
        free_name = free_template.name if free_template else FREE_TEMPLATE_ID
        set_flash_error(
            request,
            tr(
                "На тарифі Start доступний лише шаблон «{name}» ({size}). "
                "Оновіть до Basic для інших ніш і розмірів.",
                name=free_name,
                size=SIZES["small"].label,
            ),
        )
        return RedirectResponse("/app/templates", status_code=302)

    cfg = build_template_bot_config(template, business.name)
    if not business.bot_ui_config:
        db.add(BotUiConfig(business_id=business.id, config=cfg))
    else:
        # merge template texts into existing without wiping unrelated custom keys
        existing = merge_config(business.bot_ui_config.config, business.name)
        existing["bot_display_name"] = cfg["bot_display_name"]
        for step, payload in template_step_overrides(template, business.name).items():
            existing["steps"].setdefault(step, {})
            existing["steps"][step].update(payload)
        existing["template_id"] = template.id
        business.bot_ui_config.config = existing
        business.bot_ui_config.version += 1

    business.business_type = template.business_type
    business.applied_template_id = template.id
    business.mode = template.mode
    business.theme_id = template.theme_id

    if seed_services == "1":
        existing_count = (
            await db.execute(
                select(func.count()).select_from(Service).where(Service.business_id == business.id)
            )
        ).scalar_one()
        room = max(0, ent.max_services - existing_count)
        for suggested in template.suggested_services[:room]:
            db.add(
                Service(
                    business_id=business.id,
                    name=suggested.name,
                    price=Decimal(suggested.price),
                    duration_minutes=suggested.duration_minutes,
                    description=suggested.description,
                )
            )
        product_count = (
            await db.execute(
                select(func.count()).select_from(Product).where(Product.business_id == business.id)
            )
        ).scalar_one()
        product_room = max(0, ent.max_products - product_count)
        for suggested in template.suggested_products[:product_room]:
            db.add(
                Product(
                    business_id=business.id,
                    name=suggested.name,
                    price=Decimal(suggested.price),
                    category=suggested.category,
                    description=suggested.description,
                )
            )

    pack = pack_for_mode(template.mode)
    sub = business.subscription
    if sub:
        sub.bot_channel = pack["channel"]
        sub.addon_codes = list(pack["addons"])

    await db.commit()
    size_label = SIZES[template.size].label
    set_flash(
        request,
        tr(
            "Шаблон «{name} · {size}» застосовано. "
            "Пакет: {pack}. Підтвердіть доплати в «Підписка» перед оплатою. "
            "Записи клієнтів не змінено.",
            name=template.name,
            size=size_label,
            pack=pack["label"],
        ),
    )
    return RedirectResponse("/app/templates", status_code=302)


@router.get("/bot-builder", response_class=HTMLResponse)
async def bot_builder(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    step: str = "welcome",
):
    blocked = forbid_unless(request, MemberRole.owner, MemberRole.admin)
    if blocked:
        return blocked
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
    cfg = merge_config(
        business.bot_ui_config.config if business.bot_ui_config else None,
        business.name,
    )
    flow_steps = steps_for_mode(business_mode(business))
    if step not in flow_steps:
        step = flow_steps[0]
    products = (
        (
            await db.execute(
                select(Product).where(
                    Product.business_id == business.id, Product.is_active.is_(True)
                )
            )
        )
        .scalars()
        .all()
    )
    preview_channel = request.query_params.get("channel") or cfg.get("preview_channel", "miniapp")
    if preview_channel not in ("text", "miniapp"):
        preview_channel = "miniapp"
    theme = get_theme(cfg.get("theme_id") or business.theme_id)
    layout = get_layout(cfg.get("layout_id") or business.layout_id)
    return templates_for(request).TemplateResponse(
        request,
        "app_bot_builder.html",
        base_ctx(
            request,
            user,
            business,
            config=cfg,
            step=step,
            steps=flow_steps,
            services=services,
            products=products,
            themes=list_themes(),
            layouts=list_layouts(),
            preview_channel=preview_channel,
            theme_id=theme.id,
            layout_id=layout.id,
            theme_style=theme_style_attr(theme.id),
        ),
    )


@router.post("/bot-builder")
async def save_bot_builder(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    blocked = forbid_unless(request, MemberRole.owner, MemberRole.admin)
    if blocked:
        return blocked
    form = await request.form()
    cfg = merge_config(
        business.bot_ui_config.config if business.bot_ui_config else None,
        business.name,
    )
    cfg["bot_display_name"] = (form.get("bot_display_name") or cfg["bot_display_name"]).strip()
    cfg["nav"]["back"] = (form.get("nav_back") or cfg["nav"]["back"]).strip()
    cfg["nav"]["cancel"] = (form.get("nav_cancel") or cfg["nav"]["cancel"]).strip()
    theme = get_theme((form.get("theme_id") or cfg.get("theme_id") or "").strip())
    layout = get_layout((form.get("layout_id") or cfg.get("layout_id") or "").strip())
    cfg["theme_id"] = theme.id
    cfg["layout_id"] = layout.id
    cfg["preview_channel"] = (form.get("preview_channel") or "text").strip()
    business.theme_id = theme.id
    business.layout_id = layout.id

    flow_steps = steps_for_mode(business_mode(business))
    for step_name in flow_steps:
        text_key = f"text_{step_name}"
        if text_key in form:
            cfg["steps"].setdefault(step_name, {})
            cfg["steps"][step_name]["text"] = form.get(text_key) or cfg["steps"][step_name].get(
                "text", ""
            )

    book_label = form.get("btn_book")
    if book_label is not None:
        buttons = [{"id": "book", "label": book_label.strip() or "Записатися"}]
        order_label = form.get("btn_order")
        if order_label:
            buttons.append({"id": "order", "label": order_label.strip()})
        catalog_label = form.get("btn_catalog")
        if catalog_label:
            buttons = [{"id": "catalog", "label": catalog_label.strip() or "Каталог"}]
        cfg["steps"]["welcome"]["buttons"] = buttons

    confirm_label = form.get("btn_confirm")
    cancel_label = form.get("btn_cancel_confirm")
    if confirm_label is not None or cancel_label is not None:
        cfg["steps"]["confirm"]["buttons"] = [
            {"id": "confirm", "label": (confirm_label or "Підтвердити").strip()},
            {"id": "cancel", "label": (cancel_label or "Скасувати").strip()},
        ]

    if not business.bot_ui_config:
        db.add(BotUiConfig(business_id=business.id, config=cfg))
    else:
        business.bot_ui_config.config = cfg
        flag_modified(business.bot_ui_config, "config")
        business.bot_ui_config.version += 1

    await db.commit()
    current = form.get("current_step") or "welcome"
    flow_steps = steps_for_mode(business_mode(business))
    if current not in flow_steps:
        current = flow_steps[0]
    set_flash(request, tr("Конфігурацію бота збережено"))
    channel = "miniapp"
    return RedirectResponse(f"/app/bot-builder?step={current}&channel={channel}", status_code=302)


@router.get("/qr", response_class=HTMLResponse)
async def qr_kit_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    settings = get_settings()
    base = settings.base_url.rstrip("/")
    public_url = f"{base}/b/{business.slug}"
    miniapp_url = f"{base}/m/{business.slug}"
    bot_url = ""
    if business.bot and business.bot.username:
        bot_url = f"https://t.me/{business.bot.username.lstrip('@')}"
    tables = []
    if is_hospitality(business) and business.table_count:
        for n in range(1, min(business.table_count, 40) + 1):
            url = f"{public_url}?table={n}"
            tables.append(
                {
                    "n": n,
                    "url": url,
                    "svg": booking_qr_svg(url, scale=4),
                }
            )
    codes = [
        {
            "title": tr("Публічна сторінка"),
            "hint": tr("Запис, вітрина або меню"),
            "url": public_url,
            "svg": booking_qr_svg(public_url, scale=5),
            "download": "/app/qr.svg?kind=page",
        },
        {
            "title": "Mini App",
            "hint": tr("Telegram Mini App-вітрина"),
            "url": miniapp_url,
            "svg": booking_qr_svg(miniapp_url, scale=5),
            "download": "/app/qr.svg?kind=miniapp",
        },
    ]
    if bot_url:
        codes.append(
            {
                "title": tr("Telegram-бот"),
                "hint": f"@{business.bot.username}",
                "url": bot_url,
                "svg": booking_qr_svg(bot_url, scale=5),
                "download": "/app/qr.svg?kind=bot",
            }
        )
    return templates_for(request).TemplateResponse(
        request,
        "app_qr.html",
        base_ctx(
            request,
            user,
            business,
            codes=codes,
            tables=tables,
            public_url=public_url,
            miniapp_url=miniapp_url,
            bot_url=bot_url,
        ),
    )


@router.get("/qr.svg")
async def qr_svg_file(
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    download: int = 0,
    kind: str = "page",
    table: int = 0,
):
    settings = get_settings()
    base = settings.base_url.rstrip("/")
    if kind == "miniapp":
        url = f"{base}/m/{business.slug}"
        name = f"openslot-miniapp-{business.slug}"
    elif kind == "bot" and business.bot and business.bot.username:
        url = f"https://t.me/{business.bot.username.lstrip('@')}"
        name = f"openslot-bot-{business.slug}"
    elif kind == "table" and table:
        url = f"{base}/b/{business.slug}?table={table}"
        name = f"openslot-table-{table}-{business.slug}"
    else:
        url = f"{base}/b/{business.slug}"
        name = f"openslot-qr-{business.slug}"
    svg = booking_qr_svg(url, scale=10)
    headers = {}
    if download:
        headers["content-disposition"] = f'attachment; filename="{name}.svg"'
    return Response(content=svg, media_type="image/svg+xml", headers=headers)


@router.get("/crm", response_class=HTMLResponse)
async def crm_page(
    request: Request,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    blocked = forbid_unless(request, MemberRole.owner, MemberRole.admin)
    if blocked:
        return blocked
    ent = entitlements_for(business.subscription)
    return templates_for(request).TemplateResponse(
        request,
        "app_crm.html",
        base_ctx(
            request,
            user,
            business,
            can_crm=ent.crm,
            providers=CRM_PROVIDERS,
            crm_groups=crm_groups(),
            crm_hint=CRM_BY_ID.get(business.crm_provider or "webhook"),
        ),
    )


@router.post("/crm")
async def save_crm(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    crm_provider: str = Form("webhook"),
    crm_webhook_url: str = Form(""),
    crm_api_key: str = Form(""),
    crm_enabled: str = Form(""),
):
    blocked = forbid_unless(request, MemberRole.owner, MemberRole.admin)
    if blocked:
        return blocked
    ent = entitlements_for(business.subscription)
    want = crm_enabled == "on"
    if want and not ent.crm:
        set_flash_error(request, tr("CRM-інтеграція доступна з тарифу Pro."))
        return RedirectResponse("/app/crm", status_code=302)
    allowed = {p[0] for p in CRM_PROVIDERS}
    business.crm_provider = crm_provider if crm_provider in allowed else "webhook"
    url = crm_webhook_url.strip()[:512]
    if url.startswith(("http://", "https://")):
        try:
            check_url_shape(url)
        except UnsafeURLError as exc:
            set_flash_error(request, f"Webhook URL: {exc}")
            return RedirectResponse("/app/crm", status_code=302)
    business.crm_webhook_url = url
    if crm_api_key.strip():
        business.crm_api_key = crm_api_key.strip()[:255]
    business.crm_enabled = want
    await db.commit()
    set_flash(request, tr("Налаштування CRM збережено"))
    return RedirectResponse("/app/crm", status_code=302)
