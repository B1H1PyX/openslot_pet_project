"""Client reviews: submission, moderation queue and public rating summary."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Review, ReviewStatus

MIN_RATING = 1
MAX_RATING = 5
MAX_COMMENT_LEN = 1000


class ReviewError(ValueError):
    """Raised when a submitted review cannot be accepted."""


@dataclass(frozen=True)
class RatingSummary:
    average: float
    count: int

    @property
    def has_reviews(self) -> bool:
        return self.count > 0

    @property
    def stars(self) -> str:
        filled = int(round(self.average))
        return "★" * filled + "☆" * (MAX_RATING - filled)


def clean_rating(raw: str | int | None) -> int:
    try:
        value = int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ReviewError("Оцінка має бути числом від 1 до 5") from exc
    if value < MIN_RATING or value > MAX_RATING:
        raise ReviewError("Оцінка має бути від 1 до 5")
    return value


async def add_review(
    db: AsyncSession,
    *,
    business_id: int,
    author_name: str,
    rating: str | int | None,
    comment: str,
) -> Review:
    """Queue a review for owner moderation — nothing is published automatically."""
    name = (author_name or "").strip()
    if not name:
        raise ReviewError("Вкажіть, як вас підписати")
    text = (comment or "").strip()
    if len(text) > MAX_COMMENT_LEN:
        raise ReviewError(f"Відгук задовгий (макс. {MAX_COMMENT_LEN} символів)")

    review = Review(
        business_id=business_id,
        author_name=name[:255],
        rating=clean_rating(rating),
        comment=text,
        status=ReviewStatus.pending,
    )
    db.add(review)
    await db.flush()
    return review


async def published_reviews(db: AsyncSession, business_id: int, limit: int = 12) -> list[Review]:
    result = await db.execute(
        select(Review)
        .where(
            Review.business_id == business_id,
            Review.status == ReviewStatus.published,
        )
        .order_by(Review.created_at.desc(), Review.id.desc())
        .limit(limit)
    )
    return list(result.scalars())


async def rating_summary(db: AsyncSession, business_id: int) -> RatingSummary:
    row = (
        await db.execute(
            select(func.avg(Review.rating), func.count(Review.id)).where(
                Review.business_id == business_id,
                Review.status == ReviewStatus.published,
            )
        )
    ).one()
    average, count = row[0], row[1] or 0
    return RatingSummary(average=round(float(average), 1) if average else 0.0, count=count)


async def pending_review_count(db: AsyncSession, business_id: int) -> int:
    return (
        await db.execute(
            select(func.count())
            .select_from(Review)
            .where(
                Review.business_id == business_id,
                Review.status == ReviewStatus.pending,
            )
        )
    ).scalar_one()
