"""Offline sandbox provider with deterministic test cards (no network calls)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from functools import lru_cache

from app.core.config import get_settings
from app.services.payments.cards import CardInput
from app.services.payments.gateway import (
    CallbackPayload,
    ChargeResult,
    sign_payload,
    verify_payload,
)

# Same idea as public PSP sandboxes: specific numbers force specific outcomes.
DECLINE_CARDS: dict[str, str] = {
    "4000000000000002": "card_declined",
    "4000000000009995": "insufficient_funds",
    "4000000000000069": "expired_card",
}

TEST_CARDS: tuple[tuple[str, str], ...] = (
    ("4242 4242 4242 4242", "успішна оплата"),
    ("5555 5555 5555 4444", "успішна оплата (Mastercard)"),
    ("4000 0000 0000 0002", "відмова банку"),
    ("4000 0000 0000 9995", "недостатньо коштів"),
)

FAILURE_MESSAGES_UK: dict[str, str] = {
    "card_declined": "Банк відхилив платіж",
    "insufficient_funds": "Недостатньо коштів на картці",
    "expired_card": "Картка прострочена",
}


class SandboxGateway:
    name = "sandbox"

    def __init__(self, secret: str) -> None:
        if not secret:
            raise ValueError("Sandbox gateway needs a signing secret")
        self._secret = secret

    def charge(self, order_id: str, amount_uah: int, card: CardInput) -> ChargeResult:
        transaction_id = f"sbx_{secrets.token_hex(8)}"
        failure = DECLINE_CARDS.get(card.number)
        if failure or amount_uah <= 0:
            return ChargeResult(False, transaction_id, failure or "invalid_amount")
        return ChargeResult(True, transaction_id)

    def build_callback(self, payload: CallbackPayload) -> tuple[str, str]:
        return sign_payload(payload.to_dict(), self._secret)

    def parse_callback(self, data: str, signature: str) -> CallbackPayload:
        return CallbackPayload.from_dict(verify_payload(data, signature, self._secret))


def derive_sandbox_secret() -> str:
    settings = get_settings()
    if settings.payment_sandbox_secret:
        return settings.payment_sandbox_secret
    # Derived, not reused: leaking a callback key must not let anyone forge sessions.
    return hmac.new(
        settings.secret_key.encode(), b"openslot-payments-sandbox", hashlib.sha256
    ).hexdigest()


@lru_cache
def get_gateway() -> SandboxGateway:
    return SandboxGateway(derive_sandbox_secret())
