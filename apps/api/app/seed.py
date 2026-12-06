"""Seed everything (idempotent). Run: python -m app.seed"""
from sqlalchemy.orm import Session

from app.assessments.seed import seed_assessments
from app.billing.seed import seed_billing
from app.core.db import SessionLocal
from app.curriculum.seed import seed_all


def seed_everything(db: Session) -> dict:
    out = seed_all(db)
    seed_billing(db)
    out["assessments"] = seed_assessments(db)
    return out


if __name__ == "__main__":
    with SessionLocal() as session:
        print("Seeded:", seed_everything(session))
