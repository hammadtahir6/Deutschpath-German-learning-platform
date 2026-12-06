from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Plan(Base):
    __tablename__ = "plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)  # free|scholar|ai_pro
    name: Mapped[str] = mapped_column(String(64))
    price_pkr_monthly: Mapped[int] = mapped_column(Integer, default=0)  # configurable; a business hypothesis
    active: Mapped[bool] = mapped_column(default=True)
    trial_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # trial architecture, none offered yet


class PlanEntitlement(Base):
    """What a plan includes. limit_value None with enabled=True means unlimited."""
    __tablename__ = "plan_entitlements"
    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(48))
    enabled: Mapped[bool] = mapped_column(default=False)
    limit_value: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (UniqueConstraint("plan_id", "key"),)


class Subscription(Base):
    __tablename__ = "subscriptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"))
    status: Mapped[str] = mapped_column(String(24), default="active")  # active|trialing|past_due|expired
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_at_period_end: Mapped[bool] = mapped_column(default=False, server_default="0")
    grace_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider: Mapped[str] = mapped_column(String(24), default="none", server_default="none")
    provider_ref: Mapped[str | None] = mapped_column(String(80))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("user_id", name="uq_subscriptions_user_id"),)  # one subscription row per user


class Payment(Base):
    """Billing history. status 'dev_simulated' means NO real money moved (development billing)."""
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"))
    amount_pkr: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24))  # succeeded|failed|dev_simulated
    provider: Mapped[str] = mapped_column(String(24))
    provider_ref: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("provider", "provider_ref"),)


class WebhookEvent(Base):
    """Every processed provider event. The unique key makes webhook handling idempotent."""
    __tablename__ = "webhook_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(24))
    provider_event_id: Mapped[str] = mapped_column(String(80))
    event_type: Mapped[str] = mapped_column(String(48))
    payload_json: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("provider", "provider_event_id"),)
