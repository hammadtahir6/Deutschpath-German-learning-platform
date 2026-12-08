import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.users.models import EmailToken, User

VERIFY_TTL = timedelta(hours=24)
RESET_TTL = timedelta(hours=1)
COOLDOWN_SECONDS = 60


def _digest(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def recent_token(db: Session, user: User, purpose: str) -> bool:
    """True if a token of this kind was created in the last minute (prevents email flooding)."""
    since = datetime.now(timezone.utc) - timedelta(seconds=COOLDOWN_SECONDS)
    rows = db.scalars(select(EmailToken.created_at).where(EmailToken.user_id == user.id, EmailToken.purpose == purpose))
    return any(_aware(t) >= since for t in rows)


def create_token(db: Session, user: User, purpose: str, ttl: timedelta) -> str:
    """Invalidates earlier unused tokens of the same kind, then issues a new one. Returns the raw token (never stored)."""
    now = datetime.now(timezone.utc)
    for old in db.scalars(select(EmailToken).where(EmailToken.user_id == user.id, EmailToken.purpose == purpose, EmailToken.used_at.is_(None))):
        old.used_at = now
    raw = secrets.token_urlsafe(32)
    db.add(EmailToken(user_id=user.id, purpose=purpose, token_hash=_digest(raw), expires_at=now + ttl))
    db.commit()
    return raw


def consume_token(db: Session, raw: str, purpose: str) -> User | None:
    t = db.scalar(select(EmailToken).where(EmailToken.token_hash == _digest(raw), EmailToken.purpose == purpose))
    now = datetime.now(timezone.utc)
    if not t or t.used_at is not None or _aware(t.expires_at) < now:
        return None
    t.used_at = now
    db.commit()
    return db.get(User, t.user_id)
