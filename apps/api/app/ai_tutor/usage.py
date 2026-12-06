from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai_tutor.models import AiUsage
from app.users.models import User


def month_start(now: datetime | None = None) -> datetime:
    n = now or datetime.now(timezone.utc)
    return n.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def tutor_used_this_month(db: Session, user: User) -> int:
    return db.scalar(select(func.count()).select_from(AiUsage).where(AiUsage.user_id == user.id, AiUsage.created_at >= month_start())) or 0


def tutor_used_last_minute(db: Session, user: User) -> int:
    since = datetime.now(timezone.utc) - timedelta(seconds=60)
    return db.scalar(select(func.count()).select_from(AiUsage).where(AiUsage.user_id == user.id, AiUsage.created_at >= since)) or 0
