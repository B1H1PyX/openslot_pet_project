"""Project switcher, extra businesses, and team invites."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.api.cabinet_ctx import base_ctx as _base_ctx
from app.core.access import forbid_unless
from app.core.deps import DbSession, get_user_business, require_user
from app.core.http import templates_for as _t
from app.core.i18n import tr
from app.core.templates_ctx import set_flash, set_flash_error
from app.db.models import MemberRole, User
from app.services.plans import entitlements_for
from app.services.vertical import (
    COMING_SOON_MODE_MESSAGE,
    MODE_CHOICES,
    coerce_launchable_mode,
    is_mode_launchable,
)
from app.services.workspace import (
    ROLE_LABELS,
    WorkspaceError,
    can_create_project,
    create_project,
    invite_member,
    list_invites,
    list_memberships,
    list_team,
    owned_project_count,
    remove_member,
    seat_count,
)

router = APIRouter(prefix="/app", tags=["workspace"])


@router.get("/projects", response_class=HTMLResponse)
async def projects_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    memberships = await list_memberships(db, user.id)
    allowed, limit_message = await can_create_project(db, user.id)
    owned = await owned_project_count(db, user.id)
    project_rows = [
        {
            "id": item.id,
            "name": item.name,
            "role_label": ROLE_LABELS.get(
                member.role.value if hasattr(member.role, "value") else str(member.role),
                tr("Учасник"),
            ),
            "is_current": item.id == business.id,
        }
        for member, item in memberships
    ]
    return _t(request).TemplateResponse(
        request,
        "app_projects.html",
        _base_ctx(
            request,
            user,
            business,
            project_rows=project_rows,
            role_labels=ROLE_LABELS,
            can_create=allowed,
            limit_message=limit_message,
            owned_count=owned,
            mode_choices=MODE_CHOICES,
        ),
    )


@router.post("/projects")
async def projects_create(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    name: str = Form(""),
    mode: str = Form("appointments"),
):
    wanted = coerce_launchable_mode(mode)
    soon_note = not is_mode_launchable(mode)
    try:
        created = await create_project(db, user, name=name, mode=wanted)
        await db.commit()
    except WorkspaceError as exc:
        set_flash_error(request, str(exc))
        return RedirectResponse("/app/projects", status_code=302)
    request.session["active_business_id"] = created.id
    if soon_note:
        set_flash(
            request,
            tr(
                "Проєкт «{name}» створено як онлайн-запис. {note}",
                name=created.name,
                note=tr(COMING_SOON_MODE_MESSAGE),
            ),
        )
    else:
        set_flash(request, tr("Проєкт «{name}» створено — ви зараз у ньому", name=created.name))
    return RedirectResponse("/app", status_code=302)


@router.post("/projects/switch")
async def projects_switch(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business_id: int = Form(...),
):
    memberships = await list_memberships(db, user.id)
    allowed = {item.id for _member, item in memberships}
    if business_id not in allowed:
        set_flash_error(request, tr("Немає доступу до цього проєкту"))
        return RedirectResponse("/app/projects", status_code=302)
    request.session["active_business_id"] = business_id
    name = next(item.name for _member, item in memberships if item.id == business_id)
    set_flash(request, tr("Відкрито проєкт «{name}»", name=name))
    return RedirectResponse("/app", status_code=302)


@router.get("/team", response_class=HTMLResponse)
async def team_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    members = await list_team(db, business.id)
    invites = await list_invites(db, business.id)
    ent = entitlements_for(business.subscription)
    used = await seat_count(db, business.id)
    return _t(request).TemplateResponse(
        request,
        "app_team.html",
        _base_ctx(
            request,
            user,
            business,
            members=members,
            invites=invites,
            role_labels=ROLE_LABELS,
            max_members=ent.max_members,
            used_seats=used,
            can_invite=ent.max_members > 1,
            invite_roles=(
                (MemberRole.admin.value, ROLE_LABELS[MemberRole.admin.value]),
                (MemberRole.staff.value, ROLE_LABELS[MemberRole.staff.value]),
            ),
        ),
    )


@router.post("/team")
async def team_invite(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    email: str = Form(""),
    role: str = Form("staff"),
):
    blocked = forbid_unless(request, MemberRole.owner, MemberRole.admin)
    if blocked:
        return blocked
    try:
        result = await invite_member(db, business=business, invited_by=user, email=email, role=role)
        await db.commit()
    except WorkspaceError as exc:
        set_flash_error(request, str(exc))
        return RedirectResponse("/app/team", status_code=302)
    if result == "added":
        set_flash(request, tr("Людину додано в проєкт — нехай увійде зі своєю поштою"))
    else:
        set_flash(
            request,
            tr("Запрошення створено. Надішліть колезі посилання зі сторінки «Команда»."),
        )
    return RedirectResponse("/app/team", status_code=302)


@router.post("/team/{member_id}/remove")
async def team_remove(
    member_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    blocked = forbid_unless(request, MemberRole.owner)
    if blocked:
        return blocked
    try:
        await remove_member(db, business_id=business.id, member_id=member_id)
        await db.commit()
    except WorkspaceError as exc:
        set_flash_error(request, str(exc))
        return RedirectResponse("/app/team", status_code=302)
    set_flash(request, tr("Учасника прибрано з проєкту"))
    return RedirectResponse("/app/team", status_code=302)
