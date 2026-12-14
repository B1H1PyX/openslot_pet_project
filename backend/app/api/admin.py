from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.deps import DbSession, is_admin, require_admin
from app.core.i18n import tr
from app.core.security import as_utc, utcnow
from app.core.templates_ctx import (
    STATUS_LABELS_UK,
    brand_ctx,
    pop_flash,
    set_flash,
    set_flash_error,
)
from app.core.textutil import repair_utf8_mojibake
from app.db.models import (
    Appointment,
    Bot,
    Business,
    BusinessMember,
    MemberRole,
    PaymentRecord,
    PaymentStatus,
    Product,
    Subscription,
    SubscriptionStatus,
    SupportMessage,
    User,
)
from app.services.admin_audit import record_admin_action
from app.services.billing import confirm_payment, reject_payment
from app.services.plans import PLAN_ORDER
from app.services.telegram_admin import delete_webhook_for_bot, mask_bot_token

router = APIRouter(prefix="/admin", tags=["admin"])


def _t(request: Request):
    return request.app.state.templates


def _html(request: Request, name: str, ctx: dict):
    return _t(request).TemplateResponse(request, name, ctx, headers=_content_type_utf8_headers())


def _admin_ctx(request: Request, user: User, **extra):
    # Display-safe copy of the name so templates never leak mojibake even if DB lags.
    display_name = repair_utf8_mojibake(user.full_name) or tr("Адміністратор")
    return {
        "user": user,
        "admin_display_name": display_name,
        "is_admin": True,
        "status_labels": STATUS_LABELS_UK,
        "member_roles": [r.value for r in MemberRole],
        **brand_ctx(),
        **pop_flash(request),
        **extra,
    }


def _content_type_utf8_headers() -> dict[str, str]:
    return {"Content-Type": "text/html; charset=utf-8"}


async def _subscription_status_counts(db: DbSession) -> dict[str, int]:
    counts = {s.value: 0 for s in SubscriptionStatus}
    rows = (
        await db.execute(select(Subscription.status, func.count()).group_by(Subscription.status))
    ).all()
    for status, count in rows:
        counts[status.value] = count
    return counts


def _bot_admin_view(bot: Bot | None) -> dict | None:
    if bot is None:
        return None
    return {
        "id": bot.id,
        "username": bot.username or "",
        "is_active": bool(bot.is_active),
        "webhook_mode": bool(bot.webhook_mode),
        "has_token": bool((bot.token or "").strip()),
        "token_masked": mask_bot_token(bot.token or ""),
        "has_webhook_secret": bool((bot.webhook_secret or "").strip()),
    }


