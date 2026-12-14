"""Payment gateway integration.

The app talks to a payment provider only through the ``PaymentGateway`` protocol,
so the bundled ``SandboxGateway`` (no network, deterministic test cards) can be
swapped for a real PSP adapter without touching routes or billing rules.
"""

from app.services.payments.gateway import (
    CallbackPayload,
    ChargeResult,
    PaymentGateway,
    SignatureError,
    sign_payload,
    verify_payload,
)
from app.services.payments.sandbox import SandboxGateway, get_gateway

__all__ = [
    "CallbackPayload",
    "ChargeResult",
    "PaymentGateway",
    "SandboxGateway",
    "SignatureError",
    "get_gateway",
    "sign_payload",
    "verify_payload",
]
