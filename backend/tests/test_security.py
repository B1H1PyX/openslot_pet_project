import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app


def test_rate_limiter_blocks_after_max():
    from app.core.ratelimit import RateLimiter

    limiter = RateLimiter(max_attempts=3, window_seconds=60)
    assert limiter.hit("a") is True
    assert limiter.hit("a") is True
    assert limiter.hit("a") is True
    assert limiter.hit("a") is False
    limiter.reset("a")
    assert limiter.hit("a") is True


def test_rate_limiter_keys_are_independent():
    from app.core.ratelimit import RateLimiter

    limiter = RateLimiter(max_attempts=1, window_seconds=60)
    assert limiter.hit("a") is True
    assert limiter.hit("b") is True
    assert limiter.hit("a") is False


@pytest.mark.asyncio
async def test_login_is_rate_limited():
    from app.core.ratelimit import login_limiter

    login_limiter.clear()
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            statuses = []
            for _ in range(12):
                r = await client.post(
                    "/auth/login",
                    data={"email": "nobody@example.com", "password": "wrong"},
                )
                statuses.append(r.status_code)
    login_limiter.clear()
    assert statuses[0] == 400
    assert statuses[-1] == 429
