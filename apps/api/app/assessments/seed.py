from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assessments.content import load_assessments
from app.assessments.models import Assessment
from app.curriculum.loader import CONTENT_DIR, load_lessons


def seed_assessments(db: Session, content_dir: Path = CONTENT_DIR) -> int:
    items = load_assessments(load_lessons(content_dir), content_dir)
    for a in items:
        row = db.scalar(select(Assessment).where(Assessment.slug == a.slug))
        if not row:
            row = Assessment(slug=a.slug, title=a.title, body_json="")
            db.add(row)
        row.title, row.body_json, row.status = a.title, a.model_dump_json(), "published"
    db.commit()
    return len(items)
