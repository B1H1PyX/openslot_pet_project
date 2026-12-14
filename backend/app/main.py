import logging
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.api import (
    admin,
    auth,
    catalog,
    dashboard,
    marketing,
    miniapp,
    orders,
    payments,
    public,
    spa_auth,
    spa_cabinet,
    telegram_webhook,
    workspace,
)
from app.api.spa_static import SpaCutoverMiddleware, mount_spa_assets
from app.core.config import get_settings
from app.core.deps import get_current_user
from app.core.logging import configure_logging
from app.core.templates_ctx import brand_ctx, pop_flash
from app.db.base import Base
from app.db.session import engine
from app.services.platform import load_platform

settings = get_settings()
BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
from app.core.textutil import repair_utf8_mojibake  # noqa: E402

templates.env.filters["utf8"] = repair_utf8_mojibake

from app.core.i18n import LanguageMiddleware, install_jinja, tr  # noqa: E402

install_jinja(templates.env)


def to_local(value: datetime | None, tz_name: str = "Europe/Kyiv") -> datetime | None:
    """Render stored datetimes in the business time zone.

    PostgreSQL returns aware UTC values, so printing them raw shows the wrong hour.
    SQLite drops the offset and keeps the wall-clock time, so naive values pass through.
    """
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(ZoneInfo(tz_name))


templates.env.filters["local"] = to_local


def format_uah(value: object) -> str:
    """650.00 -> "650", 1299.5 -> "1 299,50": prices read like a shop, not a DB dump."""
    try:
        amount = Decimal(str(value if value is not None else 0))
    except (InvalidOperation, ValueError):
        return str(value)
    if not amount.is_finite():
        return str(value)
    if amount == amount.to_integral_value():
        text = f"{int(amount):,}"
    else:
        text = f"{amount:,.2f}".replace(".", "#")
    return text.replace(",", "\u202f").replace("#", ",")


templates.env.filters["uah"] = format_uah
logger = logging.getLogger("app.main")

# Columns added after the initial create_all. Applied idempotently on every boot so
# a deployment can be upgraded without a separate migration step.
COLUMN_PATCHES: list[tuple[str, str, str]] = [
    ("businesses", "owner_telegram_id", "BIGINT"),
    ("businesses", "require_channel_sub", "BOOLEAN DEFAULT FALSE"),
    ("businesses", "required_channel_id", "VARCHAR(128) DEFAULT ''"),
    ("businesses", "required_channel_link", "VARCHAR(255) DEFAULT ''"),
    ("businesses", "applied_template_id", "VARCHAR(64) DEFAULT ''"),
    ("businesses", "about", "TEXT DEFAULT ''"),
    ("businesses", "address", "VARCHAR(255) DEFAULT ''"),
    ("businesses", "instagram_url", "VARCHAR(255) DEFAULT ''"),
    ("businesses", "cancellation_policy", "TEXT DEFAULT ''"),
    ("businesses", "prepay_note", "TEXT DEFAULT ''"),
    ("subscriptions", "trial_notice_sent_at", "TIMESTAMP"),
    ("subscriptions", "plan_code", "VARCHAR(32) DEFAULT 'pro'"),
    ("subscriptions", "billing_period", "VARCHAR(16) DEFAULT 'monthly'"),
    ("customers", "telegram_id", "BIGINT"),
    ("services", "image_path", "VARCHAR(512) DEFAULT ''"),
    ("payment_records", "plan_code", "VARCHAR(32) DEFAULT 'pro'"),
    ("payment_records", "period_months", "INTEGER DEFAULT 1"),
    ("bots", "webhook_secret", "VARCHAR(64) DEFAULT ''"),
    ("bots", "webhook_mode", "BOOLEAN DEFAULT FALSE"),
    ("businesses", "mode", "VARCHAR(32) DEFAULT 'appointments'"),
    ("businesses", "theme_id", "VARCHAR(32) DEFAULT 'teal'"),
    ("businesses", "layout_id", "VARCHAR(32) DEFAULT 'grid'"),
    ("businesses", "table_count", "INTEGER"),
    ("businesses", "crm_provider", "VARCHAR(32) DEFAULT 'webhook'"),
    ("businesses", "crm_webhook_url", "VARCHAR(512) DEFAULT ''"),
    ("businesses", "crm_api_key", "VARCHAR(255) DEFAULT ''"),
    ("businesses", "crm_enabled", "BOOLEAN DEFAULT FALSE"),
    ("subscriptions", "bot_channel", "VARCHAR(16) DEFAULT 'none'"),
    ("payment_records", "bot_channel", "VARCHAR(16) DEFAULT 'none'"),
    ("customers", "email", "VARCHAR(255) DEFAULT ''"),
    ("customers", "notes", "TEXT DEFAULT ''"),
    ("customers", "tags", "VARCHAR(255) DEFAULT ''"),
    ("customers", "source", "VARCHAR(64) DEFAULT ''"),
    ("appointments", "service_name", "VARCHAR(255) DEFAULT ''"),
    ("appointments", "service_duration_minutes", "INTEGER"),
    ("subscriptions", "addon_codes", "TEXT DEFAULT '[]'"),
    ("payment_records", "addon_codes", "TEXT DEFAULT '[]'"),
    ("subscriptions", "addon_qty", "TEXT"),
    ("payment_records", "addon_qty", "TEXT"),
    ("payment_records", "kind", "VARCHAR(32) DEFAULT 'subscription'"),
    ("customers", "stage", "VARCHAR(32) DEFAULT 'new'"),
    ("products", "variant_group", "VARCHAR(64) DEFAULT ''"),
    ("products", "color", "VARCHAR(64) DEFAULT ''"),
    ("products", "modification", "VARCHAR(128) DEFAULT ''"),
    ("subscriptions", "builder_config", "JSON"),
    ("subscriptions", "pending_builder_config", "JSON"),
    ("payment_records", "reject_reason", "TEXT DEFAULT ''"),
    ("users", "is_platform_admin", "BOOLEAN DEFAULT FALSE"),
    ("payment_records", "provider", "VARCHAR(32) DEFAULT 'manual'"),
    ("payment_records", "order_id", "VARCHAR(64)"),
    ("payment_records", "provider_txn_id", "VARCHAR(64) DEFAULT ''"),
    ("payment_records", "card_last4", "VARCHAR(4) DEFAULT ''"),
    ("payment_records", "card_brand", "VARCHAR(16) DEFAULT ''"),
]

