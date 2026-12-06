"""Plans, entitlements and the effective-plan rules. Prices and limits live in the database (admin-configurable)."""
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import current_user
from app.billing.models import Plan, PlanEntitlement, Subscription
from app.core.db import get_db
from app.users.models import User

GRACE_DAYS = 7
PERIOD_DAYS = 30

# key -> (enabled, limit) per plan; limit None = unlimited
SEED = {
    "free": {"practice_sessions_per_day": (True, 2), "weekly_assessments": (False, None), "personalized_revision": (False, None),
             "analytics": (False, None), "ai_tutor": (False, None), "ai_messages_per_month": (False, None)},
    "scholar": {"practice_sessions_per_day": (True, None), "weekly_assessments": (True, None), "personalized_revision": (True, None),
                "analytics": (True, None), "ai_tutor": (False, None), "ai_messages_per_month": (False, None)},
    "ai_pro": {"practice_sessions_per_day": (True, None), "weekly_assessments": (True, None), "personalized_revision": (True, None),
               "analytics": (True, None), "ai_tutor": (True, None), "ai_messages_per_month": (True, 100)},
}
PLAN_SEED = [("free", "Free", 0), ("scholar", "Scholar", 499), ("ai_pro", "AI Pro", 999)]
LABELS = {"practice_sessions_per_day": "Practice sessions", "weekly_assessments": "Weekly assessments",
          "personalized_revision": "Personalized revision", "analytics": "Learning analytics",
          "ai_tutor": "AI tutor", "ai_messages_per_month": "AI messages"}


def aware(d: datetime | None) -> datetime | None:
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def effective_plan_code(status: str, plan_code: str, period_end, grace_until, now: datetime) -> str:
    """Which plan's entitlements apply right now. Pure function."""
    end, grace = aware(period_end), aware(grace_until)
    if status in ("active", "trialing"):
        return plan_code if (end is None or end > now) else "free"
    if status == "past_due":  # payment failed: keep access during the grace period
        return plan_code if (grace and grace > now) else "free"
    return "free"


def entitlements_of(db: Session, plan: Plan) -> dict:
    rows = db.scalars(select(PlanEntitlement).where(PlanEntitlement.plan_id == plan.id))
    return {r.key: {"enabled": r.enabled, "limit": r.limit_value} for r in rows}


def get_subscription(db: Session, user: User) -> Subscription | None:
    return db.scalar(select(Subscription).where(Subscription.user_id == user.id))


def current_plan(db: Session, user: User, now: datetime | None = None) -> tuple[Plan, dict]:
    now = now or now_utc()
    sub, code = get_subscription(db, user), "free"
    if sub:
        sub_plan = db.get(Plan, sub.plan_id)
        code = effective_plan_code(sub.status, sub_plan.code, sub.current_period_end, sub.grace_until, now)
    plan = db.scalar(select(Plan).where(Plan.code == code))
    return plan, entitlements_of(db, plan)


def require_entitlement(key: str, message: str):
    def dep(user: User = Depends(current_user), db: Session = Depends(get_db)) -> User:
        _, ents = current_plan(db, user)
        if not ents.get(key, {}).get("enabled"):
            raise HTTPException(403, message)
        return user
    return dep


def describe(key: str, ent: dict) -> dict:
    limit = ent.get("limit")
    unit = {"practice_sessions_per_day": "per day", "ai_messages_per_month": "per month"}.get(key, "")
    text = LABELS.get(key, key)
    if ent["enabled"] and limit is not None:
        text += f": {limit} {unit}".rstrip()
    elif ent["enabled"] and key in ("practice_sessions_per_day", "ai_messages_per_month"):
        text += ": unlimited"
    return {"key": key, "label": text, "enabled": ent["enabled"]}


def activate_subscription(db: Session, user: User, plan: Plan, provider: str, ref: str | None, days: int = PERIOD_DAYS) -> Subscription:
    now = now_utc()
    sub = get_subscription(db, user)
    if sub is None:
        sub = Subscription(user_id=user.id, plan_id=plan.id, started_at=now)
        db.add(sub)
        base = now
    else:
        old_end = aware(sub.current_period_end)
        same = sub.plan_id == plan.id and sub.status == "active" and old_end and old_end > now
        base = old_end if same else now   # renewing the same plan extends; switching plans starts a fresh period
    sub.plan_id, sub.status, sub.cancel_at_period_end, sub.grace_until = plan.id, "active", False, None
    sub.current_period_end, sub.provider, sub.provider_ref = base + timedelta(days=days), provider, ref
    return sub
