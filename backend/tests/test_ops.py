from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.asyncio
async def test_ready_endpoint_reports_db():
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/ready")
    assert r.status_code == 200
    assert r.json() == {"status": "ready", "database": "ok"}


@pytest.mark.asyncio
async def test_health_endpoint_needs_no_database():
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_column_patches_cover_late_added_columns():
    from app.main import COLUMN_PATCHES

    pairs = {(table, column) for table, column, _ in COLUMN_PATCHES}
    assert ("bots", "webhook_secret") in pairs
    assert ("bots", "webhook_mode") in pairs
    assert ("subscriptions", "plan_code") in pairs
    assert ("businesses", "applied_template_id") in pairs


def test_column_patches_are_portable_between_sqlite_and_postgres():
    """SQLite has no BOOLEAN/TIMESTAMP literals, so the patcher rewrites them."""
    from app.main import COLUMN_PATCHES

    for table, column, coltype in COLUMN_PATCHES:
        assert "DEFAULT 0" not in coltype, (
            f"{table}.{column}: write BOOLEAN DEFAULT FALSE; the patcher converts it for SQLite"
        )
        assert "DATETIME" not in coltype, (
            f"{table}.{column}: write TIMESTAMP; the patcher converts it for SQLite"
        )


def test_env_example_documents_every_setting():
    from app.core.config import Settings

    text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    documented = {
        line.split("=", 1)[0].lstrip("# ").strip() for line in text.splitlines() if "=" in line
    }
    missing = sorted(
        name.upper() for name in Settings.model_fields if name.upper() not in documented
    )
    assert not missing, f"undocumented settings in .env.example: {missing}"


def test_env_example_has_no_real_secret():
    text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    assert "SECRET_KEY=change-me-in-production-use-long-random-string" in text


def test_prod_compose_runs_api_bot_and_reminders():
    compose = (REPO_ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
    for service in ("db:", "redis:", "api:", "bot:", "reminders:"):
        assert service in compose, f"missing service {service}"
    assert "healthcheck:" in compose
    assert "--reload" not in compose, "production API must not run with autoreload"
    assert "app.bot.run" in compose
    assert "app.workers.reminders" in compose