# ALTER TABLE ADD COLUMN cannot carry UNIQUE on SQLite, so indexes get their own pass.
INDEX_PATCHES: list[str] = [
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_payment_records_order_id ON payment_records (order_id)",
]


def _ensure_columns(sync_conn) -> None:
    """Add post-create_all columns on SQLite and PostgreSQL alike."""
    dialect = sync_conn.dialect.name
    if dialect not in ("sqlite", "postgresql"):
        logger.warning("Skipping column patches on unsupported dialect %s", dialect)
        return

    for table, column, coltype in COLUMN_PATCHES:
        if dialect == "sqlite":
            sqlite_type = coltype.replace("BOOLEAN DEFAULT FALSE", "BOOLEAN DEFAULT 0")
            sqlite_type = sqlite_type.replace("TIMESTAMP", "DATETIME")
            rows = sync_conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()
            if column in {r[1] for r in rows}:
                continue
            sync_conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {sqlite_type}")
        else:
            sync_conn.exec_driver_sql(
                f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {coltype}"
            )
    for statement in INDEX_PATCHES:
        sync_conn.exec_driver_sql(statement)


def _sqlite_make_column_nullable(sync_conn, table: str, column: str) -> None:
    info = sync_conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()
    if not info:
        return
    target = next((row for row in info if row[1] == column), None)
    if target is None or int(target[3] or 0) == 0:
        return
    parts: list[str] = []
    names: list[str] = []
    for _cid, name, ctype, notnull, dflt, pk in info:
        names.append(name)
        spec = [name, ctype or "TEXT"]
        if pk:
            spec.append("PRIMARY KEY")
        if name != column and int(notnull or 0):
            spec.append("NOT NULL")
        if dflt is not None:
            spec.append(f"DEFAULT {dflt}")
        parts.append(" ".join(spec))
    cols = ", ".join(names)
    sync_conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
    sync_conn.exec_driver_sql(f"CREATE TABLE {table}__new ({', '.join(parts)})")
    # Identifiers come from PRAGMA table_info of a hard-coded table name, never user input.
    sync_conn.exec_driver_sql(f"INSERT INTO {table}__new ({cols}) SELECT {cols} FROM {table}")  # nosec B608
    sync_conn.exec_driver_sql(f"DROP TABLE {table}")
    sync_conn.exec_driver_sql(f"ALTER TABLE {table}__new RENAME TO {table}")
    if table == "appointments":
        sync_conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_appointments_resource_time "
            "ON appointments (resource_id, starts_at, ends_at)"
        )
        sync_conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_appointments_service_id ON appointments (service_id)"
        )
        sync_conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_appointments_business_id ON appointments (business_id)"
        )
        sync_conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_appointments_customer_id ON appointments (customer_id)"
        )
    sync_conn.exec_driver_sql("PRAGMA foreign_keys=ON")


