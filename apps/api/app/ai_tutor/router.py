import json
import re
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai_tutor.grounding import snippets_for
from app.ai_tutor.models import AiConversation, AiMessage, AiUsage
from app.ai_tutor.prompts import SCENARIOS, system_prompt, wrap_user
from app.ai_tutor.providers import ProviderError, estimate_cost, get_provider
from app.ai_tutor.usage import tutor_used_last_minute, tutor_used_this_month
from app.auth.deps import current_user, same_origin
from app.billing.entitlements import current_plan
from app.core.config import settings
from app.core.db import get_db
from app.users.models import User

router = APIRouter(prefix="/ai", tags=["ai-tutor"])
DISCLAIMER = "AI replies can contain mistakes. They are not official exam scoring and do not assess pronunciation."
PER_MINUTE = 8


class Change(BaseModel):
    from_: str = Field(alias="from")
    to: str
    why: str


class CorrectionCard(BaseModel):
    corrected: str
    explanation: str
    changes: list[Change] = []


def _quota(db: Session, user: User):
    _, ents = current_plan(db, user)
    tutor = ents.get("ai_tutor", {}).get("enabled", False)
    msgs = ents.get("ai_messages_per_month", {})
    return tutor, (msgs.get("limit") if msgs.get("enabled") else None)


@router.get("/status")
def status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    entitled, limit = _quota(db, user)
    reason = "upgrade_required" if not entitled else "ok" if settings.ai_available else "not_configured"
    return {"available": reason == "ok", "reason": reason, "mock": settings.ai_provider == "mock",
            "usage": {"used": tutor_used_this_month(db, user), "limit": limit}, "scenarios": SCENARIOS, "disclaimer": DISCLAIMER}


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    conversation_id: int | None = None
    language: Literal["ur", "en", "both"] = "both"
    mode: Literal["explain", "correct", "practice"] = "explain"
    scenario: str | None = None


def _parse_card(text: str) -> CorrectionCard | None:
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return CorrectionCard.model_validate(json.loads(t))
    except (ValueError, ValidationError):
        return None


@router.post("/chat", dependencies=[Depends(same_origin)])
def chat(body: ChatIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    entitled, limit = _quota(db, user)
    if not entitled:
        raise HTTPException(403, "The AI tutor is included in the AI Pro plan.")
    provider = get_provider()
    if provider is None:
        raise HTTPException(503, "The AI tutor is not available right now.")
    if body.scenario is not None and body.scenario not in SCENARIOS:
        raise HTTPException(422, "Unknown scenario.")
    if tutor_used_last_minute(db, user) >= PER_MINUTE:
        raise HTTPException(429, "You are sending messages too quickly. Please wait a minute.")
    used = tutor_used_this_month(db, user)
    if limit is not None and used >= limit:
        raise HTTPException(429, f"You have used your {limit} AI messages for this month.")

    conv = None
    if body.conversation_id is not None:
        conv = db.scalar(select(AiConversation).where(AiConversation.id == body.conversation_id, AiConversation.user_id == user.id))
        if not conv:
            raise HTTPException(404, "Conversation not found.")
    history = []
    if conv:
        rows = db.scalars(select(AiMessage).where(AiMessage.conversation_id == conv.id).order_by(AiMessage.id.desc()).limit(10)).all()
        history = [{"role": m.role, "content": wrap_user(m.content) if m.role == "user" else m.content} for m in reversed(rows)]
    system = system_prompt(body.language, body.mode, body.scenario, snippets_for(db, body.message))
    try:
        result = provider.complete(system, history + [{"role": "user", "content": wrap_user(body.message)}])
    except ProviderError:
        raise HTTPException(502, "The tutor could not answer right now. Please try again. This did not use your allowance.")
    reply = result.text.strip()[:4000]
    if not reply:
        raise HTTPException(502, "The tutor returned an empty answer. Please try again.")

    now = datetime.now(timezone.utc)
    if not conv:
        conv = AiConversation(user_id=user.id, title=body.message[:40], created_at=now)
        db.add(conv)
        db.flush()
    card = _parse_card(reply) if body.mode == "correct" else None
    db.add(AiMessage(conversation_id=conv.id, role="user", content=body.message, created_at=now))
    db.add(AiMessage(conversation_id=conv.id, role="assistant", content=reply, created_at=now))
    db.add(AiUsage(user_id=user.id, conversation_id=conv.id, provider=provider.name, model=provider.model, input_tokens=result.input_tokens,
                   output_tokens=result.output_tokens, est_cost_usd=estimate_cost(result.input_tokens, result.output_tokens), created_at=now))
    db.commit()
    return {"conversation_id": conv.id, "reply": reply, "card": card.model_dump(by_alias=True) if card else None,
            "usage": {"used": used + 1, "limit": limit}, "disclaimer": DISCLAIMER, "mock": provider.name == "mock"}


@router.get("/conversations")
def conversations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AiConversation).where(AiConversation.user_id == user.id).order_by(AiConversation.id.desc()).limit(30))
    return [{"id": c.id, "title": c.title} for c in rows]


@router.get("/conversations/{cid}")
def conversation(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = db.scalar(select(AiConversation).where(AiConversation.id == cid, AiConversation.user_id == user.id))
    if not c:
        raise HTTPException(404, "Conversation not found.")
    msgs = db.scalars(select(AiMessage).where(AiMessage.conversation_id == cid).order_by(AiMessage.id))
    return {"id": c.id, "title": c.title, "messages": [{"role": m.role, "content": m.content} for m in msgs]}


@router.delete("/conversations/{cid}", status_code=204, dependencies=[Depends(same_origin)])
def delete_conversation(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = db.scalar(select(AiConversation).where(AiConversation.id == cid, AiConversation.user_id == user.id))
    if not c:
        raise HTTPException(404, "Conversation not found.")
    db.delete(c)
    db.commit()
