from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.vocabulary.models import VocabWord

router = APIRouter(prefix="/vocabulary", tags=["vocabulary"])


def _out(w: VocabWord) -> dict:
    return {"id": w.id, "article": w.article, "lemma": w.lemma, "plural": w.plural, "meaning_en": w.meaning_en,
            "meaning_ur": w.meaning_ur, "example_de": w.example_de, "category": w.category,
            "level": w.level_code, "audio_url": w.audio_url}


@router.get("")
def list_words(category: str | None = None, level: str | None = None, q: str | None = None,
               limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    stmt = select(VocabWord).where(VocabWord.status == "published")
    if category:
        stmt = stmt.where(VocabWord.category == category)
    if level:
        stmt = stmt.where(VocabWord.level_code == level)
    if q:
        stmt = stmt.where(VocabWord.lemma.ilike(f"%{q}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    items = db.scalars(stmt.order_by(VocabWord.category, VocabWord.lemma).limit(limit).offset(offset)).all()
    return {"total": total, "items": [_out(w) for w in items]}


@router.get("/categories")
def categories(db: Session = Depends(get_db)):
    rows = db.execute(select(VocabWord.category, func.count()).where(VocabWord.status == "published")
                      .group_by(VocabWord.category).order_by(VocabWord.category)).all()
    return [{"category": c, "count": n} for c, n in rows]