def _ensure_appointment_service_nullable(sync_conn) -> None:
    dialect = sync_conn.dialect.name
    if dialect == "postgresql":
        sync_conn.exec_driver_sql("ALTER TABLE appointments ALTER COLUMN service_id DROP NOT NULL")
    elif dialect == "sqlite":
        _sqlite_make_column_nullable(sync_conn, "appointments", "service_id")


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_ensure_columns)
        await conn.run_sync(_ensure_appointment_service_nullable)
    from app.db.session import SessionLocal

    async with SessionLocal() as session:
        try:
            await load_platform(session)
        except Exception:
            logger.exception("Failed to load platform settings")
        try:
            from sqlalchemy import select

            from app.core.textutil import looks_like_utf8_mojibake, repair_utf8_mojibake
            from app.db.models import User

            users = (await session.execute(select(User))).scalars().all()
            fixed = 0
            for u in users:
                if looks_like_utf8_mojibake(u.full_name or ""):
                    u.full_name = repair_utf8_mojibake(u.full_name)
                    fixed += 1
            if fixed:
                await session.commit()
                logger.info("Repaired UTF-8 mojibake in %s user full_name(s)", fixed)
        except Exception:
            logger.exception("Failed to repair user name encoding")
    logger.info(
        "%s started (debug=%s, base_url=%s)",
        settings.app_name,
        settings.debug,
        settings.base_url,
    )

    import asyncio
    import os

    from app.services.telegram_admin import should_embed_bot_polling

    poll_task: asyncio.Task | None = None
    # Pytest lifespan contexts must not long-poll real Telegram tokens.
    if not os.environ.get("PYTEST_CURRENT_TEST") and should_embed_bot_polling():
        from app.bot.run import run_polling_supervisor

        poll_task = asyncio.create_task(
            run_polling_supervisor(poll_interval=10),
            name="embed-bot-polling",
        )
        logger.info(
            "Embedded Telegram polling supervisor started "
            "(local BASE_URL; set EMBED_BOT_POLLING=false if a separate bot process runs)"
        )

    try:
        yield
    finally:
        if poll_task is not None:
            poll_task.cancel()
            with suppress(asyncio.CancelledError):
                await poll_task


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    # SpaCsrf inner; SpaCutover next; SessionMiddleware outer (added last).
    from app.core.csrf import SpaCsrfMiddleware

    app.add_middleware(SpaCsrfMiddleware)
    app.add_middleware(SpaCutoverMiddleware)
    app.add_middleware(LanguageMiddleware)
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key,
        session_cookie=settings.session_cookie_name,
        max_age=settings.session_max_age,
        same_site="lax",
        https_only=not settings.debug,
    )

    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
    mount_spa_assets(app)
    app.state.templates = templates

    app.include_router(auth.router)
    app.include_router(spa_auth.router)
    app.include_router(spa_cabinet.router)
    app.include_router(workspace.router)
    app.include_router(dashboard.router)
    app.include_router(catalog.router)
    app.include_router(orders.router)
    app.include_router(public.router)
    app.include_router(miniapp.router)
    app.include_router(admin.router)
    app.include_router(marketing.router)
    app.include_router(telegram_webhook.router)
    app.include_router(payments.router)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/ready")
    async def ready():
        """Readiness probe: liveness plus a real round-trip to the database."""
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        except Exception:
            logger.exception("Readiness probe failed")
            return JSONResponse({"status": "not-ready", "database": "error"}, status_code=503)
        return {"status": "ready", "database": "ok"}

    @app.get("/")
    async def landing(request: Request, user=Depends(get_current_user)):
        ref = request.query_params.get("ref")
        if ref:
            request.session["referral_code"] = ref.upper()
        ctx = {
            "ref": (ref or request.session.get("referral_code") or "").upper() or None,
            "user": user,
            **brand_ctx(),
            **pop_flash(request),
        }
        return templates.TemplateResponse(request, "landing.html", ctx)

    def _error_page(request: Request, status_code: int, title: str, message: str):
        return templates.TemplateResponse(
            request,
            "error.html",
            {
                "status_code": status_code,
                "title": title,
                "message": message,
                **brand_ctx(),
                **pop_flash(request),
            },
            status_code=status_code,
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        accept = request.headers.get("accept", "")
        wants_html = "text/html" in accept or accept == "" or "*/*" in accept

        if exc.status_code == 401:
            if "application/json" in accept and "text/html" not in accept:
                return JSONResponse({"detail": exc.detail}, status_code=401)
            return RedirectResponse("/auth/login", status_code=302)

        if wants_html and exc.status_code == 404:
            return _error_page(
                request,
                404,
                tr("Сторінку не знайдено"),
                tr("Такої сторінки немає. Перевірте адресу або поверніться на головну."),
            )

        if wants_html and exc.status_code == 403:
            return _error_page(
                request,
                403,
                tr("Доступ заборонено"),
                tr("У вас немає прав для перегляду цієї сторінки."),
            )

        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    return app


app = create_app()
