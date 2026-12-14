"""Shared test hooks."""

from __future__ import annotations

import pytest

from app.api.payments import card_attempt_limiter
from app.core.ratelimit import (
    login_ip_limiter,
    login_limiter,
    public_form_limiter,
    register_limiter,
)

_LIMITERS = (
    login_limiter,
    login_ip_limiter,
    register_limiter,
    public_form_limiter,
    card_attempt_limiter,
)


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    """Limiters are process-wide; tests must not throttle each other."""
    for limiter in _LIMITERS:
        limiter.clear()
    yield
    for limiter in _LIMITERS:
        limiter.clear()
