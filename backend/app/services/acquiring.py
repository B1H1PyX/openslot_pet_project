"""Payment acquiring helpers. Manual remains the default; LiqPay/Mono are optional."""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from app.core.config import get_settings
from app.services.platform import platform_acquiring, platform_payment_instructions

PROVIDER_LABELS = {
    "sandbox": "Тестовий шлюз (картки без списань)",
    "manual": "Ручне підтвердження",
    "liqpay": "LiqPay",
    "monopay": "Monobank / Mono Pay",
}


def sandbox_allowed() -> bool:
    """Test cards activate real plans, so production keeps them off unless opted in."""
    settings = get_settings()
    return settings.debug or settings.payment_sandbox_public


def acquiring_state() -> dict[str, Any]:
    cfg = platform_acquiring()
    provider = (cfg.get("provider") or "manual").strip() or "manual"
    if provider not in PROVIDER_LABELS:
        provider = "manual"
    enabled = bool(cfg.get("enabled"))
    liqpay_ready = bool(cfg.get("liqpay_public_key") and cfg.get("liqpay_private_key"))
    mono_ready = bool(cfg.get("mono_token"))
    live = enabled and (
        (provider == "sandbox" and sandbox_allowed())
        or (provider == "liqpay" and liqpay_ready)
        or (provider == "monopay" and mono_ready)
    )
    return {
        "provider": provider,
        "label": PROVIDER_LABELS[provider],
        "enabled": enabled,
        "live": live,
        "liqpay_ready": liqpay_ready,
        "mono_ready": mono_ready,
        "liqpay_public_key": cfg.get("liqpay_public_key") or "",
        "instructions": platform_payment_instructions(),
    }


def liqpay_checkout(
    *,
    amount_uah: int,
    description: str,
    order_id: str,
    result_url: str,
    server_url: str = "",
) -> dict[str, str] | None:
    """Build LiqPay checkout fields. Returns None if keys are missing."""
    cfg = platform_acquiring()
    public_key = (cfg.get("liqpay_public_key") or "").strip()
    private_key = (cfg.get("liqpay_private_key") or "").strip()
    if not public_key or not private_key:
        return None
    payload = {
        "public_key": public_key,
        "version": "3",
        "action": "pay",
        "amount": amount_uah,
        "currency": "UAH",
        "description": description[:200],
        "order_id": order_id,
        "result_url": result_url,
        "language": "uk",
    }
    if server_url:
        payload["server_url"] = server_url
    data = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode("ascii")
    sign_src = (private_key + data + private_key).encode("utf-8")
    # LiqPay's signature scheme mandates SHA-1; it is not our choice of hash.
    digest = hashlib.sha1(sign_src).digest()  # noqa: S324  # nosec B324
    signature = base64.b64encode(digest).decode("ascii")
    return {
        "data": data,
        "signature": signature,
        "action": "https://www.liqpay.ua/api/3/checkout",
    }
