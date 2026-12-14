"""Cabinet HTTP: reviews, portfolio, waitlist, referrals."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.cabinet_ctx import base_ctx
from app.core.access import forbid_unless
from app.core.config import get_settings
from app.core.deps import DbSession, get_user_business, require_user
from app.core.http import templates_for
from app.core.i18n import tr
from app.core.templates_ctx import set_flash, set_flash_error
from app.db.models import (
    MemberRole,
    PortfolioImage,
    Review,
    ReviewStatus,
    User,
    WaitlistEntry,
    WaitlistStatus,
)
from app.services.plans import entitlements_for
from app.services.reviews import rating_summary
from app.services.service_images import (
    delete_service_image_file,
    public_image_url,
    save_portfolio_image,
)

router = APIRouter(tags=["growth"])


@router.get("/reviews", response_class=HTMLResponse)
async def reviews_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    reviews = (
        (
            await db.execute(
                select(Review)
                .where(Review.business_id == business.id)
                .order_by(Review.created_at.desc(), Review.id.desc())
                .limit(200)
            )
        )
        .scalars()
        .all()
    )
    ent = entitlements_for(business.subscription)
    settings = get_settings()
    return templates_for(request).TemplateResponse(
        request,
        "app_reviews.html",
        base_ctx(
            request,
            user,
            business,
            reviews=reviews,
            can_reviews=ent.reviews,
            rating=await rating_summary(db, business.id),
            review_link=f"{settings.base_url.rstrip('/')}/b/{business.slug}#reviews",
        ),
    )


@router.post("/reviews/{review_id}/status")
async def set_review_status(
    review_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    status: str = Form(...),
):
    review = await db.get(Review, review_id)
    allowed = {s.value for s in ReviewStatus}
    if not review or review.business_id != business.id:
        set_flash_error(request, tr("Відгук не знайдено"))
    elif status not in allowed:
        set_flash_error(request, tr("Невірний статус відгука"))
    elif (
        status == ReviewStatus.published.value
        and not entitlements_for(business.subscription).reviews
    ):
        set_flash_error(request, tr("Публікація відгуків доступна з тарифу Basic"))
    else:
        review.status = ReviewStatus(status)
        await db.commit()
        set_flash(
            request,
            tr("Відгук опубліковано")
            if status == ReviewStatus.published.value
            else tr("Відгук прихований"),
        )
    return RedirectResponse("/app/reviews", status_code=302)


@router.post("/reviews/{review_id}/reply")
async def reply_to_review(
    review_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    owner_reply: str = Form(""),
):
    review = await db.get(Review, review_id)
    if not review or review.business_id != business.id:
        set_flash_error(request, tr("Відгук не знайдено"))
    else:
        review.owner_reply = owner_reply.strip()[:1000]
        await db.commit()
        set_flash(request, tr("Відповідь збережено"))
    return RedirectResponse("/app/reviews", status_code=302)


@router.post("/reviews/{review_id}/delete")
async def delete_review(
    review_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    review = await db.get(Review, review_id)
    if not review or review.business_id != business.id:
        set_flash_error(request, tr("Відгук не знайдено"))
    else:
        await db.delete(review)
        await db.commit()
        set_flash(request, tr("Відгук видалено"))
    return RedirectResponse("/app/reviews", status_code=302)


@router.get("/portfolio", response_class=HTMLResponse)
async def portfolio_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    images = (
        (
            await db.execute(
                select(PortfolioImage)
                .where(PortfolioImage.business_id == business.id)
                .order_by(PortfolioImage.sort_order, PortfolioImage.id)
            )
        )
        .scalars()
        .all()
    )
    ent = entitlements_for(business.subscription)
    settings = get_settings()
    return templates_for(request).TemplateResponse(
        request,
        "app_portfolio.html",
        base_ctx(
            request,
            user,
            business,
            images=images,
            portfolio_limit=ent.portfolio_limit,
            max_image_mb=settings.max_service_image_mb,
            public_image_url=public_image_url,
        ),
    )


@router.post("/portfolio")
async def upload_portfolio_image(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    caption: str = Form(""),
    image: UploadFile | None = File(None),
):
    ent = entitlements_for(business.subscription)
    if ent.portfolio_limit <= 0:
        set_flash_error(request, tr("Портфоліо доступне з тарифу Basic"))
        return RedirectResponse("/app/portfolio", status_code=302)

    count = (
        await db.execute(
            select(func.count())
            .select_from(PortfolioImage)
            .where(PortfolioImage.business_id == business.id)
        )
    ).scalar_one()
    if count >= ent.portfolio_limit:
        set_flash_error(
            request,
            tr(
                "Ліміт портфоліо для тарифу: {n} робіт. Оновіть план у «Підписка».",
                n=ent.portfolio_limit,
            ),
        )
        return RedirectResponse("/app/portfolio", status_code=302)

    if not image or not image.filename:
        set_flash_error(request, tr("Оберіть файл зображення"))
        return RedirectResponse("/app/portfolio", status_code=302)

    try:
        image_path = await save_portfolio_image(image, business.id)
    except ValueError as e:
        set_flash_error(request, str(e))
        return RedirectResponse("/app/portfolio", status_code=302)

    db.add(
        PortfolioImage(
            business_id=business.id,
            image_path=image_path,
            caption=caption.strip()[:255],
            sort_order=count,
        )
    )
    await db.commit()
    set_flash(request, tr("Роботу додано в портфоліо"))
    return RedirectResponse("/app/portfolio", status_code=302)


@router.post("/portfolio/{image_id}/delete")
async def delete_portfolio_image(
    image_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    image = await db.get(PortfolioImage, image_id)
    if not image or image.business_id != business.id:
        set_flash_error(request, tr("Зображення не знайдено"))
    else:
        delete_service_image_file(image.image_path)
        await db.delete(image)
        await db.commit()
        set_flash(request, tr("Роботу видалено"))
    return RedirectResponse("/app/portfolio", status_code=302)


@router.get("/waitlist", response_class=HTMLResponse)
async def waitlist_page(
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    entries = (
        (
            await db.execute(
                select(WaitlistEntry)
                .where(WaitlistEntry.business_id == business.id)
                .options(selectinload(WaitlistEntry.service))
                .order_by(WaitlistEntry.created_at.desc(), WaitlistEntry.id.desc())
                .limit(200)
            )
        )
        .scalars()
        .all()
    )
    ent = entitlements_for(business.subscription)
    return templates_for(request).TemplateResponse(
        request,
        "app_waitlist.html",
        base_ctx(
            request,
            user,
            business,
            entries=entries,
            can_waitlist=ent.waitlist,
            waitlist_statuses=(
                ("open", tr("Очікує")),
                ("contacted", tr("Звʼязались")),
                ("closed", tr("Закрито")),
            ),
        ),
    )


@router.post("/waitlist/{entry_id}/status")
async def set_waitlist_status(
    entry_id: int,
    request: Request,
    db: DbSession,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
    status: str = Form(...),
):
    entry = await db.get(WaitlistEntry, entry_id)
    allowed = {s.value for s in WaitlistStatus}
    if not entry or entry.business_id != business.id:
        set_flash_error(request, tr("Заявку не знайдено"))
    elif status not in allowed:
        set_flash_error(request, tr("Невірний статус"))
    else:
        entry.status = WaitlistStatus(status)
        await db.commit()
        set_flash(request, tr("Статус заявки оновлено"))
    return RedirectResponse("/app/waitlist", status_code=302)


@router.get("/referrals", response_class=HTMLResponse)
async def referrals_page(
    request: Request,
    user: User = Depends(require_user),
    business=Depends(get_user_business),
):
    blocked = forbid_unless(request, MemberRole.owner)
    if blocked:
        return blocked
    settings = get_settings()
    from app.services.platform import cached_platform
    from app.services.wallet import (
        referral_referee_bonus_uah,
        referral_referrer_bonus_uah,
        signup_bonus_uah,
    )

    plat = cached_platform()
    code = business.referral_code.code if business.referral_code else ""
    return templates_for(request).TemplateResponse(
        request,
        "app_referrals.html",
        base_ctx(
            request,
            user,
            business,
            code=code,
            link=f"{settings.base_url.rstrip('/')}/?ref={code}",
            discount=settings.referral_discount_percent,
            bank=business.subscription.referral_discount_months_bank
            if business.subscription
            else 0,
            signup_bonus=signup_bonus_uah(),
            referrer_bonus=referral_referrer_bonus_uah(),
            referee_bonus=referral_referee_bonus_uah(),
            trial_days=plat.get("trial_days") or settings.trial_days,
            referral_trial_days=plat.get("referral_trial_days") or settings.referral_trial_days,
        ),
    )
