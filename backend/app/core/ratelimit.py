"""In-process sliding-window rate limiting.

Deliberately per-process: OpenSlot runs a single API container at this size, and making
a purely defensive feature depend on Redis would add a way for the whole login flow to
fail closed. Revisit if the API is ever scaled past one replica.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, max_attempts: int, window_seconds: int) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str) -> bool:
        """Record an attempt. Returns True when it is within the allowance."""
        now = time.monotonic()
        bucket = self._hits[key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if not bucket:
            self._hits.pop(key, None)  # drop idle keys so memory stays bounded
            bucket = self._hits[key]
        if len(bucket) >= self.max_attempts:
            return False
        bucket.append(now)
        return True

    def reset(self, key: str) -> None:
        self._hits.pop(key, None)

    def clear(self) -> None:
        self._hits.clear()


login_limiter = RateLimiter(max_attempts=10, window_seconds=300)
login_ip_limiter = RateLimiter(max_attempts=50, window_seconds=300)
register_limiter = RateLimiter(max_attempts=10, window_seconds=3600)
# Public, unauthenticated write forms (booking, reviews, waitlist).
public_form_limiter = RateLimiter(max_attempts=20, window_seconds=600)
