from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import current_user
from app.billing.entitlements import require_entitlement
from app.core.db import get_db
from app.curriculum.checking import public_exercise
from app.curriculum.content_models import LessonContent
from app.curriculum.models import Lesson
from app.progress.models import ExerciseAttempt
from app.revision.service import Attempt, build_revision, tag_label
from app.users.models import User

router = APIRouter(prefix="/revision", tags=["revision"],
                   dependencies=[Depends(require_entitlement("personalized_revision", "Personalized revision is included in the Scholar plan."))])
QUIZ_SIZE = 5


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def revision_for(db: Session, user: User) -> dict:
    rows = db.execute(
        select(ExerciseAttempt, Lesson.slug, Lesson.title).join(Lesson, Lesson.id == ExerciseAttempt.lesson_id)
        .where(ExerciseAttempt.user_id == user.id)
    ).all()
    attempts = [Attempt(a.tag, a.correct, slug, _aware(a.created_at)) for a, slug, _ in rows]
    titles = {slug: title for _, slug, title in rows}
    return build_revision(attempts, datetime.now(timezone.utc), titles)


@router.get("")
def revision(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return revision_for(db, user)


@router.get("/quiz")
def quiz(tag: str = Query(min_length=1, max_length=48), user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Up to 5 exercises for one topic: ones you missed first (most recent first), then unseen, then the rest."""
    last: dict[tuple[str, str], tuple[bool, datetime]] = {}
    for a, slug in db.execute(select(ExerciseAttempt, Lesson.slug).join(Lesson, Lesson.id == ExerciseAttempt.lesson_id)
                               .where(ExerciseAttempt.user_id == user.id, ExerciseAttempt.tag == tag).order_by(ExerciseAttempt.created_at)):
        last[(slug, a.exercise_id)] = (a.correct, _aware(a.created_at))
    cands = []
    for lesson in db.scalars(select(Lesson).where(Lesson.status == "published").order_by(Lesson.position)):
        content = LessonContent.model_validate_json(lesson.body_json)
        for ex in content.exercises:
            if ex.tag == tag:
                seen = last.get((lesson.slug, ex.id))
                rank = 0 if seen and not seen[0] else 1 if seen is None else 2
                recency = -seen[1].timestamp() if seen else 0
                cands.append(((rank, recency, lesson.position, ex.id), lesson, ex))
    if not cands:
        raise HTTPException(404, "No exercises found for this topic.")
    cands.sort(key=lambda c: c[0])
    items = [{"lesson_slug": l.slug, "lesson_title": l.title, "exercise": public_exercise(e)} for _, l, e in cands[:QUIZ_SIZE]]
    return {"tag": tag, "label": tag_label(tag), "items": items}
