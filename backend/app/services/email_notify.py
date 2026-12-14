"""Transactional email helper for appointment reminders."""

from __future__ import annotations

import contextlib
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings

logger = logging.getLogger("app.email")


async def send_email(to_email: str, subject: str, body: str) -> bool:
    to_email = (to_email or "").strip()
    if not to_email or "@" not in to_email:
        return False
    settings = get_settings()
    host = (getattr(settings, "smtp_host", "") or "").strip()
    sender = (getattr(settings, "smtp_from", "") or settings.contact_email or "").strip()
    if not host or not sender:
        logger.info("Skip email to %s: SMTP is not configured", to_email)
        return False
    message = EmailMessage()
    message["From"] = sender
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body)
    port = int(getattr(settings, "smtp_port", 587) or 587)
    user = getattr(settings, "smtp_user", "") or ""
    password = getattr(settings, "smtp_password", "") or ""
    try:
        with smtplib.SMTP(host, port, timeout=10) as smtp:
            smtp.ehlo()
            with contextlib.suppress(smtplib.SMTPException):
                smtp.starttls()
            if user:
                smtp.login(user, password)
            smtp.send_message(message)
        return True
    except Exception:
        logger.exception("Failed to send email to %s", to_email)
        return False
