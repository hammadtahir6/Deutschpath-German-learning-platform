import logging

from app.core.config import settings
from app.mailer.providers import ConsoleSender, EmailSender, SmtpSender

log = logging.getLogger("deutschpath.mail")


def get_sender() -> EmailSender | None:
    if not settings.email_available:
        return None
    if settings.email_provider == "smtp":
        return SmtpSender(settings.smtp_host, settings.smtp_port, settings.smtp_user, settings.smtp_password, settings.smtp_from, settings.smtp_security)
    return ConsoleSender()


def send_email(to: str, subject: str, text: str, html: str | None = None) -> bool:
    """Best effort. Never raises, and never logs the message body (it contains a secret link)."""
    sender = get_sender()
    if sender is None:
        log.warning("email not sent: email delivery is not configured")
        return False
    try:
        sender.send(to, subject, text, html)
        return True
    except Exception as e:  # network/SMTP errors must not break the request
        log.warning("email delivery failed: %s", type(e).__name__)
        return False
