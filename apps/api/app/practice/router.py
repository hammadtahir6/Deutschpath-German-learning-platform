import hashlib
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import current_user, same_origin
from app.billing.entitlements import current_plan
from app.core.db import get_db
from app.curriculum.checking import public_exercise
from app.curriculum.content_models import LessonContent
from app.curriculum.models import Lesson
from app.practice.models import PracticeSession
from app.practice.usage import practice_used_today
from app.progress.models import ExerciseAttempt
from app.users.models import User

router = APIRouter(prefix="/practice", tags=["practice"])


def _limit(db: Session, user: User):
    _, ents = current_plan(db, user)
    e = ents.get("practice_sessions_per_day", {})
    return e.get("limit") if e.get("enabled") else 0


@router.get("/status")
def status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    limit, used = _limit(db, user), practice_used_today(db, user)
    return {"limit": limit, "used_today": used, "remaining": None if limit is None else max(0, limit - used)}


class SessionIn(BaseModel):
    size: int = Field(10, ge=5, le=20)


@router.post("/session", dependencies=[Depends(same_origin)])
def session(body: SessionIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    limit = _limit(db, user)
    if limit is not None and practice_used_today(db, user) >= limit:
        raise HTTPException(429, f"You have used today's {limit} practice sessions on your plan. Come back tomorrow or upgrade for unlimited practice.")
    last: dict[tuple[str, str], bool] = {}
    for a, slug in db.execute(select(ExerciseAttempt, Lesson.slug).join(Lesson, Lesson.id == ExerciseAttempt.lesson_id)
                               .where(ExerciseAttempt.user_id == user.id).order_by(ExerciseAttempt.created_at)):
        last[(slug, a.exercise_id)] = a.correct
    today = datetime.now(timezone.utc).date().isoformat()
    cands = []
    for lesson in db.scalars(select(Lesson).where(Lesson.status == "published").order_by(Lesson.position)):
        for ex in LessonContent.model_validate_json(lesson.body_json).exercises:
            seen = last.get((lesson.slug, ex.id))
            rank = 0 if seen is False else 1 if seen is None else 2   # missed first, then unseen, then known
            mix = hashlib.sha1(f"{today}:{user.id}:{lesson.slug}:{ex.id}".encode()).hexdigest()
            cands.append(((rank, mix), lesson, ex))
    cands.sort(key=lambda c: c[0])
    db.add(PracticeSession(user_id=user.id, created_at=datetime.now(timezone.utc)))
    db.commit()
    items = [{"lesson_slug": l.slug, "lesson_title": l.title, "exercise": public_exercise(e)} for _, l, e in cands[:body.size]]
    return {"items": items, "remaining": None if limit is None else max(0, limit - practice_used_today(db, user))}
