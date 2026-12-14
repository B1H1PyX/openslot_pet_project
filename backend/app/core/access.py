"""Project-role and add-on gates for cabinet routes (single place)."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import RedirectResponse

from app.core.i18n import tr
from app.core.templates_ctx import set_flash_error
from app.db.models import MemberRole
from app.services.addons import has_builtin_crm


def current_member_role(request: Request) -> MemberRole:
    membership = getattr(request.state, "membership", None)
    if membership is None:
        return MemberRole.owner
    role = membership.role
    if isinstance(role, MemberRole):
        return role
    try:
        return MemberRole(role)
    except ValueError:
        return MemberRole.owner


def forbid_unless(request: Request, *roles: MemberRole) -> RedirectResponse | None:
    if current_member_role(request) in roles:
        return None
    set_flash_error(request, tr("Недостатньо прав у цьому проєкті"))
    return RedirectResponse("/app", status_code=302)


def crm_addon_or_redirect(request: Request, business) -> RedirectResponse | None:
    if has_builtin_crm(business.subscription):
        return None
    set_flash_error(
        request,
        tr(
            "OpenSlot CRM — аддон +50 грн/міс. Увімкніть його в «Підписка» або користуйтесь інтеграцією."
        ),
    )
    return RedirectResponse("/app/billing", status_code=302)
