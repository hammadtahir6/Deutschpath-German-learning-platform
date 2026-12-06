import json
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assessments.content import AssessmentContent
from app.assessments.models import Assessment, AssessmentAttempt
from app.auth.deps import current_user, same_origin
from app.billing.entitlements import aware, current_plan, now_utc, require_entitlement
from app.core.db import get_db
from app.curriculum.checking import check, public_exercise
from app.curriculum.content_models import LessonContent
from app.curriculum.models import Lesson
from app.progress.models import ExerciseAttempt
from app.users.models import User

router = APIRouter(prefix="/assessments", tags=["assessments"])
GRACE = timedelta(seconds=30)
NEEDS_PLAN = "Assessments are included in the Scholar plan."


def _lessons(db: Session) -> dict[str, tuple[Lesson, LessonContent]]:
    return {l.slug: (l, LessonContent.model_validate_json(l.body_json)) for l in db.scalars(select(Lesson).where(Lesson.status == "published"))}


def _content(a: Assessment) -> AssessmentContent:
    return AssessmentContent.model_validate_json(a.body_json)


def _get(db: Session, slug: str) -> Assessment:
    a = db.scalar(select(Assessment).where(Assessment.slug == slug, Assessment.status == "published"))
    if not a:
        raise HTTPException(404, "Assessment not found.")
    return a


@router.get("")
def list_assessments(user: User = Depends(current_user), db: Session = Depends(get_db)):
    _, ents = current_plan(db, user)
    out = []
    for a in db.scalars(select(Assessment).where(Assessment.status == "published").order_by(Assessment.id)):
        c = _content(a)
        done = db.scalars(select(AssessmentAttempt).where(AssessmentAttempt.user_id == user.id, AssessmentAttempt.assessment_id == a.id,
                                                          AssessmentAttempt.status == "completed")).all()
        best = max((round(d.score * 100 / d.total) for d in done), default=None)
        out.append({"slug": a.slug, "title": a.title, "description": c.description, "level": c.level, "minutes": c.minutes,
                    "questions": len(c.items), "pass_percent": c.pass_percent, "attempts": len(done), "best_percent": best})
    order = {"basics": 0, "A1": 1, "A2": 2, "B1": 3, "B2": 4}
    out.sort(key=lambda x: (order.get(x["level"], 9), x["title"]))   # Basics first, then A1, ...
    return {"entitled": bool(ents.get("weekly_assessments", {}).get("enabled")), "items": out}


def _serve(attempt: AssessmentAttempt, lessons) -> list[dict]:
    items = []
    for ref in json.loads(attempt.items_json):
        row, content = lessons[ref["lesson"]]
        ex = next(e for e in content.exercises if e.id == ref["exercise"])
        items.append({"key": f"{ref['lesson']}:{ref['exercise']}", "lesson_slug": row.slug, "lesson_title": row.title, "exercise": public_exercise(ex)})
    return items


@router.post("/{slug}/start", dependencies=[Depends(same_origin)])
def start(slug: str, user: User = Depends(require_entitlement("weekly_assessments", NEEDS_PLAN)), db: Session = Depends(get_db)):
    a = _get(db, slug)
    c, now = _content(a), now_utc()
    attempt = db.scalar(select(AssessmentAttempt).where(AssessmentAttempt.user_id == user.id, AssessmentAttempt.assessment_id == a.id,
                                                        AssessmentAttempt.status == "in_progress").order_by(AssessmentAttempt.id.desc()))
    if attempt and aware(attempt.expires_at) <= now:
        attempt.status = "expired"
        attempt = None
    if not attempt:
        attempt = AssessmentAttempt(user_id=user.id, assessment_id=a.id, started_at=now, expires_at=now + timedelta(minutes=c.minutes),
                                    total=len(c.items), items_json=json.dumps([r.model_dump() for r in c.items]))
        db.add(attempt)
    db.commit()
    return {"attempt_id": attempt.id, "title": a.title, "expires_at": aware(attempt.expires_at).isoformat(), "minutes": c.minutes,
            "items": _serve(attempt, _lessons(db))}


class SubmitIn(BaseModel):
    answers: dict[str, Any]


def _own(db: Session, user: User, aid: int) -> AssessmentAttempt:
    at = db.scalar(select(AssessmentAttempt).where(AssessmentAttempt.id == aid, AssessmentAttempt.user_id == user.id))
    if not at:
        raise HTTPException(404, "Attempt not found.")
    return at


@router.post("/attempts/{aid}/submit", dependencies=[Depends(same_origin)])
def submit(aid: int, body: SubmitIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    at, now = _own(db, user, aid), now_utc()
    if at.status == "completed":
        raise HTTPException(409, "This attempt was already submitted.")
    if at.status == "expired" or now > aware(at.expires_at) + GRACE:
        at.status = "expired"
        db.commit()
        raise HTTPException(410, "Time is up. This attempt can no longer be submitted. Start a new attempt.")
    a = db.get(Assessment, at.assessment_id)
    c, lessons = _content(a), _lessons(db)
    results, score = [], 0
    for ref in json.loads(at.items_json):
        row, content = lessons[ref["lesson"]]
        ex = next(e for e in content.exercises if e.id == ref["exercise"])
        key = f"{ref['lesson']}:{ref['exercise']}"
        given = body.answers.get(key)
        correct, answer = check(ex, given) if given is not None else (False, check(ex, None)[1])
        score += int(correct)
        db.add(ExerciseAttempt(user_id=user.id, lesson_id=row.id, exercise_id=ex.id, tag=ex.tag, correct=correct, created_at=now))
        results.append({"key": key, "lesson_slug": row.slug, "lesson_title": row.title, "prompt": ex.prompt, "tag": ex.tag,
                        "answered": given is not None, "your_answer": given, "correct": correct, "correct_answer": answer,
                        "explanation": ex.explanation.model_dump()})
    percent = round(score * 100 / at.total)
    out = {"score": score, "total": at.total, "percent": percent, "passed": percent >= c.pass_percent, "pass_percent": c.pass_percent, "items": results}
    at.status, at.score, at.finished_at, at.result_json = "completed", score, now, json.dumps(out)
    db.commit()
    return {"attempt_id": at.id, "title": a.title, **out}


@router.get("/attempts")
def history(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(AssessmentAttempt, Assessment.title).join(Assessment, Assessment.id == AssessmentAttempt.assessment_id)
                      .where(AssessmentAttempt.user_id == user.id, AssessmentAttempt.status == "completed")
                      .order_by(AssessmentAttempt.id.desc()).limit(30)).all()
    return [{"id": at.id, "title": t, "score": at.score, "total": at.total, "percent": round(at.score * 100 / at.total),
             "finished_at": aware(at.finished_at).isoformat()} for at, t in rows]


@router.get("/attempts/{aid}")
def review(aid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    at = _own(db, user, aid)
    if at.status != "completed" or not at.result_json:
        raise HTTPException(409, "This attempt has no result yet.")
    return {"attempt_id": at.id, "title": db.get(Assessment, at.assessment_id).title, **json.loads(at.result_json)}
