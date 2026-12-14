"""Regression tests for the security / robustness fixes from the code audit."""

from __future__ import annotations

import io
import zipfile
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import select, update

from app.db.models import (
    Appointment,
    AppointmentStatus,
    Business,
    Customer,
    Resource,
    Service,
    User,
    WorkingHours,
)
from app.services.catalog import CatalogError
from app.services.catalog_import import _parse_xlsx
from app.services.customers import CustomerError, normalize_phone
from app.services.net_guard import UnsafeURLError, check_url_shape
from app.services.owner_link import owner_start_payload, parse_owner_payload
from app.services.service_images import sniff_image_type
from tests.test_growth_features import OWNER_EMAIL, env  # noqa: F401

# ------------------------------------------------------------------ unit ----


@pytest.mark.unit
def test_owner_link_is_signed_and_bound_to_business() -> None:
    payload = owner_start_payload(7)
    assert parse_owner_payload(payload) == 7
    assert len(payload) <= 64  # Telegram deep-link limit
    assert parse_owner_payload("owner") is None
    assert parse_owner_payload("owner_7") is None
    assert parse_owner_payload(payload.replace("owner_7_", "owner_8_")) is None


@pytest.mark.unit
def test_phone_normalisation() -> None:
    assert normalize_phone("+38 (050) 111-22-33") == "+380501112233"
    for bad in ("", "   ", "abc", "12", "+٣٨٠٥٠١١١٢٢٣٣"):
        with pytest.raises(CustomerError):
            normalize_phone(bad)


@pytest.mark.unit
def test_image_sniffing_ignores_names_and_content_types() -> None:
    assert sniff_image_type(b"\xff\xd8\xff\xe0rest") == ".jpg"
    assert sniff_image_type(b"\x89PNG\r\n\x1a\nrest") == ".png"
    assert sniff_image_type(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == ".webp"
    assert sniff_image_type(b"<svg onload=alert(1)>") is None


@pytest.mark.unit
@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "http://localhost/hook",
        "http://127.0.0.1:8000/admin",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.5/",
        "http://db.internal/",
    ],
)
def test_outbound_urls_to_private_targets_are_refused(url: str) -> None:
    with pytest.raises(UnsafeURLError):
        check_url_shape(url)


@pytest.mark.unit
def test_xlsx_zip_bomb_is_refused_before_inflating() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/worksheets/sheet1.xml", b"0" * (25 * 1024 * 1024))
    assert len(buf.getvalue()) < 100_000
    with pytest.raises(CatalogError):
        _parse_xlsx(buf.getvalue())


# ------------------------------------------------------------------ http ----


async def _service(Session, business_id: int) -> Service:
    async with Session() as session:
        return (
            await session.execute(select(Service).where(Service.business_id == business_id))
        ).scalar_one()


def _next_open_day() -> date:
    day = date.today() + timedelta(days=1)
    while day.weekday() == 6:  # Sunday is closed in the fixture
        day += timedelta(days=1)
    return day


def _slot(day: date, hour: int = 12) -> str:
    return datetime.combine(day, time(hour, 0)).isoformat()


async def test_garbage_slot_is_a_400_not_a_500(env):  # noqa: F811
    client, Session, business_id = env
    service = await _service(Session, business_id)
    r = await client.post(
        "/b/studiatest",
        data={
            "service_id": service.id,
            "slot": "not-a-date",
            "name": "A",
            "phone": "+380501110000",
        },
    )
    assert r.status_code == 400
    assert "Оберіть час" in r.text


async def test_invalid_phone_rerenders_form(env):  # noqa: F811
    client, Session, business_id = env
    service = await _service(Session, business_id)
    r = await client.post(
        "/b/studiatest",
        data={"service_id": service.id, "slot": _slot(_next_open_day()), "name": "A", "phone": "x"},
    )
    assert r.status_code == 400


async def test_inactive_service_cannot_be_booked(env):  # noqa: F811
    client, Session, business_id = env
    service = await _service(Session, business_id)
    async with Session() as session:
        await session.execute(update(Service).values(is_active=False))
        await session.commit()
    r = await client.post(
        "/b/studiatest",
        data={
            "service_id": service.id,
            "slot": _slot(_next_open_day()),
            "name": "A",
            "phone": "+380501110000",
        },
    )
    assert r.status_code == 400
    async with Session() as session:
        assert (await session.execute(select(Appointment))).first() is None


