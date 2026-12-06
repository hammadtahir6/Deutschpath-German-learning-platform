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


# ---------------- summary (basic for everyone, analytics for plans that include it) ----------------
from datetime import date, datetime, timedelta, timezone  # noqa: E402

from sqlalchemy import func  # noqa: E402

from app.assessments.models import Assessment, AssessmentAttempt  # noqa: E402
from app.billing.entitlements import aware, current_plan  # noqa: E402
from app.progress.models import ExerciseAttempt, VocabReview  # noqa: E402
from app.revision.router import revision_for  # noqa: E402


def _active_days(db: Session, user: User) -> set[date]:
    days = {aware(t).date() for (t,) in db.execute(select(ExerciseAttempt.created_at).where(ExerciseAttempt.user_id == user.id))}
    days |= {aware(t).date() for (t,) in db.execute(select(LessonProgress.completed_at).where(
        LessonProgress.user_id == user.id, LessonProgress.completed_at.is_not(None)))}
    return days


def streak(days: set[date], today: date) -> int:
    cur = today if today in days else today - timedelta(days=1)
    n = 0
    while cur in days:
        n, cur = n + 1, cur - timedelta(days=1)
    return n


@router.get("/progress/summary")
def summary(user: User = Depends(current_user), db: Session = Depends(get_db)):
    plan, ents = current_plan(db, user)
    today = datetime.now(timezone.utc).date()
    days = _active_days(db, user)
    completed = db.scalar(select(func.count()).select_from(LessonProgress).where(LessonProgress.user_id == user.id, LessonProgress.status == "completed")) or 0
    total = db.scalar(select(func.count()).select_from(Lesson).where(Lesson.status == "published")) or 0
    learned = db.scalar(select(func.count()).select_from(VocabReview).where(VocabReview.user_id == user.id, VocabReview.reps > 0)) or 0
    out = {"plan": plan.code, "basic": {"lessons_completed": completed, "lessons_total": total, "words_learned": learned,
                                        "streak_days": streak(days, today), "active_days": len(days)},
           "analytics": None,
           "notes": ["Streaks and activity show how often you practise. They are not a measure of your German level."]}
    if ents.get("analytics", {}).get("enabled"):
        ex_by_day: dict[date, int] = {}
        for (t,) in db.execute(select(ExerciseAttempt.created_at).where(ExerciseAttempt.user_id == user.id)):
            ex_by_day[aware(t).date()] = ex_by_day.get(aware(t).date(), 0) + 1
        les_by_day: dict[date, int] = {}
        for (t,) in db.execute(select(LessonProgress.completed_at).where(LessonProgress.user_id == user.id, LessonProgress.completed_at.is_not(None))):
            les_by_day[aware(t).date()] = les_by_day.get(aware(t).date(), 0) + 1
        week = [today - timedelta(days=i) for i in range(6, -1, -1)]
        ivs = [r for (r,) in db.execute(select(VocabReview.interval_days).where(VocabReview.user_id == user.id, VocabReview.reps > 0))]
        hist = db.execute(select(AssessmentAttempt, Assessment.title).join(Assessment, Assessment.id == AssessmentAttempt.assessment_id)
                          .where(AssessmentAttempt.user_id == user.id, AssessmentAttempt.status == "completed")
                          .order_by(AssessmentAttempt.id.desc()).limit(10)).all()
        out["analytics"] = {
            "weekly_activity": [{"date": d.isoformat(), "exercises": ex_by_day.get(d, 0), "lessons": les_by_day.get(d, 0)} for d in week],
            "skills": [t for t in revision_for(db, user)["topics"]],
            "retention": {"learning": sum(1 for i in ivs if i < 7), "mature": sum(1 for i in ivs if i >= 7)},
            "assessments": [{"id": a.id, "title": t, "percent": round(a.score * 100 / a.total), "finished_at": aware(a.finished_at).isoformat()} for a, t in hist],
        }
    return out
