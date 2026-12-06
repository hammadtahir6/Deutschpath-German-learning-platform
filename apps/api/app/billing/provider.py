"""Payment provider abstraction. No real provider is integrated yet.
'dev' is a development-only simulation: it activates a plan WITHOUT taking money and is refused in production."""
import uuid
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy.orm import Session

from app.billing.entitlements import activate_subscription, now_utc
from app.billing.models import Payment, Plan
from app.core.config import settings
from app.users.models import User


@dataclass
class CheckoutOutcome:
    activated: bool
    message: str
    redirect_url: str | None = None


class BillingProvider(Protocol):
    name: str
    def start_checkout(self, db: Session, user: User, plan: Plan) -> CheckoutOutcome: ...


class DevBillingProvider:
    name = "dev"

    def start_checkout(self, db: Session, user: User, plan: Plan) -> CheckoutOutcome:
        ref = f"dev-{uuid.uuid4().hex[:12]}"
        activate_subscription(db, user, plan, provider="dev", ref=ref)
        db.add(Payment(user_id=user.id, plan_id=plan.id, amount_pkr=plan.price_pkr_monthly, status="dev_simulated",
                       provider="dev", provider_ref=ref, created_at=now_utc()))
        db.commit()
        return CheckoutOutcome(True, "Development billing: the plan was activated and no real payment was taken.")


def get_provider() -> BillingProvider | None:
    if settings.payment_provider == "dev" and settings.environment != "production":
        return DevBillingProvider()
    return None


def billing_mode() -> str:
    return "dev" if get_provider() else "disabled"
