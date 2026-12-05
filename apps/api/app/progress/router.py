from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import current_user, same_origin
from app.core.db import get_db
from app.curriculum.models import Lesson
from app.progress.models import LessonProgress
from app.users.models import User

router = APIRouter(tags=["progress"])


@router.post("/lessons/{slug}/complete", dependencies=[Depends(same_origin)])
def complete(slug: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lesson = db.scalar(select(Lesson).where(Lesson.slug == slug, Lesson.status == "published"))
    if not lesson:
        raise HTTPException(404, "Lesson not found.")
    row = db.scalar(select(LessonProgress).where(LessonProgress.user_id == user.id, LessonProgress.lesson_id == lesson.id))
    if not row:
        row = LessonProgress(user_id=user.id, lesson_id=lesson.id)
        db.add(row)
    if row.status != "completed":
        row.status, row.completed_at = "completed", datetime.now(timezone.utc)
    db.commit()
    return {"slug": slug, "status": row.status}


@router.get("/progress/lessons")
def my_progress(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Lesson.slug, LessonProgress.status).join(LessonProgress, LessonProgress.lesson_id == Lesson.id)
        .where(LessonProgress.user_id == user.id)
    ).all()
    return [{"slug": s, "status": st} for s, st in rows]
