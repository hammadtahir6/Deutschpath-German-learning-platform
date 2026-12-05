from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.auth.deps import current_user, same_origin
from app.core.db import get_db
from app.profiles.models import Profile
from app.progress.models import VocabReview
from app.roadmap.service import GOAL_FOCUS
from app.users.models import User
from app.vocabulary.models import VocabWord
from app.vocabulary.router import _out
from app.vocabulary.srs import next_state

router = APIRouter(prefix="/vocabulary/review", tags=["vocabulary-review"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stats(db: Session, user: User) -> dict:
    now = _now()
    due = db.scalar(select(func.count()).select_from(VocabReview).where(VocabReview.user_id == user.id, VocabReview.due_at <= now))
    seen = select(VocabReview.word_id).where(VocabReview.user_id == user.id)
    new = db.scalar(select(func.count()).select_from(VocabWord).where(VocabWord.status == "published", VocabWord.id.not_in(seen)))
    learned = db.scalar(select(func.count()).select_from(VocabReview).where(VocabReview.user_id == user.id, VocabReview.reps > 0))
    return {"due": due, "new_available": new, "learned": learned}


@router.get("/queue")
def queue(limit: int = Query(20, ge=1, le=50), new: int = Query(10, ge=0, le=30), category: str | None = None,
          user: User = Depends(current_user), db: Session = Depends(get_db)):
    now = _now()
    due_rows = db.execute(
        select(VocabWord).join(VocabReview, VocabReview.word_id == VocabWord.id)
        .where(VocabReview.user_id == user.id, VocabReview.due_at <= now, VocabWord.status == "published",
               *([VocabWord.category == category] if category else []))
        .order_by(VocabReview.due_at).limit(limit)
    ).scalars().all()
    items = [{**_out(w), "is_new": False} for w in due_rows]
    prof = db.get(Profile, user.id)
    focus = GOAL_FOCUS.get(prof.goal, []) if prof and prof.goal else []
    room = min(new, limit - len(items))
    if room > 0:
        seen = select(VocabReview.word_id).where(VocabReview.user_id == user.id)
        fresh = db.scalars(select(VocabWord).where(VocabWord.status == "published", VocabWord.id.not_in(seen), *([VocabWord.category == category] if category else []))
                           .order_by(*([case((VocabWord.category.in_(focus), 0), else_=1)] if focus else []), VocabWord.id)
                           .limit(room)).all()
        items += [{**_out(w), "is_new": True} for w in fresh]
    return {"items": items, "stats": _stats(db, user), "focus_categories": focus}


@router.get("/stats")
def stats(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _stats(db, user)


class RateIn(BaseModel):
    word_id: int
    rating: Literal["again", "hard", "good", "easy"]


@router.post("", dependencies=[Depends(same_origin)])
def rate(body: RateIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not db.scalar(select(VocabWord.id).where(VocabWord.id == body.word_id, VocabWord.status == "published")):
        raise HTTPException(404, "Word not found.")
    row = db.scalar(select(VocabReview).where(VocabReview.user_id == user.id, VocabReview.word_id == body.word_id))
    now = _now()
    if not row:
        row = VocabReview(user_id=user.id, word_id=body.word_id, due_at=now, interval_days=0, ease=2.5, reps=0, lapses=0)
        db.add(row)
    row.interval_days, row.ease, row.reps, row.lapses, row.due_at = next_state(
        row.interval_days, row.ease, row.reps, row.lapses, body.rating, now)
    db.commit()
    return {"word_id": row.word_id, "interval_days": row.interval_days, "due_at": row.due_at.isoformat(), "reps": row.reps}
