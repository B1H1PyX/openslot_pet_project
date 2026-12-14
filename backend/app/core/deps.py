from __future__ import annotations

from typing import Annotated, Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.db.models import Business, BusinessMember, MemberRole, User
from app.db.session import get_db

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(request: Request, db: DbSession) -> Optional[User]:
    user_id = request.session.get("user_id")
    if not user_id:
        return None
    user = await db.get(User, user_id)
    # Deactivation must cut off existing sessions, not only new logins.
    if user is None or not user.is_active:
        return None
    return user


async def require_user(
    user: Annotated[Optional[User], Depends(get_current_user)],
) -> User:
    if not user:
        raise HTTPException(status_code=401, detail="Увійдіть у систему")
    return user


async def get_user_business(
    request: Request,
    db: DbSession,
    user: Annotated[User, Depends(require_user)],
) -> Business:
    from app.services.workspace import list_memberships, project_summaries

    memberships = await list_memberships(db, user.id)
    if not memberships:
        raise HTTPException(status_code=404, detail="Бізнес не знайдено")

    wanted = request.session.get("active_business_id")
    chosen: tuple[BusinessMember, Business] | None = None
    for member, business in memberships:
        if business.id == wanted:
            chosen = (member, business)
            break
    if chosen is None:
        owned = next(
            (pair for pair in memberships if pair[0].role == MemberRole.owner),
            memberships[0],
        )
        chosen = owned
        request.session["active_business_id"] = chosen[1].id

    member, _picked = chosen
    loaded = (
        await db.execute(
            select(Business)
            .where(Business.id == chosen[1].id)
            .options(
                selectinload(Business.subscription),
                selectinload(Business.referral_code),
                selectinload(Business.bot_ui_config),
                selectinload(Business.bot),
            )
        )
    ).scalar_one_or_none()
    if not loaded:
        raise HTTPException(status_code=404, detail="Бізнес не знайдено")
    request.state.membership = member
    request.state.user_projects = project_summaries(memberships, loaded.id)
    from app.services.wallet import get_or_create_wallet

    wallet = await get_or_create_wallet(db, user.id)
    request.state.wallet_balance = int(wallet.balance_uah or 0)
    return loaded


def is_admin(user: User) -> bool:
    """Platform admin: DB flag and/or ADMIN_EMAILS allow-list."""
    if getattr(user, "is_platform_admin", False):
        return True
    email = (user.email or "").strip().lower()
    return bool(email) and email in get_settings().admin_email_set


async def require_admin(
    user: Annotated[User, Depends(require_user)],
) -> User:
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Доступ лише для адміністраторів")
    return user