@router.get("", response_class=HTMLResponse)
async def admin_home(
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    now = utcnow()
    week_ago = now - timedelta(days=7)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    soon_cutoff = now + timedelta(days=3)

    business_count = (await db.execute(select(func.count()).select_from(Business))).scalar_one()
    new_business_count = (
        await db.execute(
            select(func.count()).select_from(Business).where(Business.created_at >= week_ago)
        )
    ).scalar_one()

    user_count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    active_bots_count = (
        await db.execute(
            select(func.count()).select_from(Bot).where(Bot.is_active.is_(True), Bot.token != "")
        )
    ).scalar_one()

    status_counts = await _subscription_status_counts(db)
    attention_count = status_counts.get("past_due", 0) + status_counts.get("expired", 0)

    pending_count, pending_sum = (
        await db.execute(
            select(func.count(), func.coalesce(func.sum(PaymentRecord.amount_uah), 0)).where(
                PaymentRecord.status == PaymentStatus.pending
            )
        )
    ).one()

    confirmed_count_month, revenue_month = (
        await db.execute(
            select(func.count(), func.coalesce(func.sum(PaymentRecord.amount_uah), 0)).where(
                PaymentRecord.status == PaymentStatus.confirmed,
                PaymentRecord.paid_at >= month_start,
            )
        )
    ).one()

    total_revenue = (
        await db.execute(
            select(func.coalesce(func.sum(PaymentRecord.amount_uah), 0)).where(
                PaymentRecord.status == PaymentStatus.confirmed
            )
        )
    ).scalar_one()

    trials_ending_raw = (
        (
            await db.execute(
                select(Subscription)
                .options(selectinload(Subscription.business))
                .where(
                    Subscription.status == SubscriptionStatus.trialing,
                    Subscription.trial_ends_at <= soon_cutoff,
                )
                .order_by(Subscription.trial_ends_at.asc())
                .limit(8)
            )
        )
        .scalars()
        .all()
    )
    trials_ending = [
        {
            "business": sub.business,
            "business_id": sub.business_id,
            "days_left": max(0, int((as_utc(sub.trial_ends_at) - now).total_seconds() // 86400)),
        }
        for sub in trials_ending_raw
    ]

    recent_payments = (
        (
            await db.execute(
                select(PaymentRecord)
                .options(selectinload(PaymentRecord.business))
                .order_by(PaymentRecord.id.desc())
                .limit(6)
            )
        )
        .scalars()
        .all()
    )

    recent_businesses = (
        (
            await db.execute(
                select(Business)
                .options(selectinload(Business.subscription))
                .order_by(Business.id.desc())
                .limit(6)
            )
        )
        .scalars()
        .all()
    )

    from app.bot.support import support_bot_admin_status

    support_bot_status = support_bot_admin_status()
    support_unread = (
        await db.execute(
            select(func.count())
            .select_from(SupportMessage)
            .where(SupportMessage.is_read.is_(False))
        )
    ).scalar_one()

    return _html(
        request,
        "admin_home.html",
        _admin_ctx(
            request,
            user,
            now=now,
            business_count=business_count,
            new_business_count=new_business_count,
            user_count=user_count,
            active_bots_count=active_bots_count,
            status_counts=status_counts,
            attention_count=attention_count,
            pending_count=pending_count,
            pending_sum=pending_sum,
            confirmed_count_month=confirmed_count_month,
            revenue_month=revenue_month,
            total_revenue=total_revenue,
            trials_ending=trials_ending,
            recent_payments=recent_payments,
            recent_businesses=recent_businesses,
            support_bot=support_bot_status,
            support_unread=support_unread,
        ),
    )


@router.get("/payments", response_class=HTMLResponse)
async def payments_list(
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
    status: str = "",
):
    status_filter = status if status in {s.value for s in PaymentStatus} else ""

    query = (
        select(PaymentRecord)
        .options(
            selectinload(PaymentRecord.subscription),
            selectinload(PaymentRecord.business),
        )
        .order_by(PaymentRecord.id.desc())
    )
    if status_filter:
        query = query.where(PaymentRecord.status == PaymentStatus(status_filter))
    payments = (await db.execute(query.limit(100))).scalars().all()

    now = utcnow()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    pending_count, pending_sum = (
        await db.execute(
            select(func.count(), func.coalesce(func.sum(PaymentRecord.amount_uah), 0)).where(
                PaymentRecord.status == PaymentStatus.pending
            )
        )
    ).one()
    confirmed_count_month, revenue_month = (
        await db.execute(
            select(func.count(), func.coalesce(func.sum(PaymentRecord.amount_uah), 0)).where(
                PaymentRecord.status == PaymentStatus.confirmed,
                PaymentRecord.paid_at >= month_start,
            )
        )
    ).one()

    return _html(
        request,
        "admin_payments.html",
        _admin_ctx(
            request,
            user,
            payments=payments,
            status_filter=status_filter,
            pending_count=pending_count,
            pending_sum=pending_sum,
            confirmed_count_month=confirmed_count_month,
            revenue_month=revenue_month,
        ),
    )


@router.post("/payments/{payment_id}/confirm")
async def payments_confirm(
    payment_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    try:
        pending = await db.get(PaymentRecord, payment_id)
        if pending is not None and (pending.provider or "manual") != "manual":
            # Card orders are settled only by the signed gateway callback.
            raise ValueError(tr("Карткові платежі підтверджує лише платіжний шлюз"))
        await confirm_payment(db, payment_id, admin_user_id=user.id)
        await record_admin_action(
            db,
            admin_user_id=user.id,
            action="payment.confirm",
            entity_type="payment",
            entity_id=payment_id,
        )
        await db.commit()
        set_flash(request, tr("Платіж #{id} підтверджено", id=payment_id))
    except ValueError as e:
        await db.rollback()
        set_flash_error(request, str(e))
    return RedirectResponse("/admin/payments", status_code=302)


@router.post("/payments/{payment_id}/reject")
async def payments_reject(
    payment_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    form = await request.form()
    reason = str(form.get("reason") or "").strip()
    try:
        await reject_payment(db, payment_id, admin_user_id=user.id, reason=reason)
        await record_admin_action(
            db,
            admin_user_id=user.id,
            action="payment.reject",
            entity_type="payment",
            entity_id=payment_id,
            detail={"reason": reason},
        )
        await db.commit()
        set_flash(request, tr("Платіж #{id} відхилено", id=payment_id))
    except ValueError as e:
        await db.rollback()
        set_flash_error(request, str(e))
    return RedirectResponse("/admin/payments", status_code=302)


@router.get("/businesses", response_class=HTMLResponse)
async def businesses_list(
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
    status: str = "",
    plan: str = "",
    q: str = "",
):
    status_filter = status if status in {s.value for s in SubscriptionStatus} else ""
    plan_filter = plan if plan in PLAN_ORDER else ""
    search = q.strip()

    query = (
        select(Business).options(selectinload(Business.subscription)).order_by(Business.id.desc())
    )
    needs_sub_join = bool(status_filter or plan_filter)
    if needs_sub_join:
        query = query.join(Subscription, Subscription.business_id == Business.id)
    if status_filter:
        query = query.where(Subscription.status == SubscriptionStatus(status_filter))
    if plan_filter:
        query = query.where(Subscription.plan_code == plan_filter)
    if search:
        like = f"%{search}%"
        email_ids = (
            select(BusinessMember.business_id)
            .join(User, User.id == BusinessMember.user_id)
            .where(User.email.ilike(like))
        )
        plan_ids = select(Subscription.business_id).where(Subscription.plan_code.ilike(like))
        query = query.where(
            or_(
                Business.name.ilike(like),
                Business.slug.ilike(like),
                Business.id.in_(email_ids),
                Business.id.in_(plan_ids),
            )
        )
    businesses = (await db.execute(query.limit(150))).scalars().all()
    biz_ids = [b.id for b in businesses]
    owners_by_biz: dict[int, list[str]] = {i: [] for i in biz_ids}
    if biz_ids:
        owner_rows = (
            await db.execute(
                select(BusinessMember.business_id, User.email)
                .join(User, User.id == BusinessMember.user_id)
                .where(
                    BusinessMember.business_id.in_(biz_ids),
                    BusinessMember.role == MemberRole.owner,
                )
            )
        ).all()
        for bid, email in owner_rows:
            owners_by_biz.setdefault(bid, []).append(email)

    status_counts = await _subscription_status_counts(db)
    business_count = (await db.execute(select(func.count()).select_from(Business))).scalar_one()

    return _html(
        request,
        "admin_businesses.html",
        _admin_ctx(
            request,
            user,
            businesses=businesses,
            owners_by_biz=owners_by_biz,
            status_filter=status_filter,
            plan_filter=plan_filter,
            plan_codes=PLAN_ORDER,
            search=search,
            status_counts=status_counts,
            business_count=business_count,
        ),
    )


@router.get("/users", response_class=HTMLResponse)
async def users_list(
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
    q: str = "",
):
    search = q.strip()
    query = select(User).order_by(User.id.desc())
    if search:
        like = f"%{search}%"
        query = query.where(or_(User.email.ilike(like), User.full_name.ilike(like)))
    users = (await db.execute(query.limit(200))).scalars().all()
    rows = [
        {
            "id": u.id,
            "email": u.email,
            "full_name": repair_utf8_mojibake(u.full_name),
            "is_active": bool(u.is_active),
            "is_platform_admin": is_admin(u),
            "flag_platform_admin": bool(getattr(u, "is_platform_admin", False)),
        }
        for u in users
    ]
    return _html(
        request,
        "admin_users.html",
        _admin_ctx(request, user, users=rows, search=search),
    )


def _user_detail_redirect(user_id: int) -> RedirectResponse:
    return RedirectResponse(f"/admin/users/{user_id}", status_code=302)


@router.get("/users/{user_id}", response_class=HTMLResponse)
async def user_detail(
    user_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    target = (
        await db.execute(
            select(User)
            .options(selectinload(User.memberships).selectinload(BusinessMember.business))
            .where(User.id == user_id)
        )
    ).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")

    memberships = [
        {
            "id": m.id,
            "business_id": m.business_id,
            "business_name": m.business.name if m.business else "—",
            "business_slug": m.business.slug if m.business else "",
            "role": m.role.value,
            "business_active": bool(m.business.is_active) if m.business else False,
        }
        for m in target.memberships
    ]
    businesses = (
        (await db.execute(select(Business).order_by(Business.name.asc()).limit(300)))
        .scalars()
        .all()
    )
    return _html(
        request,
        "admin_user_detail.html",
        _admin_ctx(
            request,
            user,
            target={
                "id": target.id,
                "email": target.email,
                "full_name": repair_utf8_mojibake(target.full_name),
                "is_active": bool(target.is_active),
                "is_platform_admin": is_admin(target),
                "flag_platform_admin": bool(getattr(target, "is_platform_admin", False)),
                "env_admin": (target.email or "").lower() in get_settings().admin_email_set,
            },
            memberships=memberships,
            all_businesses=businesses,
        ),
    )


@router.post("/users/{user_id}/toggle")
async def toggle_user(
    user_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    target = await db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")
    if target.id == user.id:
        set_flash_error(request, tr("Не можна вимкнути власний акаунт"))
        return _user_detail_redirect(user_id)
    target.is_active = not target.is_active
    await record_admin_action(
        db,
        admin_user_id=user.id,
        action="user.toggle_active",
        entity_type="user",
        entity_id=target.id,
        detail={"is_active": target.is_active, "email": target.email},
    )
    await db.commit()
    set_flash(
        request,
        tr("Користувача активовано") if target.is_active else "Користувача деактивовано",
    )
    return _user_detail_redirect(user_id)


@router.post("/users/{user_id}/platform-admin")
async def toggle_platform_admin(
    user_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    """Grant/revoke DB platform-admin flag (ADMIN_EMAILS still always grants)."""
    form = await request.form()
    want = form.get("grant") == "1"
    target = await db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")
    if target.id == user.id and not want:
        set_flash_error(request, tr("Не можна зняти власний доступ адміністратора"))
        return _user_detail_redirect(user_id)
    target.is_platform_admin = want
    await record_admin_action(
        db,
        admin_user_id=user.id,
        action="user.grant_platform_admin" if want else "user.revoke_platform_admin",
        entity_type="user",
        entity_id=target.id,
        detail={"email": target.email, "is_platform_admin": want},
    )
    await db.commit()
    set_flash(
        request,
        tr("Права платформного адміна надано")
        if want
        else tr("Права платформного адміна знято (ADMIN_EMAILS лишається окремо)"),
    )
    return _user_detail_redirect(user_id)


@router.post("/users/{user_id}/memberships")
async def grant_membership(
    user_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    form = await request.form()
    try:
        business_id = int(str(form.get("business_id") or "0"))
    except ValueError:
        business_id = 0
    role_raw = str(form.get("role") or MemberRole.staff.value).strip()
    target = await db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")
    business = await db.get(Business, business_id)
    if not business:
        raise HTTPException(status_code=404, detail="Бізнес не знайдено")
    try:
        role = MemberRole(role_raw)
    except ValueError:
        set_flash_error(request, tr("Невідома роль"))
        return _user_detail_redirect(user_id)

    existing = (
        await db.execute(
            select(BusinessMember).where(
                BusinessMember.business_id == business_id,
                BusinessMember.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if existing:
        old = existing.role.value
        existing.role = role
        action = "membership.set_role"
        detail = {"role": role.value, "previous": old, "business_id": business_id}
        set_flash(request, tr("Роль оновлено → {role}", role=role.value))
    else:
        db.add(BusinessMember(business_id=business_id, user_id=user_id, role=role))
        action = "membership.grant"
        detail = {"role": role.value, "business_id": business_id}
        set_flash(request, tr("Учасника додано як {role}", role=role.value))
    await record_admin_action(
        db,
        admin_user_id=user.id,
        action=action,
        entity_type="membership",
        entity_id=user_id,
        detail=detail,
    )
    await db.commit()
    return _user_detail_redirect(user_id)


@router.post("/users/{user_id}/memberships/{member_id}/revoke")
async def revoke_membership(
    user_id: int,
    member_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    target = await db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")
    member = await db.get(BusinessMember, member_id)
    if not member or member.user_id != user_id:
        raise HTTPException(status_code=404, detail="Участь не знайдено")
    if member.role == MemberRole.owner:
        # Allow revoke only if another owner exists on that business.
        owners = (
            await db.execute(
                select(func.count())
                .select_from(BusinessMember)
                .where(
                    BusinessMember.business_id == member.business_id,
                    BusinessMember.role == MemberRole.owner,
                )
            )
        ).scalar_one()
        if int(owners or 0) <= 1:
            set_flash_error(request, tr("Не можна прибрати єдиного власника бізнесу"))
            return _user_detail_redirect(user_id)
    biz_id = member.business_id
    role = member.role.value
    await db.delete(member)
    await record_admin_action(
        db,
        admin_user_id=user.id,
        action="membership.revoke",
        entity_type="membership",
        entity_id=member_id,
        detail={"user_id": user_id, "business_id": biz_id, "role": role},
    )
    await db.commit()
    set_flash(request, tr("Участь у бізнесі скасовано"))
    return _user_detail_redirect(user_id)


@router.get("/tariffs", response_class=HTMLResponse)
async def tariffs_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    from app.services.platform import load_platform

    data = await load_platform(db)
    from app.services.billing_catalog import catalog_for_template

    return _html(
        request,
        "admin_tariffs.html",
        _admin_ctx(request, user, cfg=data, catalog_skus=catalog_for_template()),
    )


def _int(form, key: str, default: int = 0) -> int:
    raw = form.get(key)
    try:
        return int(str(raw).strip() or default)
    except (TypeError, ValueError):
        return default


@router.post("/tariffs")
async def save_tariffs(
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    from app.services.platform import save_platform

    form = await request.form()
    patch = {
        "prices": {
            "start": _int(form, "price_start", 0),
            "basic": _int(form, "price_basic", 399),
            "pro": _int(form, "price_pro", 799),
            "plus": _int(form, "price_plus", 1299),
            "business_from": _int(form, "price_business_from", 2499),
        },
        "addons": {
            "none": 0,
            "text": _int(form, "addon_text", 50),
            "miniapp": _int(form, "addon_miniapp", 150),
            "both": _int(form, "addon_both", 250),
            "crm": _int(form, "addon_crm", 50),
            "email": _int(form, "addon_email", 30),
        },
        "limits": {
            "start_max_services": _int(form, "start_max_services", 1),
            "basic_max_services": _int(form, "basic_max_services", 5),
            "pro_max_services": _int(form, "pro_max_services", 15),
            "plus_max_services": _int(form, "plus_max_services", 40),
            "business_max_services": _int(form, "business_max_services", 200),
            "start_max_products": _int(form, "start_max_products", 8),
            "basic_max_products": _int(form, "basic_max_products", 40),
            "pro_max_products": _int(form, "pro_max_products", 150),
            "plus_max_products": _int(form, "plus_max_products", 400),
            "business_max_products": _int(form, "business_max_products", 2000),
            "start_max_projects": _int(form, "start_max_projects", 1),
            "basic_max_projects": _int(form, "basic_max_projects", 1),
            "pro_max_projects": _int(form, "pro_max_projects", 2),
            "plus_max_projects": _int(form, "plus_max_projects", 5),
            "business_max_projects": _int(form, "business_max_projects", 20),
            "start_max_members": _int(form, "start_max_members", 1),
            "basic_max_members": _int(form, "basic_max_members", 1),
            "pro_max_members": _int(form, "pro_max_members", 3),
            "plus_max_members": _int(form, "plus_max_members", 6),
            "business_max_members": _int(form, "business_max_members", 21),
        },
        "trial_days": _int(form, "trial_days", 14),
        "referral_trial_days": _int(form, "referral_trial_days", 30),
        "annual_months_free": _int(form, "annual_months_free", 2),
        "wallet": {
            "signup_bonus_uah": _int(form, "signup_bonus_uah", 100),
            "referral_referrer_bonus_uah": _int(form, "referral_referrer_bonus_uah", 50),
            "referral_referee_bonus_uah": _int(form, "referral_referee_bonus_uah", 50),
        },
        "builder": {
            "min_price": _int(form, "builder_min_price", 199),
            "limit_steps": {
                "staff": {
                    "floor": 1,
                    "step": 1,
                    "price": _int(form, "builder_step_staff", 50),
                    "max": 21,
                },
                "catalog": {
                    "floor": 5,
                    "step": 5,
                    "price": _int(form, "builder_step_catalog", 20),
                    "max": 200,
                },
                "volume": {
                    "floor": 50,
                    "step": 50,
                    "price": _int(form, "builder_step_volume", 30),
                    "max": 2000,
                },
            },
            "modules": {
                "miniapp": _int(form, "builder_mod_miniapp", 150),
                "both": _int(form, "builder_mod_both", 250),
                "crm": _int(form, "builder_mod_crm", 50),
                "email": _int(form, "builder_mod_email", 30),
                "reminders": _int(form, "builder_mod_reminders", 20),
                "reviews": _int(form, "builder_mod_reviews", 20),
                "waitlist": _int(form, "builder_mod_waitlist", 20),
                "remove_branding": _int(form, "builder_mod_remove_branding", 40),
            },
        },
    }
    from app.services.billing_catalog import DEFAULT_SKUS

    prices = {}
    units = {}
    disabled = []
    has_enable_fields = any(str(key).startswith("sku_enabled_") for key in form)
    for sku in DEFAULT_SKUS:
        prices[sku.code] = _int(form, f"sku_price_{sku.code}", sku.default_price_uah)
        units[sku.code] = _int(form, f"sku_unit_{sku.code}", sku.unit_size)
        if has_enable_fields and form.get(f"sku_enabled_{sku.code}") != "on":
            disabled.append(sku.code)
    patch["catalog"] = {"prices": prices, "units": units, "disabled": disabled}
    await save_platform(db, patch)
    await db.commit()
    set_flash(request, tr("Тарифи й доплати збережено — нові ціни одразу на /pricing"))
    return RedirectResponse("/admin/tariffs", status_code=302)


@router.get("/acquiring", response_class=HTMLResponse)
async def acquiring_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    from app.services.acquiring import PROVIDER_LABELS, acquiring_state
    from app.services.platform import load_platform

    await load_platform(db)
    return _html(
        request,
        "admin_acquiring.html",
        _admin_ctx(
            request,
            user,
            acquiring=acquiring_state(),
            providers=PROVIDER_LABELS,
        ),
    )


@router.post("/acquiring")
async def save_acquiring(
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    from app.services.platform import cached_platform, save_platform

    form = await request.form()
    current = cached_platform().get("acquiring") or {}
    liqpay_private = (form.get("liqpay_private_key") or "").strip() or (
        current.get("liqpay_private_key") or ""
    )
    mono_token = (form.get("mono_token") or "").strip() or (current.get("mono_token") or "")
    provider = (form.get("provider") or "manual").strip()
    if provider not in {"sandbox", "manual", "liqpay", "monopay"}:
        provider = "manual"
    patch = {
        "payment_instructions": (form.get("payment_instructions") or "").strip(),
        "acquiring": {
            "provider": provider,
            "enabled": form.get("enabled") == "on",
            "liqpay_public_key": (form.get("liqpay_public_key") or "").strip(),
            "liqpay_private_key": liqpay_private,
            "mono_token": mono_token,
        },
    }
    await save_platform(db, patch)
    await db.commit()
    set_flash(request, tr("Еквайринг збережено"))
    return RedirectResponse("/admin/acquiring", status_code=302)


@router.get("/settings", response_class=HTMLResponse)
async def admin_settings(
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    from app.services.platform import load_platform

    data = await load_platform(db)
    return _html(
        request,
        "admin_settings.html",
        _admin_ctx(request, user, cfg=data),
    )


@router.post("/settings")
async def save_admin_settings(
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    from app.services.platform import save_platform

    form = await request.form()
    username = (form.get("support_telegram_username") or "").strip().lstrip("@")
    contact_telegram = f"https://t.me/{username}" if username else ""
    await save_platform(
        db,
        {
            "contact_email": (form.get("contact_email") or "").strip(),
            "support_telegram_username": username,
            "contact_telegram": contact_telegram or (form.get("contact_telegram") or "").strip(),
            "payment_instructions": (form.get("payment_instructions") or "").strip(),
        },
    )
    await db.commit()
    set_flash(request, tr("Налаштування платформи збережено"))
    return RedirectResponse("/admin/settings", status_code=302)


@router.get("/support", response_class=HTMLResponse)
async def support_inbox(
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    """Platform-admin only support inbox (tenants receive 403 via require_admin)."""
    rows = (
        (await db.execute(select(SupportMessage).order_by(SupportMessage.id.desc()).limit(100)))
        .scalars()
        .all()
    )
    from app.bot.support import support_bot_admin_status

    return _html(
        request,
        "admin_support.html",
        _admin_ctx(
            request,
            user,
            messages=rows,
            support_bot=support_bot_admin_status(),
        ),
    )


@router.post("/support/{message_id}/read")
async def support_mark_read(
    message_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    row = await db.get(SupportMessage, message_id)
    if row:
        row.is_read = True
        await db.commit()
        set_flash(request, tr("Повідомлення позначено прочитаним"))
    return RedirectResponse("/admin/support", status_code=302)


@router.get("/businesses/{business_id}", response_class=HTMLResponse)
async def business_detail(
    business_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    business = (
        await db.execute(
            select(Business)
            .options(
                selectinload(Business.subscription),
                selectinload(Business.bot),
                selectinload(Business.members).selectinload(BusinessMember.user),
            )
            .where(Business.id == business_id)
        )
    ).scalar_one_or_none()
    if not business:
        raise HTTPException(status_code=404, detail="Бізнес не знайдено")
    from app.services.addons import CHANNEL_LABELS, CHANNEL_ORDER

    products_count = (
        await db.execute(
            select(func.count()).select_from(Product).where(Product.business_id == business_id)
        )
    ).scalar_one()
    appointments_count = (
        await db.execute(
            select(func.count())
            .select_from(Appointment)
            .where(Appointment.business_id == business_id)
        )
    ).scalar_one()

    owners = [m.user for m in business.members if m.role == MemberRole.owner and m.user is not None]
    member_emails = [
        {"email": m.user.email, "role": m.role.value, "name": m.user.full_name or ""}
        for m in business.members
        if m.user is not None
    ]

    return _html(
        request,
        "admin_business_detail.html",
        _admin_ctx(
            request,
            user,
            biz=business,
            bot_view=_bot_admin_view(business.bot),
            plan_codes=PLAN_ORDER,
            channels=CHANNEL_ORDER,
            channel_labels=CHANNEL_LABELS,
            statuses=[s.value for s in SubscriptionStatus],
            products_count=products_count,
            appointments_count=appointments_count,
            owners=owners,
            member_emails=member_emails,
        ),
    )


@router.post("/businesses/{business_id}")
async def save_business_admin(
    business_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    from app.services.addons import normalize_bot_channel
    from app.services.plans import normalize_plan_code

    form = await request.form()
    plan_code = str(form.get("plan_code") or "")
    status = str(form.get("status") or "")
    bot_channel = str(form.get("bot_channel") or "none")
    is_active = form.get("is_active") == "on"
    crm_enabled = form.get("crm_enabled") == "on"
    require_channel_sub = form.get("require_channel_sub") == "on"

    business = (
        await db.execute(
            select(Business)
            .options(selectinload(Business.subscription))
            .where(Business.id == business_id)
        )
    ).scalar_one_or_none()
    if not business:
        raise HTTPException(status_code=404, detail="Бізнес не знайдено")
    prev_active = bool(business.is_active)
    business.is_active = is_active
    # Simple per-business toggles (not a full feature-flag system).
    business.crm_enabled = crm_enabled
    business.require_channel_sub = require_channel_sub
    sub = business.subscription
    if sub:
        sub.plan_code = normalize_plan_code(plan_code or sub.plan_code)
        if status in {s.value for s in SubscriptionStatus}:
            sub.status = SubscriptionStatus(status)
        sub.bot_channel = normalize_bot_channel(bot_channel)
    await record_admin_action(
        db,
        admin_user_id=user.id,
        action="business.update",
        entity_type="business",
        entity_id=business_id,
        detail={
            "is_active": is_active,
            "was_active": prev_active,
            "plan_code": plan_code,
            "status": status,
        },
    )
    await db.commit()
    set_flash(request, tr("Бізнес оновлено"))
    return RedirectResponse(f"/admin/businesses/{business_id}", status_code=302)


@router.post("/businesses/{business_id}/disconnect-bot")
async def disconnect_business_bot(
    business_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_admin),
):
    """Force-clear bot token/webhook so the tenant bot stops receiving updates."""
    business = (
        await db.execute(
            select(Business).options(selectinload(Business.bot)).where(Business.id == business_id)
        )
    ).scalar_one_or_none()
    if not business:
        raise HTTPException(status_code=404, detail="Бізнес не знайдено")

    bot = business.bot
    if not bot:
        set_flash(request, tr("У цього бізнесу немає бота"))
        return RedirectResponse(f"/admin/businesses/{business_id}", status_code=302)

    old_token = (bot.token or "").strip()
    masked = mask_bot_token(old_token) if old_token else ""
    if old_token:
        await delete_webhook_for_bot(old_token)

    bot.token = ""
    bot.username = ""
    bot.is_active = False
    bot.webhook_mode = False
    bot.webhook_secret = ""
    await record_admin_action(
        db,
        admin_user_id=user.id,
        action="bot.disconnect",
        entity_type="business",
        entity_id=business_id,
        detail={"token_masked": masked, "bot_id": bot.id},
    )
    await db.commit()
    set_flash(request, tr("Бота відключено: токен і вебхук очищено"))
    return RedirectResponse(f"/admin/businesses/{business_id}", status_code=302)
