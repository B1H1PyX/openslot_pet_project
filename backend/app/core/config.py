from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_SECRET_KEY_LENGTH = 32

WEAK_SECRET_KEYS = {
    "",
    "dev-secret-change-me",
    "change-me",
    "change-me-in-production-use-long-random-string",
    "changeme",
    "secret",
    "password",
}


DEFAULT_ADMIN_EMAIL = "admin@bookbot.local"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "OpenSlot"
    app_tagline: str = "Клієнти бачать вільні слоти й записуються самі"
    secret_key: str = "dev-secret-change-me"  # noqa: S105 - refused outside DEBUG
    debug: bool = True
    database_url: str = "sqlite+aiosqlite:///./bookbot.db"
    redis_url: str = "redis://localhost:6379/0"
    base_url: str = "http://127.0.0.1:8000"
    # Legacy alias; Pro is the default paid plan
    subscription_price_uah: int = 799
    plan_start_price_uah: int = 0
    plan_basic_price_uah: int = 399
    plan_pro_price_uah: int = 799
    plan_plus_price_uah: int = 1299
    # Business has no fixed price — negotiated individually via /contacts.
    # Shown as a "від" anchor so the enterprise tier reads as premium, not vague.
    plan_business_from_uah: int = 2499
    # Annual prepay: pay for (12 - annual_months_free) months, get 12.
    annual_months_free: int = 2
    plan_start_max_services: int = 1
    plan_basic_max_services: int = 5
    plan_pro_max_services: int = 15
    plan_plus_max_services: int = 40
    plan_business_max_services: int = 200
    plan_start_max_blocks: int = 5
    plan_basic_max_blocks: int = 25
    plan_pro_max_blocks: int = 80
    plan_plus_max_blocks: int = 200
    plan_business_max_blocks: int = 1000
    plan_basic_portfolio_limit: int = 6
    plan_pro_portfolio_limit: int = 20
    plan_plus_portfolio_limit: int = 50
    plan_business_portfolio_limit: int = 200
    plan_start_max_products: int = 8
    plan_basic_max_products: int = 40
    plan_pro_max_products: int = 150
    plan_plus_max_products: int = 400
    plan_business_max_products: int = 2000
    plan_start_max_projects: int = 1
    plan_basic_max_projects: int = 1
    plan_pro_max_projects: int = 2
    plan_plus_max_projects: int = 5
    plan_business_max_projects: int = 20
    plan_start_max_members: int = 1
    plan_basic_max_members: int = 1
    plan_pro_max_members: int = 3
    plan_plus_max_members: int = 6
    plan_business_max_members: int = 21
    addon_text_uah: int = 50
    addon_miniapp_uah: int = 150
    addon_both_uah: int = 250
    addon_crm_uah: int = 50
    addon_email_uah: int = 30
    # The bundled test-card gateway is the default so the checkout works out of the box.
    acquiring_provider: str = "sandbox"
    acquiring_enabled: bool = True
    payment_sandbox_secret: str = ""
    payment_sandbox_public: bool = False
    checkout_ttl_minutes: int = 30
    liqpay_public_key: str = ""
    liqpay_private_key: str = ""
    mono_token: str = ""
    referral_discount_percent: int = 20
    trial_days: int = 14
    referral_trial_days: int = 30
    signup_bonus_uah: int = 100
    referral_referrer_bonus_uah: int = 50
    referral_referee_bonus_uah: int = 50
    payment_instructions: str = "Оплатіть підписку в кабінеті — після зарахування доступ оновиться."
    admin_emails: str = DEFAULT_ADMIN_EMAIL
    contact_email: str = "hello@openslot.local"
    # Legacy full URL; prefer SUPPORT_BOT_USERNAME / platform support_telegram_username.
    contact_telegram: str = "https://t.me/OpenSlotSupport"
    # Platform support bot (hosted by the same supervisor as tenant bots).
    support_bot_token: str = ""
    support_bot_username: str = "OpenSlotSupport"
    # Optional explicit webhook secret; if empty and token is set, a stable
    # digest is derived. Webhook rejects requests when the secret is blank.
    support_bot_webhook_secret: str = ""
    session_cookie_name: str = "bookbot_session"
    session_max_age: int = 60 * 60 * 24 * 14
    max_service_image_mb: int = 3
    log_level: str = "INFO"
    log_json: bool = False
    sql_echo: bool = False
    # When True and BASE_URL is not public, uvicorn hosts tenant bots via
    # long-polling so /app/bot works without a second process. Compose sets
    # this to false on the api service because the dedicated `bot` container
    # runs `python -m app.bot.run` instead.
    embed_bot_polling: bool = True
    sentry_dsn: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    def model_post_init(self, __context) -> None:
        """Refuse to boot a public deployment with forgeable sessions or a guessable admin."""
        key = (self.secret_key or "").strip()
        weak_key = key.lower() in WEAK_SECRET_KEYS or len(key) < MIN_SECRET_KEY_LENGTH
        # DEBUG defaults to true for a friction-free local start, so also catch a
        # public https deployment that forgot to turn it off.
        looks_public = self.base_url.startswith("https://") and not any(
            host in self.base_url for host in ("localhost", "127.0.0.1", ".local", ".test")
        )
        if self.debug and not (looks_public and weak_key):
            return
        if weak_key:
            raise RuntimeError(
                "Небезпечний SECRET_KEY для продакшену: потрібен випадковий рядок "
                f"щонайменше на {MIN_SECRET_KEY_LENGTH} символів. Згенеруйте його командою "
                'python -c "import secrets; print(secrets.token_urlsafe(48))" '
                "або залиште DEBUG=true для локального запуску."
            )
        if not self.debug and DEFAULT_ADMIN_EMAIL in self.admin_email_set:
            raise RuntimeError(
                "ADMIN_EMAILS містить демо-адресу. Вкажіть реальний email адміністратора, "
                "інакше будь-хто може зареєструватися з нею й отримати /admin."
            )

    @property
    def admin_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()
