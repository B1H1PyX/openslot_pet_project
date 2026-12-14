"""Fill a local database with a demo studio so every screen has something to show.

    cd backend && python ../scripts/seed_demo.py

Demo login: demo@openslot.local / demo-password (local development only).
"""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.models import Business, Review, ReviewStatus, Service, User  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import _ensure_appointment_service_nullable, _ensure_columns  # noqa: E402
from app.services.booking import (  # noqa: E402
    BookingError,
    create_appointment,
    get_available_slots,
)
from app.services.onboarding import create_business_for_user  # noqa: E402

DEMO_EMAIL = "demo@openslot.local"
DEMO_PASSWORD = "demo-password"  # noqa: S105 - local demo account only
DEMO_SLUG = "studio-demo"

SERVICES = [
    ("Манікюр з покриттям", "Класичний манікюр, вирівнювання, гель-лак.", "650", 90),
    ("Педикюр", "Апаратний педикюр з покриттям.", "800", 90),
    ("Корекція брів", "Форма, фарбування, догляд.", "350", 45),
    ("Стрижка жіноча", "Миття, стрижка, укладка.", "550", 60),
]

CLIENTS = [
    ("Олена К.", "+380501112201"),
    ("Ірина М.", "+380671112202"),
    ("Марія С.", "+380931112203"),
    ("Наталія П.", "+380661112204"),
]

REVIEWS = [
    ("Олена", 5, "Записалась за хвилину через бота, все вчасно. Дякую!"),
    ("Ірина", 5, "Дуже зручно бачити вільні вікна, не треба писати в директ."),
    ("Марія", 4, "Гарний сервіс, нагадування за день — супер."),
]


async def main() -> None:
    if not get_settings().debug:
        raise SystemExit("Refusing to seed demo data with DEBUG=false (production).")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_ensure_columns)
        await conn.run_sync(_ensure_appointment_service_nullable)

    async with SessionLocal() as db:
        existing = await db.execute(select(User).where(User.email == DEMO_EMAIL))
        if existing.scalar_one_or_none():
            print("Demo data already present.")
            return

        # Platform-admin flag too, so the demo also shows /admin without ADMIN_EMAILS.
        user = User(
            email=DEMO_EMAIL,
            password_hash=hash_password(DEMO_PASSWORD),
            full_name="Лілія",
            is_platform_admin=True,
        )
        db.add(user)
        await db.flush()
        business = await create_business_for_user(db, user, name="Студія Лілія")
        business.slug = DEMO_SLUG
        business.phone = "+380441234567"
        business.address = "м. Київ, вул. Прикладна, 1"
        business.about = "Затишна студія краси. Запис онлайн 24/7 — оберіть вільний час самі."
        business.cancellation_policy = "Скасування безкоштовне за 12 годин до візиту."
        for name, description, price, minutes in SERVICES:
            db.add(
                Service(
                    business_id=business.id,
                    name=name,
                    description=description,
                    price=Decimal(price),
                    duration_minutes=minutes,
                )
            )
        for author, rating, comment in REVIEWS:
            db.add(
                Review(
                    business_id=business.id,
                    author_name=author,
                    rating=rating,
                    comment=comment,
                    status=ReviewStatus.published,
                )
            )
        await db.commit()
        business_id = business.id

    booked = 0
    async with SessionLocal() as db:
        business = await db.get(Business, business_id)
        services = (
            (await db.execute(select(Service).where(Service.business_id == business_id)))
            .scalars()
            .all()
        )
        today = datetime.now(ZoneInfo(business.timezone)).date()
        for offset in range(6):
            day = today + timedelta(days=offset)
            # Two visits a day at spread-out times keeps plenty of free slots to show.
            for index, wanted in enumerate((time(11, 0), time(15, 0))):
                client, phone = CLIENTS[(offset * 2 + index) % len(CLIENTS)]
                service = services[(offset + index) % len(services)]
                slots = [
                    s
                    for s in await get_available_slots(db, business, service, day)
                    if s.time() >= wanted
                ]
                if not slots:
                    continue
                try:
                    await create_appointment(
                        db,
                        business=business,
                        service=service,
                        starts_at=slots[0],
                        customer_name=client,
                        customer_phone=phone,
                    )
                    await db.commit()
                    booked += 1
                except BookingError:
                    await db.rollback()
                    business = await db.get(Business, business_id)

    print(f"Demo studio /b/{DEMO_SLUG}: {len(SERVICES)} services, {booked} appointments.")
    print(f"Login: {DEMO_EMAIL} / {DEMO_PASSWORD}")


if __name__ == "__main__":
    asyncio.run(main())
