from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import service as auth_service
from app.auth.deps import same_origin
from app.core.db import get_db
from app.curriculum.checking import check, public_exercise
from app.curriculum.content_models import LessonContent
from app.curriculum.models import Course, Lesson, Level, Module
from app.progress.models import ExerciseAttempt

router = APIRouter(tags=["curriculum"])
NOTICE = "Demo content, not yet reviewed by a qualified German teacher."


def _lesson(db: Session, slug: str) -> LessonContent:
    row = db.scalar(select(Lesson).where(Lesson.slug == slug, Lesson.status == "published"))
    if not row:
        raise HTTPException(404, "Lesson not found.")
    return LessonContent.model_validate_json(row.body_json)


@router.get("/courses")
def courses(db: Session = Depends(get_db)):
    out = []
    for c in db.scalars(select(Course).where(Course.status == "published").order_by(Course.id)):
        levels = []
        for lv in db.scalars(select(Level).where(Level.course_id == c.id).order_by(Level.position)):
            mods = []
            for m in db.scalars(select(Module).where(Module.level_id == lv.id).order_by(Module.position)):
                rows = db.scalars(
                    select(Lesson).where(Lesson.module_id == m.id, Lesson.status == "published").order_by(Lesson.position)
                )
                lessons = [
                    {"slug": r.slug, "title": r.title, "position": r.position,
                     "minutes": LessonContent.model_validate_json(r.body_json).minutes}
                    for r in rows
                ]
                if lessons:
                    mods.append({"title": m.title, "lessons": lessons})
            levels.append({"code": lv.code, "modules": mods})
        out.append({"slug": c.slug, "title": c.title, "notice": NOTICE, "levels": levels})
    return out


@router.get("/lessons/{slug}")
def lesson(slug: str, db: Session = Depends(get_db)):
    l = _lesson(db, slug)
    d = l.model_dump(exclude={"exercises"})
    d["exercises"] = [public_exercise(e) for e in l.exercises]
    d["notice"] = NOTICE
    return d


class CheckIn(BaseModel):
    exercise_id: str
    response: Any


@router.post("/lessons/{slug}/check", dependencies=[Depends(same_origin)])
def check_answer(slug: str, body: CheckIn, request: Request, db: Session = Depends(get_db)):
    row = db.scalar(select(Lesson).where(Lesson.slug == slug, Lesson.status == "published"))
    if not row:
        raise HTTPException(404, "Lesson not found.")
    ex = next((e for e in LessonContent.model_validate_json(row.body_json).exercises if e.id == body.exercise_id), None)
    if not ex:
        raise HTTPException(404, "Exercise not found.")
    correct, answer = check(ex, body.response)
    user = auth_service.user_for_token(db, request.cookies.get(auth_service.COOKIE))
    if user:  # signed-in learners feed the revision engine; anonymous checks are not stored
        db.add(ExerciseAttempt(user_id=user.id, lesson_id=row.id, exercise_id=ex.id, tag=ex.tag,
                               correct=correct, created_at=datetime.now(timezone.utc)))
        db.commit()
    return {"correct": correct, "correct_answer": answer, "explanation": ex.explanation.model_dump(), "tag": ex.tag}
