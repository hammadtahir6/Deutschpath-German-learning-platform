import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.curriculum.content_models import LessonContent
from app.curriculum.models import Lesson

_WORD = re.compile(r"[a-zäöüßA-ZÄÖÜ]{3,}")


def _tokens(text: str) -> set[str]:
    return {w.lower() for w in _WORD.findall(text)}


def snippets_for(db: Session, message: str, limit: int = 2) -> list[str]:
    """Pick the approved lesson sections that best overlap with the learner's message (deterministic keyword overlap)."""
    q = _tokens(message)
    scored = []
    for row in db.scalars(select(Lesson).where(Lesson.status == "published")):
        for s in LessonContent.model_validate_json(row.body_json).sections:
            text = f"{s.heading} {s.en} " + " ".join(x.de for x in s.examples)
            score = len(q & _tokens(text))
            if score:
                scored.append((-score, row.title, s.heading, f"[{row.title} / {s.heading}] {s.en}"[:600]))
    scored.sort()
    return [s[3] for s in scored[:limit]]
