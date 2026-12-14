"""Cabinet template context and sidebar navigation."""

from __future__ import annotations

from fastapi import Request

from app.core.deps import is_admin
from app.core.i18n import tr
from app.core.templates_ctx import STATUS_LABELS_UK, STEP_LABELS_UK, brand_ctx, pop_flash
from app.db.models import MemberRole, User
from app.services.addons import has_builtin_crm, has_miniapp, has_text_bot
from app.services.vertical import (
    business_mode,
    catalog_noun,
    has_bookings,
    has_catalog,
    is_hospitality,
    is_shop,
)
from app.services.workspace import role_label, role_value


def nav_groups(business, path: str, role: str = "owner") -> list[dict]:
    """Sidebar links with plain labels for non-tech owners, in the request language."""
    can_manage = role in {MemberRole.owner.value, MemberRole.admin.value}
    is_owner = role == MemberRole.owner.value
    groups: list[dict] = [
        {
            "label": tr("Головне"),
            "links": (
                (tr("Головна"), "/app", path == "/app" or path == "/app/"),
                (tr("Проєкти"), "/app/projects", path.startswith("/app/projects")),
            ),
        }
    ]
    ops = []
    if has_bookings(business):
        ops.append((tr("Записи"), "/app/appointments", path.startswith("/app/appointments")))
    if has_catalog(business):
        ops.append((tr("Замовлення"), "/app/orders", path.startswith("/app/orders")))
    if has_bookings(business):
        ops.append((tr("Послуги"), "/app/services", path.startswith("/app/services")))
    if has_catalog(business):
        ops.append(
            (
                tr("Меню") if is_hospitality(business) else tr("Товари"),
                "/app/products",
                path.startswith("/app/products"),
            )
        )
    if ops:
        groups.append({"label": tr("Робота"), "links": tuple(ops)})

    client_links = [(tr("Клієнти"), "/app/customers", path.startswith("/app/customers"))]
    if can_manage:
        client_links.append(
            (tr("Звʼязки"), "/app/crm", path == "/app/crm" or path.startswith("/app/crm/"))
        )
    groups.append({"label": tr("Клієнти"), "links": tuple(client_links)})

    channel_links = [(tr("QR"), "/app/qr", path.startswith("/app/qr"))]
    if can_manage:
        channel_links = [
            (tr("Бот"), "/app/bot-builder", path.startswith("/app/bot-builder")),
            (tr("Telegram"), "/app/bot", path == "/app/bot"),
            (tr("QR"), "/app/qr", path.startswith("/app/qr")),
            (tr("Шаблони"), "/app/templates", path.startswith("/app/templates")),
        ]
    groups.append({"label": tr("Бот"), "links": tuple(channel_links)})

    growth = [(tr("Відгуки"), "/app/reviews", path.startswith("/app/reviews"))]
    if has_bookings(business):
        growth.append((tr("Портфоліо"), "/app/portfolio", path.startswith("/app/portfolio")))
        growth.append((tr("Черга"), "/app/waitlist", path.startswith("/app/waitlist")))
    if is_owner:
        growth.append((tr("Реферали"), "/app/referrals", path.startswith("/app/referrals")))
    groups.append({"label": tr("Більше"), "links": tuple(growth)})

    settings_links = []
    if has_bookings(business):
        settings_links.append((tr("Графік"), "/app/schedule", path.startswith("/app/schedule")))
        settings_links.append((tr("Блоки"), "/app/blocks", path.startswith("/app/blocks")))
    elif has_catalog(business):
        settings_links.append((tr("Графік"), "/app/schedule", path.startswith("/app/schedule")))
    settings_links.append((tr("Команда"), "/app/team", path.startswith("/app/team")))
    if is_owner:
        settings_links.append(
            (
                tr("Підписка"),
                "/app/billing/builder",
                path.startswith("/app/billing"),
            )
        )
    if can_manage:
        settings_links.append(
            (tr("Налаштування"), "/app/settings", path.startswith("/app/settings"))
        )
    groups.append({"label": tr("Налаштування"), "links": tuple(settings_links)})
    return groups


def base_ctx(request: Request, user: User, business, **extra):
    mode = business_mode(business)
    membership = getattr(request.state, "membership", None)
    role = role_value(membership.role if membership is not None else MemberRole.owner)
    projects = getattr(request.state, "user_projects", []) or []
    return {
        "user": user,
        "business": business,
        "is_admin": is_admin(user),
        "status_labels": STATUS_LABELS_UK,
        "step_labels": STEP_LABELS_UK,
        "mode": mode,
        "is_shop": is_shop(business),
        "is_hospitality": is_hospitality(business),
        "has_catalog": has_catalog(business),
        "has_bookings": has_bookings(business),
        "catalog_noun": catalog_noun(business),
        "has_text_bot": has_text_bot(business.subscription),
        "has_miniapp": has_miniapp(business.subscription),
        "has_builtin_crm": has_builtin_crm(business.subscription),
        "member_role": role,
        "member_role_label": tr(role_label(role)),
        "can_manage_billing": role == MemberRole.owner.value,
        "can_manage_team": role in {MemberRole.owner.value, MemberRole.admin.value},
        "can_edit_settings": role in {MemberRole.owner.value, MemberRole.admin.value},
        "user_projects": projects,
        "nav_groups": nav_groups(business, request.url.path, role=role),
        "wallet_balance": getattr(request.state, "wallet_balance", None),
        **brand_ctx(),
        **pop_flash(request),
        **extra,
    }
