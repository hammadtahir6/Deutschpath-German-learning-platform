from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import current_user
from app.billing.entitlements import current_plan
from app.core.db import get_db
from app.curriculum.content_models import LessonContent
from app.curriculum.models import Lesson, Level, Module
from app.profiles.models import Profile
from app.progress.models import LessonProgress
from app.revision.router import revision_for
from app.roadmap.service import LessonInfo, build_roadmap
from app.users.models import User
from app.vocabulary.review_router import _stats

router = APIRouter(prefix="/roadmap", tags=["roadmap"])


@router.get("")
def roadmap(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(Profile, user.id)
    if not p or not p.onboarding_complete:
        raise HTTPException(409, "Complete onboarding first.")
    rows = db.execute(
        select(Lesson, Level.code, Module.title).join(Module, Lesson.module_id == Module.id)
        .join(Level, Module.level_id == Level.id).where(Lesson.status == "published")
    ).all()
    lessons = [LessonInfo(l.slug, l.title, code, mtitle, LessonContent.model_validate_json(l.body_json).minutes, l.position)
               for l, code, mtitle in rows]
    done = set(db.scalars(
        select(Lesson.slug).join(LessonProgress, LessonProgress.lesson_id == Lesson.id)
        .where(LessonProgress.user_id == user.id, LessonProgress.status == "completed")
    ))
    profile = {"current_level": p.current_level, "target_level": p.target_level, "goal": p.goal,
               "daily_minutes": p.daily_minutes, "explanation_language": p.explanation_language, "target_date": p.target_date}
    _, ents = current_plan(db, user)
    rev = revision_for(db, user)["recommendations"] if ents.get("personalized_revision", {}).get("enabled") else []
    return build_roadmap(profile, lessons, done, _stats(db, user), date.today(), rev)
