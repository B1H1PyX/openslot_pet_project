"""Proof-of-ownership deep link for binding a business owner's Telegram chat.

``/start owner`` alone would let any customer of a tenant bot hijack booking
notifications, so the payload carries an HMAC that only the cabinet can show.
"""

from __future__ import annotations

import hashlib
import hmac

from app.core.config import get_settings

PREFIX = "owner_"
_SIG_LEN = 20  # Telegram start payloads are limited to 64 chars of [A-Za-z0-9_-].


def _signature(business_id: int) -> str:
    key = get_settings().secret_key.encode()
    msg = f"owner-bind:{business_id}".encode()
    return hmac.new(key, msg, hashlib.sha256).hexdigest()[:_SIG_LEN]


def owner_start_payload(business_id: int) -> str:
    return f"{PREFIX}{business_id}_{_signature(business_id)}"


def parse_owner_payload(payload: str) -> int | None:
    """Return the business id if the payload is a genuine owner link, else None."""
    if not payload.startswith(PREFIX):
        return None
    raw_id, _, sig = payload[len(PREFIX) :].partition("_")
    if not raw_id.isascii() or not raw_id.isdigit() or len(raw_id) > 12:
        return None
    business_id = int(raw_id)
    if not hmac.compare_digest(_signature(business_id), sig):
        return None
    return business_id
