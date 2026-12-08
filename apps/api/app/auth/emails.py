from fastapi import BackgroundTasks
from sqlalchemy.orm import Session

from app.auth import tokens
from app.core.config import settings
from app.mailer import service as mail
from app.mailer import templates
from app.users.models import User


def queue_verification(db: Session, user: User, background: BackgroundTasks) -> None:
    raw = tokens.create_token(db, user, "verify_email", tokens.VERIFY_TTL)
    subject, text, html = templates.verify_email(f"{settings.app_base_url}/verify-email?token={raw}")
    background.add_task(mail.send_email, user.email, subject, text, html)


def queue_reset(db: Session, user: User, background: BackgroundTasks) -> None:
    raw = tokens.create_token(db, user, "reset_password", tokens.RESET_TTL)
    subject, text, html = templates.reset_email(f"{settings.app_base_url}/reset-password?token={raw}")
    background.add_task(mail.send_email, user.email, subject, text, html)
