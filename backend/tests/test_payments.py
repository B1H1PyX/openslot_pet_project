"""Sandbox card checkout: card validation, signed callbacks, idempotency, access."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select, update

from app.core.security import as_utc, utcnow
from app.db.models import (
    Business,
    PaymentRecord,
    PaymentStatus,
    Subscription,
    SubscriptionStatus,
    User,
    UserWallet,
)
from app.services.payments import SignatureError, get_gateway, sign_payload, verify_payload
from app.services.payments.cards import CardValidationError, luhn_valid, parse_card
from app.services.payments.gateway import CallbackPayload
from app.services.plans import get_plan
from tests.test_growth_features import OWNER_EMAIL, env  # noqa: F401

GOOD_CARD = {"card_number": "4242 4242 4242 4242", "card_expiry": "12/40", "card_cvv": "123"}
DECLINED_CARD = {**GOOD_CARD, "card_number": "4000 0000 0000 0002"}


# ------------------------------------------------------------------ unit ----


@pytest.mark.unit
@pytest.mark.parametrize(
    ("number", "valid"),
    [
        ("4242424242424242", True),
        ("5555555555554444", True),
        ("4242424242424241", False),
        ("42", False),
    ],
)
def test_luhn(number: str, valid: bool) -> None:
    assert luhn_valid(number) is valid


@pytest.mark.unit
def test_parse_card_rejects_expired_and_bad_cvv() -> None:
    today = date(2026, 6, 1)
    assert parse_card("4242424242424242", "06/26", "123", today).last4 == "4242"
    with pytest.raises(CardValidationError):
        parse_card("4242424242424242", "05/26", "123", today)
    with pytest.raises(CardValidationError):
        parse_card("4242424242424242", "13/30", "123", today)
    with pytest.raises(CardValidationError):
        parse_card("4242424242424242", "12/30", "12a", today)


@pytest.mark.unit
def test_signature_roundtrip_and_tamper_detection() -> None:
    data, sig = sign_payload({"order_id": "x", "amount_uah": 1}, "k")
    assert verify_payload(data, sig, "k")["order_id"] == "x"
    with pytest.raises(SignatureError):
        verify_payload(data, sig, "other-key")
    forged, _ = sign_payload({"order_id": "x", "amount_uah": 0}, "k")
    with pytest.raises(SignatureError):
        verify_payload(forged, sig, "k")


@pytest.mark.unit
def test_sandbox_is_off_in_production_unless_opted_in(monkeypatch) -> None:
    from app.core.config import Settings
    from app.services import acquiring

    strong = "x" * 64
    monkeypatch.setattr(
        acquiring,
        "get_settings",
        lambda: Settings(
            _env_file=None, debug=False, secret_key=strong, admin_emails="ops@example.com"
        ),
    )
    assert acquiring.acquiring_state()["live"] is False
    monkeypatch.setattr(
        acquiring,
        "get_settings",
        lambda: Settings(
            _env_file=None,
            debug=False,
            secret_key=strong,
            admin_emails="ops@example.com",
            payment_sandbox_public=True,
        ),
    )
    assert acquiring.acquiring_state()["live"] is True


# ------------------------------------------------------------------ http ----


async def _start(client, **form: str) -> str:
    data = {"plan_code": "pro", "period": "monthly", **form}
    r = await client.post("/app/billing/checkout", data=data)
    assert r.status_code == 303, r.text
    location = r.headers["location"]
    assert location.startswith("/pay/os_"), location
    return location.removeprefix("/pay/")


async def _payment(Session, order_id: str) -> PaymentRecord:
    async with Session() as session:
        return (
            await session.execute(select(PaymentRecord).where(PaymentRecord.order_id == order_id))
        ).scalar_one()


async def _subscription(Session, business_id: int) -> Subscription:
    async with Session() as session:
        return (
            await session.execute(
                select(Subscription).where(Subscription.business_id == business_id)
            )
        ).scalar_one()


async def test_successful_card_payment_activates_plan(env):  # noqa: F811
    client, Session, business_id = env
    order_id = await _start(client)

    page = await client.get(f"/pay/{order_id}")
    assert page.status_code == 200
    assert "4242 4242 4242 4242" in page.text  # test-card hint

    r = await client.post(f"/pay/{order_id}", data=GOOD_CARD)
    assert r.status_code == 303
    assert r.headers["location"] == f"/pay/{order_id}/result"

    payment = await _payment(Session, order_id)
    assert payment.status == PaymentStatus.confirmed
    assert payment.provider == "sandbox"
    assert payment.card_last4 == "4242"
    assert payment.amount_uah == get_plan("pro").price_uah
    sub = await _subscription(Session, business_id)
    assert sub.status == SubscriptionStatus.active
    assert sub.plan_code == "pro"
    assert as_utc(sub.current_period_end) > utcnow() + timedelta(days=29)

    result = await client.get(f"/pay/{order_id}/result")
    assert "Оплачено" in result.text
    assert "•••• 4242" in result.text


async def test_declined_card_rejects_and_retry_opens_new_order(env):  # noqa: F811
    client, Session, business_id = env
    order_id = await _start(client)
    r = await client.post(f"/pay/{order_id}", data=DECLINED_CARD)
    assert r.status_code == 303

    payment = await _payment(Session, order_id)
    assert payment.status == PaymentStatus.rejected
    assert payment.reject_reason == "Банк відхилив платіж"
    sub = await _subscription(Session, business_id)
    assert sub.status == SubscriptionStatus.trialing

    retry = await client.post(f"/pay/{order_id}/retry")
    assert retry.status_code == 303
    new_order = retry.headers["location"].removeprefix("/pay/")
    assert new_order != order_id
    assert (await _payment(Session, new_order)).status == PaymentStatus.pending


async def test_card_number_is_never_echoed_or_stored(env):  # noqa: F811
    client, Session, _ = env
    order_id = await _start(client)
    r = await client.post(
        f"/pay/{order_id}", data={**GOOD_CARD, "card_number": "4242 4242 4242 4241"}
    )
    assert r.status_code == 422
    assert "4242 4242 4242 4241" not in r.text
    assert (await _payment(Session, order_id)).status == PaymentStatus.pending


async def test_callback_replay_does_not_extend_twice(env):  # noqa: F811
    client, Session, business_id = env
    order_id = await _start(client)
    payment = await _payment(Session, order_id)
    data, signature = get_gateway().build_callback(
        CallbackPayload(
            order_id=order_id,
            amount_uah=payment.amount_uah,
            status="success",
            transaction_id="sbx_test",
            card_last4="4242",
            card_brand="visa",
        )
    )
    first = await client.post(
        "/payments/webhook/sandbox", data={"data": data, "signature": signature}
    )
    assert first.status_code == 200
    end_after_first = (await _subscription(Session, business_id)).current_period_end

    again = await client.post(
        "/payments/webhook/sandbox", data={"data": data, "signature": signature}
    )
    assert again.status_code == 200
    assert (await _subscription(Session, business_id)).current_period_end == end_after_first


async def test_forged_or_tampered_callbacks_are_rejected(env):  # noqa: F811
    client, Session, _ = env
    order_id = await _start(client)
    payment = await _payment(Session, order_id)
    payload = {
        "order_id": order_id,
        "amount_uah": payment.amount_uah,
        "status": "success",
        "transaction_id": "sbx_forged",
        "card_last4": "4242",
        "card_brand": "visa",
        "failure_code": "",
    }
    data, signature = sign_payload(payload, "attacker-key")
    r = await client.post("/payments/webhook/sandbox", data={"data": data, "signature": signature})
    assert r.status_code == 400

    cheap, cheap_sig = get_gateway().build_callback(
        CallbackPayload.from_dict({**payload, "amount_uah": 1})
    )
    r = await client.post("/payments/webhook/sandbox", data={"data": cheap, "signature": cheap_sig})
    assert r.status_code == 409
    assert (await _payment(Session, order_id)).status == PaymentStatus.pending


async def test_foreign_order_is_404(env):  # noqa: F811
    client, Session, _ = env
    async with Session() as session:
        other = Business(name="Чужа", slug="other-biz")
        session.add(other)
        await session.flush()
        sub = Subscription(
            business_id=other.id,
            status=SubscriptionStatus.trialing,
            trial_ends_at=utcnow() + timedelta(days=14),
        )
        session.add(sub)
        await session.flush()
        session.add(
            PaymentRecord(
                subscription_id=sub.id,
                business_id=other.id,
                amount_uah=799,
                provider="sandbox",
                order_id="os_foreign",
            )
        )
        await session.commit()
    assert (await client.get("/pay/os_foreign")).status_code == 404
    assert (await client.post("/pay/os_foreign", data=GOOD_CARD)).status_code == 404
    assert (await client.get("/pay/os_missing")).status_code == 404


async def test_new_checkout_supersedes_abandoned_orders(env):  # noqa: F811
    client, Session, business_id = env
    orders = [await _start(client) for _ in range(5)]  # cap is 3 pending
    async with Session() as session:
        pending = (
            (
                await session.execute(
                    select(PaymentRecord).where(
                        PaymentRecord.business_id == business_id,
                        PaymentRecord.status == PaymentStatus.pending,
                    )
                )
            )
            .scalars()
            .all()
        )
    assert [p.order_id for p in pending] == [orders[-1]]


async def test_expired_order_cannot_be_paid(env):  # noqa: F811
    client, Session, _ = env
    order_id = await _start(client)
    async with Session() as session:
        await session.execute(
            update(PaymentRecord)
            .where(PaymentRecord.order_id == order_id)
            .values(created_at=utcnow() - timedelta(hours=2))
        )
        await session.commit()
    page = await client.get(f"/pay/{order_id}")
    assert page.status_code == 303
    r = await client.post(f"/pay/{order_id}", data=GOOD_CARD)
    assert r.status_code == 422
    assert (await _payment(Session, order_id)).status == PaymentStatus.pending


async def test_early_renewal_keeps_remaining_days(env):  # noqa: F811
    client, Session, business_id = env
    first = await _start(client)
    await client.post(f"/pay/{first}", data=GOOD_CARD)
    end_first = as_utc((await _subscription(Session, business_id)).current_period_end)

    second = await _start(client)
    await client.post(f"/pay/{second}", data=GOOD_CARD)
    end_second = as_utc((await _subscription(Session, business_id)).current_period_end)
    assert end_second - end_first >= timedelta(days=29)


async def test_paying_during_trial_keeps_trial_days(env):  # noqa: F811
    client, Session, business_id = env
    sub = await _subscription(Session, business_id)
    assert sub.status == SubscriptionStatus.trialing
    trial_end = as_utc(sub.trial_ends_at)

    order_id = await _start(client)
    await client.post(f"/pay/{order_id}", data=GOOD_CARD)
    paid_until = as_utc((await _subscription(Session, business_id)).current_period_end)
    assert paid_until - trial_end >= timedelta(days=29)


async def test_topup_via_json_api_credits_wallet(env):  # noqa: F811
    client, Session, _ = env
    token = (await client.get("/api/auth/me")).json()["csrf_token"]
    headers = {"Origin": "http://test", "X-CSRF-Token": token}

    no_csrf = await client.post(
        "/api/cabinet/billing/checkout", json={"kind": "topup", "amount_uah": 300}
    )
    assert no_csrf.status_code == 403

    r = await client.post(
        "/api/cabinet/billing/checkout",
        json={"kind": "topup", "amount_uah": 300},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    order_id = r.json()["redirect"].removeprefix("/pay/")

    async with Session() as session:
        user = (await session.execute(select(User).where(User.email == OWNER_EMAIL))).scalar_one()
        wallet = (
            await session.execute(select(UserWallet).where(UserWallet.user_id == user.id))
        ).scalar_one_or_none()
        before = int(wallet.balance_uah) if wallet else 0

    await client.post(f"/pay/{order_id}", data=GOOD_CARD)
    async with Session() as session:
        wallet = (
            await session.execute(select(UserWallet).where(UserWallet.user_id == user.id))
        ).scalar_one()
    assert int(wallet.balance_uah) == before + 300

    billing = (await client.get("/api/cabinet/billing")).json()
    assert billing["card_checkout"] is True
    assert billing["recent_payments"][0]["card_last4"] == "4242"


async def test_admin_cannot_hand_confirm_card_order(env):  # noqa: F811
    client, Session, _ = env
    order_id = await _start(client)
    async with Session() as session:
        await session.execute(
            update(User).where(User.email == OWNER_EMAIL).values(is_platform_admin=True)
        )
        await session.commit()
    payment = await _payment(Session, order_id)
    r = await client.post(f"/admin/payments/{payment.id}/confirm")
    assert r.status_code == 302
    assert (await _payment(Session, order_id)).status == PaymentStatus.pending
