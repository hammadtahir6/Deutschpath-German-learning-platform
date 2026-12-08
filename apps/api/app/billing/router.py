import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai_tutor.usage import month_start, tutor_used_this_month
from app.auth.deps import current_user, same_origin
from app.billing.entitlements import (GRACE_DAYS, PERIOD_DAYS, activate_subscription, aware, current_plan, describe, entitlements_of,
                                      get_subscription, now_utc)
from app.billing.models import Payment, Plan, Subscription, WebhookEvent
from app.billing.provider import billing_mode, get_provider
from app.core.config import settings
from app.core.db import get_db
from app.practice.usage import practice_used_today
from app.users.models import User

router = APIRouter(prefix="/billing", tags=["billing"])


def _plan_out(db: Session, p: Plan) -> dict:
    return {"code": p.code, "name": p.name, "price_pkr_monthly": p.price_pkr_monthly,
            "features": [describe(k, e) for k, e in entitlements_of(db, p).items()]}


@router.get("/plans")
def plans(db: Session = Depends(get_db)):
    return {"billing_mode": billing_mode(), "currency": "PKR",
            "plans": [_plan_out(db, p) for p in db.scalars(select(Plan).where(Plan.active).order_by(Plan.price_pkr_monthly))]}


@router.get("/subscription")
def subscription(user: User = Depends(current_user), db: Session = Depends(get_db)):
    plan, ents = current_plan(db, user)
    sub = get_subscription(db, user)
    usage = {}
    pl = ents.get("practice_sessions_per_day")
    if pl and pl["enabled"]:
        usage["practice"] = {"used": practice_used_today(db, user), "limit": pl["limit"], "period": "today"}
    ai = ents.get("ai_messages_per_month")
    if ai and ai["enabled"]:
        usage["ai"] = {"used": tutor_used_this_month(db, user), "limit": ai["limit"], "period": "this month"}
    return {
        "billing_mode": billing_mode(), "plan": _plan_out(db, plan),
        "status": sub.status if sub else "free",
        "stored_plan": db.get(Plan, sub.plan_id).code if sub else "free",
        "period_end": aware(sub.current_period_end).isoformat() if sub and sub.current_period_end else None,
        "cancel_at_period_end": bool(sub and sub.cancel_at_period_end),
        "grace_until": aware(sub.grace_until).isoformat() if sub and sub.grace_until else None,
        "provider": sub.provider if sub else "none", "usage": usage,
    }


class CheckoutIn(BaseModel):
    plan_code: str


@router.post("/checkout", dependencies=[Depends(same_origin)])
def checkout(body: CheckoutIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not user.email_verified:
        raise HTTPException(403, "Verify your email address before upgrading. Check your inbox, or resend the email from Settings.")
    plan = db.scalar(select(Plan).where(Plan.code == body.plan_code, Plan.active))
    if not plan or plan.code == "free":
        raise HTTPException(404, "Unknown plan.")
    provider = get_provider()
    if provider is None:
        raise HTTPException(503, "Payments are not available yet. No payment was taken.")
    out = provider.start_checkout(db, user, plan)
    return {"activated": out.activated, "message": out.message, "redirect_url": out.redirect_url}


@router.post("/cancel", dependencies=[Depends(same_origin)])
def cancel(user: User = Depends(current_user), db: Session = Depends(get_db)):
    sub = get_subscription(db, user)
    if not sub or sub.status not in ("active", "trialing", "past_due"):
        raise HTTPException(409, "You have no active subscription to cancel.")
    sub.cancel_at_period_end = True
    db.commit()
    return {"cancel_at_period_end": True, "access_until": aware(sub.current_period_end).isoformat() if sub.current_period_end else None}


@router.post("/resume", dependencies=[Depends(same_origin)])
def resume(user: User = Depends(current_user), db: Session = Depends(get_db)):
    sub = get_subscription(db, user)
    end = aware(sub.current_period_end) if sub else None
    if not sub or not sub.cancel_at_period_end or not end or end <= now_utc():
        raise HTTPException(409, "There is no pending cancellation to undo.")
    sub.cancel_at_period_end = False
    db.commit()
    return {"cancel_at_period_end": False}


@router.get("/history")
def history(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Payment, Plan.name).join(Plan, Plan.id == Payment.plan_id)
                      .where(Payment.user_id == user.id).order_by(Payment.id.desc()).limit(50)).all()
    return [{"date": aware(p.created_at).isoformat(), "plan": name, "amount_pkr": p.amount_pkr, "status": p.status, "provider": p.provider}
            for p, name in rows]


# ---------- provider webhooks (generic, signed, idempotent) ----------
class WebhookEventIn(BaseModel):
    id: str
    type: str
    user_id: int
    plan_code: str | None = None
    amount_pkr: int = 0
    provider_ref: str | None = None
    period_days: int = PERIOD_DAYS


@router.post("/webhook/{provider}")
async def webhook(provider: str, request: Request, db: Session = Depends(get_db)):
    secret = settings.payment_webhook_secret
    if not secret:
        raise HTTPException(503, "Webhooks are not configured.")
    raw = await request.body()
    given = request.headers.get("x-deutschpath-signature", "")
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(given, expected):
        raise HTTPException(401, "Invalid signature.")
    try:
        ev = WebhookEventIn.model_validate(json.loads(raw))
    except Exception:
        raise HTTPException(422, "Malformed event.")
    db.add(WebhookEvent(provider=provider, provider_event_id=ev.id, event_type=ev.type, payload_json=raw.decode()[:4000], received_at=now_utc()))
    try:
        db.flush()
    except IntegrityError:  # already processed: acknowledge without repeating side effects
        db.rollback()
        return {"status": "duplicate"}
    user = db.get(User, ev.user_id)
    plan = db.scalar(select(Plan).where(Plan.code == ev.plan_code)) if ev.plan_code else None
    if not user:
        db.commit()
        return {"status": "ignored"}
    if ev.type == "payment_succeeded" and plan:
        activate_subscription(db, user, plan, provider, ev.provider_ref, ev.period_days)
        db.add(Payment(user_id=user.id, plan_id=plan.id, amount_pkr=ev.amount_pkr, status="succeeded", provider=provider,
                       provider_ref=ev.provider_ref, created_at=now_utc()))
    elif ev.type == "payment_failed":
        sub = get_subscription(db, user)
        if sub:
            sub.status = "past_due"
            sub.grace_until = (aware(sub.current_period_end) or now_utc()) + timedelta(days=GRACE_DAYS)
            db.add(Payment(user_id=user.id, plan_id=sub.plan_id, amount_pkr=ev.amount_pkr, status="failed", provider=provider,
                           provider_ref=ev.provider_ref, created_at=now_utc()))
    elif ev.type == "subscription_cancelled":
        sub = get_subscription(db, user)
        if sub:
            sub.cancel_at_period_end = True
    db.commit()
    return {"status": "processed"}
