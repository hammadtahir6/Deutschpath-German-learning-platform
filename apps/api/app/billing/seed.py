"""Create plans and entitlements if missing. Never overwrites prices or limits an admin has changed."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.billing.entitlements import PLAN_SEED, SEED
from app.billing.models import Plan, PlanEntitlement


def seed_billing(db: Session) -> None:
    for code, name, price in PLAN_SEED:
        plan = db.scalar(select(Plan).where(Plan.code == code))
        if not plan:
            plan = Plan(code=code, name=name, price_pkr_monthly=price)
            db.add(plan)
            db.flush()
        have = set(db.scalars(select(PlanEntitlement.key).where(PlanEntitlement.plan_id == plan.id)))
        for key, (enabled, limit) in SEED[code].items():
            if key not in have:
                db.add(PlanEntitlement(plan_id=plan.id, key=key, enabled=enabled, limit_value=limit))
    db.commit()
