"""Provider-agnostic gateway contract and signed callback envelope.

The callback format mirrors common PSPs: ``data`` is base64url-encoded JSON and
``signature`` is HMAC-SHA256 over ``data`` with a shared secret. The receiving
side must verify the signature before trusting any field.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import asdict, dataclass
from typing import Protocol

from app.services.payments.cards import CardInput


class SignatureError(ValueError):
    """Callback signature is missing, malformed or does not match."""


@dataclass(frozen=True)
class ChargeResult:
    success: bool
    transaction_id: str
    failure_code: str = ""


@dataclass(frozen=True)
class CallbackPayload:
    order_id: str
    amount_uah: int
    status: str  # "success" | "failure"
    transaction_id: str
    card_last4: str = ""
    card_brand: str = ""
    failure_code: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, object]) -> CallbackPayload:
        try:
            return cls(
                order_id=str(raw["order_id"]),
                amount_uah=int(raw["amount_uah"]),  # type: ignore[arg-type]
                status=str(raw["status"]),
                transaction_id=str(raw["transaction_id"]),
                card_last4=str(raw.get("card_last4", "")),
                card_brand=str(raw.get("card_brand", "")),
                failure_code=str(raw.get("failure_code", "")),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise SignatureError("Malformed callback payload") from exc


class PaymentGateway(Protocol):
    name: str

    def charge(self, order_id: str, amount_uah: int, card: CardInput) -> ChargeResult: ...

    def build_callback(self, payload: CallbackPayload) -> tuple[str, str]: ...

    def parse_callback(self, data: str, signature: str) -> CallbackPayload: ...


def _sign(data: str, secret: str) -> str:
    digest = hmac.new(secret.encode(), data.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode()


def sign_payload(payload: dict[str, object], secret: str) -> tuple[str, str]:
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    data = base64.urlsafe_b64encode(body.encode()).decode()
    return data, _sign(data, secret)


def verify_payload(data: str, signature: str, secret: str) -> dict[str, object]:
    if not data or not signature:
        raise SignatureError("Missing data or signature")
    # Constant-time compare so the signature cannot be guessed byte by byte.
    if not hmac.compare_digest(_sign(data, secret), signature):
        raise SignatureError("Bad signature")
    try:
        decoded = json.loads(base64.urlsafe_b64decode(data.encode()))
    except (ValueError, UnicodeDecodeError) as exc:
        raise SignatureError("Undecodable payload") from exc
    if not isinstance(decoded, dict):
        raise SignatureError("Payload must be an object")
    return decoded
