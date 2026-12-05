from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.deps import current_user, same_origin
from app.core.db import get_db
from app.profiles.models import Profile
from app.users.models import User

router = APIRouter(prefix="/profile", tags=["profile"])

Level = Literal["beginner", "A1", "A2", "B1", "B2", "unsure"]
Goal = Literal["study", "ausbildung", "work", "relocate", "daily", "exam", "interest"]


class OnboardingIn(BaseModel):
    current_level: Level
    goal: Goal
    explanation_language: Literal["ur", "en", "both"]
    daily_minutes: int = Field(ge=5, le=480)
    target_level: Literal["A1", "A2", "B1", "B2"]
    target_date: date | None = None


class ProfileOut(OnboardingIn):
    current_level: Level | None = None
    goal: Goal | None = None
    target_level: Literal["A1", "A2", "B1", "B2"] | None = None
    daily_minutes: int | None = None
    onboarding_complete: bool = False


@router.get("", response_model=ProfileOut)
def get_profile(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(Profile, user.id)
    return ProfileOut(
        current_level=p.current_level, goal=p.goal, explanation_language=p.explanation_language,
        daily_minutes=p.daily_minutes, target_level=p.target_level, target_date=p.target_date,
        onboarding_complete=p.onboarding_complete,
    )


@router.put("/onboarding", response_model=ProfileOut, dependencies=[Depends(same_origin)])
def save_onboarding(body: OnboardingIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(Profile, user.id)
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    p.onboarding_complete = True
    db.commit()
    return get_profile(user, db)
