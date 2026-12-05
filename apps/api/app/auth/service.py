import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password, verify_password
from app.profiles.models import Profile
from app.users.models import AuthSession, User

COOKIE = "dp_session"
# Constant-time-ish decoy so login timing does not reveal whether an email exists.
_DECOY = hash_password("decoy-password-for-timing")


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_user(db: Session, email: str, password: str) -> User | None:
    email = email.strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        return None
    user = User(email=email, password_hash=hash_password(password))
    db.add(user)
    db.flush()
    db.add(Profile(user_id=user.id))
    db.commit()
    return user


def authenticate(db: Session, email: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    ok = verify_password(password, user.password_hash if user else _DECOY)
    return user if (user and ok) else None


def start_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(
        token_hash=_digest(token), user_id=user.id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.session_days),
    ))
    db.commit()
    return token


def user_for_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    s = db.scalar(select(AuthSession).where(AuthSession.token_hash == _digest(token)))
    if not s:
        return None
    exp = s.expires_at if s.expires_at.tzinfo else s.expires_at.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        db.delete(s)
        db.commit()
        return None
    return db.get(User, s.user_id)


def end_session(db: Session, token: str | None) -> None:
    if token and (s := db.scalar(select(AuthSession).where(AuthSession.token_hash == _digest(token)))):
        db.delete(s)
        db.commit()