async def test_known_phone_does_not_rename_existing_customer(env):  # noqa: F811
    client, Session, business_id = env
    service = await _service(Session, business_id)
    async with Session() as session:
        session.add(Customer(business_id=business_id, name="Справжня Олена", phone="+380501110000"))
        await session.commit()
    r = await client.post(
        "/b/studiatest",
        data={
            "service_id": service.id,
            "slot": _slot(_next_open_day()),
            "name": "Зловмисник",
            "phone": "+380501110000",
        },
    )
    assert r.status_code == 200, r.text
    async with Session() as session:
        customer = (await session.execute(select(Customer))).scalar_one()
    assert customer.name == "Справжня Олена"


async def test_public_booking_is_rate_limited(env):  # noqa: F811
    client, Session, business_id = env
    service = await _service(Session, business_id)
    codes = []
    for _ in range(22):
        r = await client.post(
            "/b/studiatest",
            data={"service_id": service.id, "slot": "bad", "name": "A", "phone": "+380501110000"},
        )
        codes.append(r.status_code)
    assert codes[-1] == 429
    assert 500 not in codes


async def test_deactivated_user_loses_existing_session(env):  # noqa: F811
    client, Session, _ = env
    assert (await client.get("/api/auth/me")).json().get("user") is not None
    async with Session() as session:
        await session.execute(update(User).where(User.email == OWNER_EMAIL).values(is_active=False))
        await session.commit()
    me = (await client.get("/api/auth/me")).json()
    assert not me.get("user")


async def test_service_with_bad_price_or_duration_is_refused(env):  # noqa: F811
    client, Session, business_id = env
    for price, duration in (("abc", 60), ("NaN", 60), ("-5", 60), ("100", 0), ("100", 99999)):
        r = await client.post(
            "/app/services",
            data={"name": "Тест", "price": price, "duration_minutes": duration},
        )
        assert r.status_code == 302
    async with Session() as session:
        names = (await session.execute(select(Service.name))).scalars().all()
    assert "Тест" not in names


async def test_schedule_rejects_bad_and_inverted_hours(env):  # noqa: F811
    client, Session, business_id = env
    r = await client.post("/app/schedule", data={"start_0": "25:99", "end_0": "18:00"})
    assert r.status_code == 302
    r = await client.post("/app/schedule", data={"start_0": "18:00", "end_0": "09:00"})
    assert r.status_code == 302
    async with Session() as session:
        monday = (
            await session.execute(
                select(WorkingHours).where(
                    WorkingHours.business_id == business_id, WorkingHours.weekday == 0
                )
            )
        ).scalar_one()
    assert monday.start_time == time(9, 0)


async def test_instagram_link_must_be_http(env):  # noqa: F811
    client, Session, business_id = env
    r = await client.post(
        "/app/settings", data={"name": "Студія Тест", "instagram_url": "javascript:alert(1)"}
    )
    assert r.status_code == 302
    async with Session() as session:
        business = await session.get(Business, business_id)
    assert not business.instagram_url.startswith("javascript")


async def test_cancelled_appointment_cannot_be_reopened(env):  # noqa: F811
    client, Session, business_id = env
    service = await _service(Session, business_id)
    starts = datetime.combine(_next_open_day(), time(12, 0))
    async with Session() as session:
        resource = (await session.execute(select(Resource))).scalar_one()
        customer = Customer(business_id=business_id, name="К", phone="+380501110000")
        session.add(customer)
        await session.flush()
        appt = Appointment(
            business_id=business_id,
            resource_id=resource.id,
            service_id=service.id,
            customer_id=customer.id,
            starts_at=starts,
            ends_at=starts + timedelta(hours=1),
            status=AppointmentStatus.cancelled,
        )
        session.add(appt)
        await session.commit()
        appt_id = appt.id
    r = await client.post(f"/app/appointments/{appt_id}/status", data={"status": "confirmed"})
    assert r.status_code == 302
    async with Session() as session:
        assert (await session.get(Appointment, appt_id)).status == AppointmentStatus.cancelled


async def test_crm_webhook_to_private_network_is_refused(env):  # noqa: F811
    client, Session, business_id = env
    await client.post(
        "/app/crm",
        data={
            "crm_provider": "webhook",
            "crm_webhook_url": "http://169.254.169.254/latest",
            "crm_enabled": "on",
        },
    )
    async with Session() as session:
        business = await session.get(Business, business_id)
    assert "169.254" not in (business.crm_webhook_url or "")


@pytest.mark.unit
def test_price_filter_formats_like_a_shop() -> None:
    from app.main import format_uah

    assert format_uah("650.00") == "650"
    assert format_uah(1299) == "1 299"
    assert format_uah("1299.5") == "1 299,50"
    assert format_uah(None) == "0"
