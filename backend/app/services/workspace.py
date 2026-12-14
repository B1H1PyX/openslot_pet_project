"""Owned projects, team seats, and invites."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.i18n import tr
from app.db.models import (
    Business,
    BusinessInvite,
    BusinessMember,
    MemberRole,
    User,
    gen_invite_token,
)
from app.services.onboarding import create_business_for_user
from app.services.plans import entitlements_for, get_plan
from app.services.vertical import coerce_launchable_mode

ROLE_LABELS = {
    MemberRole.owner.value: "Власник",
    MemberRole.admin.value: "Адміністратор",
    MemberRole.staff.value: "Співробітник",
}

INVITE_ROLES = (MemberRole.admin, MemberRole.staff)

TYPE_BY_MODE = {
    "appointments": "beauty",
    "shop": "clothing",
    "hospitality": "cafe",
}


class WorkspaceError(ValueError):
    pass


def role_value(role: MemberRole | str | None) -> str:
    if isinstance(role, MemberRole):
        return role.value
    return (role or MemberRole.owner.value).strip() or MemberRole.owner.value


def role_label(role: MemberRole | str | None) -> str:
    return ROLE_LABELS.get(role_value(role), "Учасник")


async def list_memberships(db: AsyncSession, user_id: int) -> list[tuple[BusinessMember, Business]]:
    rows = (
        await db.execute(
            select(BusinessMember, Business)
            .join(Business, Business.id == BusinessMember.business_id)
            .where(BusinessMember.user_id == user_id)
            .order_by(Business.name, Business.id)
        )
    ).all()
    return [(member, business) for member, business in rows]


def project_summaries(
    memberships: list[tuple[BusinessMember, Business]], current_id: int | None
) -> list[dict]:
    return [
        {
            "id": business.id,
            "name": business.name,
            "role": role_value(member.role),
            "role_label": role_label(member.role),
            "is_current": business.id == current_id,
            "mode": business.mode,
        }
        for member, business in memberships
    ]


async def owned_project_count(db: AsyncSession, user_id: int) -> int:
    return int(
        (
            await db.execute(
                select(func.count())
                .select_from(BusinessMember)
                .where(
                    BusinessMember.user_id == user_id,
                    BusinessMember.role == MemberRole.owner,
                )
            )
        ).scalar_one()
        or 0
    )


async def best_owned_plan(db: AsyncSession, user_id: int):
    from app.services.wallet import get_or_create_wallet

    rows = (
        (
            await db.execute(
                select(Business)
                .join(BusinessMember)
                .where(
                    BusinessMember.user_id == user_id,
                    BusinessMember.role == MemberRole.owner,
                )
                .options(selectinload(Business.subscription))
            )
        )
        .scalars()
        .all()
    )
    wallet = await get_or_create_wallet(db, user_id)
    best = get_plan("start")
    for business in rows:
        ent = entitlements_for(business.subscription, account_qty=wallet.account_addons)
        if ent.max_projects > best.max_projects:
            best = ent
    return best


async def can_create_project(db: AsyncSession, user_id: int) -> tuple[bool, str]:
    plan = await best_owned_plan(db, user_id)
    count = await owned_project_count(db, user_id)
    if count >= plan.max_projects:
        return (
            False,
            tr(
                "Зараз доступний 1 проєкт. Додайте аддон «Додатковий проєкт» у «Підписка»."
                if plan.max_projects == 1
                else "Зараз доступно проєктів: {n}. Додайте аддон «Додатковий проєкт» у «Підписка».",
                n=plan.max_projects,
            ),
        )
    return True, ""


async def create_project(
    db: AsyncSession,
    user: User,
    *,
    name: str,
    mode: str = "appointments",
) -> Business:
    clean = (name or "").strip()
    if not clean:
        raise WorkspaceError(tr("Вкажіть назву проєкту"))
    ok, message = await can_create_project(db, user.id)
    if not ok:
        raise WorkspaceError(message)
    chosen = coerce_launchable_mode(mode)
    return await create_business_for_user(
        db,
        user,
        name=clean[:255],
        business_type=TYPE_BY_MODE.get(chosen, "beauty"),
        mode=chosen,
    )


async def seat_count(db: AsyncSession, business_id: int) -> int:
    members = int(
        (
            await db.execute(
                select(func.count())
                .select_from(BusinessMember)
                .where(BusinessMember.business_id == business_id)
            )
        ).scalar_one()
        or 0
    )
    pending = int(
        (
            await db.execute(
                select(func.count())
                .select_from(BusinessInvite)
                .where(BusinessInvite.business_id == business_id)
            )
        ).scalar_one()
        or 0
    )
    return members + pending


async def invite_member(
    db: AsyncSession,
    *,
    business: Business,
    invited_by: User,
    email: str,
    role: str,
) -> str:
    address = (email or "").strip().lower()
    if not address or "@" not in address:
        raise WorkspaceError(tr("Вкажіть email колеги"))
    if address == (invited_by.email or "").strip().lower():
        raise WorkspaceError(tr("Це вже ваш акаунт"))
    try:
        chosen = MemberRole(role)
    except ValueError as exc:
        raise WorkspaceError(tr("Оберіть роль: адміністратор або співробітник")) from exc
    if chosen not in INVITE_ROLES:
        raise WorkspaceError(tr("Власника не запрошують — він створює проєкт"))

    ent = entitlements_for(business.subscription)
    if ent.max_members <= 1:
        raise WorkspaceError(
            tr(
                "Команда недоступна на безкоштовній збірці. "
                "Додайте аддон «Місце в команді» у «Підписка»."
            )
        )
    if await seat_count(db, business.id) >= ent.max_members:
        raise WorkspaceError(
            tr(
                "Ліміт команди: {n} людей. Додайте ще місця в «Підписка» або приберіть когось.",
                n=ent.max_members,
            )
        )

    existing_user = (
        await db.execute(select(User).where(User.email == address))
    ).scalar_one_or_none()
    if existing_user:
        already = (
            await db.execute(
                select(BusinessMember).where(
                    BusinessMember.business_id == business.id,
                    BusinessMember.user_id == existing_user.id,
                )
            )
        ).scalar_one_or_none()
        if already:
            raise WorkspaceError(tr("Ця людина вже в проєкті"))
        db.add(
            BusinessMember(
                business_id=business.id,
                user_id=existing_user.id,
                role=chosen,
            )
        )
        await db.flush()
        return "added"

    pending = (
        await db.execute(
            select(BusinessInvite).where(
                BusinessInvite.business_id == business.id,
                BusinessInvite.email == address,
            )
        )
    ).scalar_one_or_none()
    if pending:
        return "pending"
    db.add(
        BusinessInvite(
            business_id=business.id,
            email=address,
            role=chosen,
            token=gen_invite_token(),
            invited_by_user_id=invited_by.id,
        )
    )
    await db.flush()
    return "invited"


async def get_invite_by_token(db: AsyncSession, token: str) -> BusinessInvite | None:
    clean = (token or "").strip()
    if not clean:
        return None
    return (
        await db.execute(
            select(BusinessInvite)
            .where(BusinessInvite.token == clean)
            .options(selectinload(BusinessInvite.business))
        )
    ).scalar_one_or_none()


async def accept_invite(db: AsyncSession, *, token: str, user: User) -> Business:
    invite = await get_invite_by_token(db, token)
    if not invite:
        raise WorkspaceError(tr("Запрошення недійсне або вже використане"))
    if invite.email != (user.email or "").strip().lower():
        raise WorkspaceError(tr("Це запрошення надіслане на іншу пошту"))
    already = (
        await db.execute(
            select(BusinessMember).where(
                BusinessMember.business_id == invite.business_id,
                BusinessMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if not already:
        db.add(
            BusinessMember(
                business_id=invite.business_id,
                user_id=user.id,
                role=invite.role,
            )
        )
    business_id = invite.business_id
    await db.delete(invite)
    await db.flush()
    business = await db.get(Business, business_id)
    if not business:
        raise WorkspaceError(tr("Проєкт не знайдено"))
    return business


async def list_team(db: AsyncSession, business_id: int) -> list[BusinessMember]:
    return list(
        (
            await db.execute(
                select(BusinessMember)
                .where(BusinessMember.business_id == business_id)
                .options(selectinload(BusinessMember.user))
                .order_by(BusinessMember.id)
            )
        )
        .scalars()
        .all()
    )


async def list_invites(db: AsyncSession, business_id: int) -> list[BusinessInvite]:
    return list(
        (
            await db.execute(
                select(BusinessInvite)
                .where(BusinessInvite.business_id == business_id)
                .order_by(BusinessInvite.id.desc())
            )
        )
        .scalars()
        .all()
    )


async def remove_member(db: AsyncSession, *, business_id: int, member_id: int) -> None:
    member = await db.get(BusinessMember, member_id)
    if not member or member.business_id != business_id:
        raise WorkspaceError(tr("Учасника не знайдено"))
    if member.role == MemberRole.owner:
        raise WorkspaceError(tr("Власника не можна прибрати"))
    await db.delete(member)
    await db.flush()
