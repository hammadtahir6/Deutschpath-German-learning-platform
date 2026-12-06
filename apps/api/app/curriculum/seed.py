"""Load content files into the database (idempotent). Run: python -m app.curriculum.seed"""
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.curriculum.loader import CONTENT_DIR, load_lessons, load_vocab
from app.curriculum.models import Course, Lesson, Level, Module
from app.vocabulary.models import VocabWord

COURSE_SLUG = "german-foundations-demo"
LEVEL_ORDER = {"basics": 0, "A1": 1}


def seed_all(db: Session, content_dir: Path = CONTENT_DIR) -> dict:
    lessons, vocab = load_lessons(content_dir), load_vocab(content_dir)

    course = db.scalar(select(Course).where(Course.slug == COURSE_SLUG))
    if not course:
        course = Course(slug=COURSE_SLUG, title="German foundations and A1 (demo, unreviewed)")
        db.add(course)
        db.flush()
    course.status = "published"

    levels: dict[str, Level] = {}
    modules: dict[tuple[str, str], Module] = {}
    for l in lessons:
        if l.level not in levels:
            lv = db.scalar(select(Level).where(Level.course_id == course.id, Level.code == l.level))
            if not lv:
                lv = Level(course_id=course.id, code=l.level, position=LEVEL_ORDER[l.level])
                db.add(lv)
                db.flush()
            levels[l.level] = lv
        key = (l.level, l.module)
        if key not in modules:
            m = db.scalar(select(Module).where(Module.level_id == levels[l.level].id, Module.title == l.module))
            if not m:
                m = Module(level_id=levels[l.level].id, title=l.module, position=l.position)
                db.add(m)
                db.flush()
            m.position = min(m.position, l.position)
            modules[key] = m
        row = db.scalar(select(Lesson).where(Lesson.slug == l.slug))
        if not row:
            row = Lesson(slug=l.slug, module_id=modules[key].id, title=l.title)
            db.add(row)
        row.module_id, row.title, row.position = modules[key].id, l.title, l.position
        row.objective = "; ".join(l.objectives)
        row.body_json = l.model_dump_json()
        row.status = "published"

    for w in vocab:
        row = db.scalar(select(VocabWord).where(VocabWord.lemma == w.lemma, VocabWord.article == w.article))
        if not row:
            row = VocabWord(lemma=w.lemma, article=w.article, meaning_en="", meaning_ur="")
            db.add(row)
        row.plural, row.meaning_en, row.meaning_ur = w.plural, w.en, w.ur
        row.example_de, row.category, row.level_code, row.status = w.ex, w.cat, w.level, "published"
    db.commit()
    return {"lessons": len(lessons), "words": len(vocab)}


if __name__ == "__main__":
    from app.seed import seed_everything  # also seeds plans and assessments

    with SessionLocal() as session:
        print("Seeded:", seed_everything(session))
