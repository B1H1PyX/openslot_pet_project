from pathlib import Path

import pytest

from app.core.config import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_weak_secret_rejected_when_not_debug():
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        Settings(debug=False, secret_key="dev-secret-change-me", _env_file=None)


def test_short_secret_rejected_when_not_debug():
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        Settings(debug=False, secret_key="too-short", _env_file=None)


def test_weak_secret_allowed_in_debug():
    s = Settings(debug=True, secret_key="dev-secret-change-me", _env_file=None)
    assert s.secret_key == "dev-secret-change-me"


def test_strong_secret_accepted_in_prod():
    s = Settings(debug=False, secret_key="k" * 48, admin_emails="ops@example.com", _env_file=None)
    assert s.debug is False


def test_demo_admin_email_rejected_in_prod():
    with pytest.raises(RuntimeError, match="ADMIN_EMAILS"):
        Settings(debug=False, secret_key="k" * 48, _env_file=None)


def test_forgotten_debug_on_public_https_with_weak_key_is_refused():
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        Settings(debug=True, base_url="https://openslot.example.com", _env_file=None)
    ok = Settings(debug=True, base_url="http://127.0.0.1:8000", _env_file=None)
    assert ok.debug is True


def test_default_contacts_use_openslot_placeholders():
    s = Settings(_env_file=None)
    assert s.contact_email == "hello@openslot.local"
    assert s.contact_telegram == "https://t.me/OpenSlotSupport"
    assert s.support_bot_username == "OpenSlotSupport"
    assert s.support_bot_token == ""


def test_env_example_uses_openslot_contact_placeholders():
    text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    assert "CONTACT_EMAIL=hello@openslot.local" in text
    assert "CONTACT_TELEGRAM=https://t.me/OpenSlotSupport" in text
    assert "SUPPORT_BOT_USERNAME=OpenSlotSupport" in text
    assert "SUPPORT_BOT_TOKEN=" in text
