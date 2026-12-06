from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator

from app.curriculum.content_models import LessonContent
from app.curriculum.loader import CONTENT_DIR


class Ref(BaseModel):
    lesson: str
    exercise: str


class AssessmentContent(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9-]+$")
    title: str
    description: str
    level: str
    minutes: int = Field(ge=1, le=120)
    pass_percent: int = Field(ge=1, le=100)
    reviewed: bool = False
    items: list[Ref] = Field(min_length=5)

    @model_validator(mode="after")
    def _unique(self):
        keys = [(r.lesson, r.exercise) for r in self.items]
        if len(set(keys)) != len(keys):
            raise ValueError(f"{self.slug}: duplicate items")
        return self


def load_assessments(lessons: list[LessonContent], content_dir: Path = CONTENT_DIR) -> list[AssessmentContent]:
    known = {(l.slug, e.id) for l in lessons for e in l.exercises}
    out = []
    for f in sorted((content_dir / "assessments").glob("*.yaml")):
        try:
            a = AssessmentContent.model_validate(yaml.safe_load(f.read_text(encoding="utf-8")))
        except Exception as e:
            raise ValueError(f"Invalid assessment file {f.name}: {e}") from e
        missing = [(r.lesson, r.exercise) for r in a.items if (r.lesson, r.exercise) not in known]
        if missing:
            raise ValueError(f"{f.name}: unknown exercise references {missing}")
        out.append(a)
    return out
