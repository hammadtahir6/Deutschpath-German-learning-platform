from datetime import timedelta

from sqlalchemy import select

from app.billing.entitlements import now_utc
from app.billing.models import Plan, Subscription
from app.users.models import User


def grant(client, email: str, plan_code: str, days: int = 30, status: str = "active", grace_days: int | None = None):
    """Give a user a plan directly in the test database."""
    with client.session_factory() as db:
        user = db.scalar(select(User).where(User.email == email))
        plan = db.scalar(select(Plan).where(Plan.code == plan_code))
        end = now_utc() + timedelta(days=days)
        sub = Subscription(user_id=user.id, plan_id=plan.id, status=status, current_period_end=end,
                           grace_until=(now_utc() + timedelta(days=grace_days)) if grace_days is not None else None, provider="test")
        db.add(sub)
        db.commit()


def register(client, email="u@example.com", pw="a-long-password-1", verified=True):
    r = client.post("/api/v1/auth/register", json={"email": email, "password": pw})
    if verified and r.status_code == 201:
        with client.session_factory() as db:
            u = db.scalar(select(User).where(User.email == email.lower()))
            u.email_verified = True
            db.commit()
    return r
