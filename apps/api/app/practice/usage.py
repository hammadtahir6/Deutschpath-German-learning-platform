from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.practice.models import PracticeSession
from app.users.models import User


def practice_used_today(db: Session, user: User) -> int:
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(select(func.count()).select_from(PracticeSession).where(PracticeSession.user_id == user.id, PracticeSession.created_at >= start)) or 0
