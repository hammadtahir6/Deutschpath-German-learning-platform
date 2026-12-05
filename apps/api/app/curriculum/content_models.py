"""Pydantic schemas that validate lesson and vocabulary content files."""
import re
from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, field_validator, model_validator


def norm(s: str) -> str:
    s = re.sub(r"[.,!?;:]", "", s.strip().casefold())
    return re.sub(r"\s+", " ", s)


class Bilingual(BaseModel):
    en: str
    ur: str


class Explanation(BaseModel):
    en: str
    ur: str | None = None  # Urdu explanations for exercises are optional in the demo


class Example(BaseModel):
    de: str
    en: str
    ur: str


class Section(BaseModel):
    heading: str
    en: str
    ur: str
    examples: list[Example] = []


class _Ex(BaseModel):
    id: str
    tag: str
    prompt: str
    explanation: Explanation


class MultipleChoice(_Ex):
    type: Literal["multiple_choice"]
    options: list[str] = Field(min_length=2)
    answer: str

    @model_validator(mode="after")
    def _check(self):
        if len({norm(o) for o in self.options}) != len(self.options):
            raise ValueError(f"{self.id}: duplicate options")
        if self.answer not in self.options:
            raise ValueError(f"{self.id}: answer must be one of the options")
        return self


class FillBlank(_Ex):
    type: Literal["fill_blank"]
    answers: list[str] = Field(min_length=1)

    @field_validator("prompt")
    @classmethod
    def _blank(cls, v: str) -> str:
        if "___" not in v:
            raise ValueError("fill_blank prompt needs ___")
        return v


class WordOrder(_Ex):
    type: Literal["word_order"]
    words: list[str] = Field(min_length=2)
    answers: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self):
        want = sorted(norm(w) for w in self.words)
        for a in self.answers:
            if sorted(norm(a).split()) != want:
                raise ValueError(f"{self.id}: answer {a!r} does not use exactly the given words")
        return self


class Matching(_Ex):
    type: Literal["matching"]
    pairs: list[tuple[str, str]] = Field(min_length=2)

    @model_validator(mode="after")
    def _check(self):
        lefts = [norm(a) for a, _ in self.pairs]
        if len(set(lefts)) != len(lefts):
            raise ValueError(f"{self.id}: duplicate left items")
        return self


Exercise = Annotated[Union[MultipleChoice, FillBlank, WordOrder, Matching], Field(discriminator="type")]


class LessonContent(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9-]+$")
    title: str
    level: Literal["basics", "A1"]
    module: str
    position: int
    minutes: int = Field(ge=1, le=120)
    reviewed: bool = False
    objectives: list[str] = Field(min_length=1)
    intro: Bilingual
    sections: list[Section] = Field(min_length=1)
    exercises: list[Exercise] = Field(min_length=3)
    summary: Bilingual

    @model_validator(mode="after")
    def _unique_ids(self):
        ids = [e.id for e in self.exercises]
        if len(set(ids)) != len(ids):
            raise ValueError(f"{self.slug}: duplicate exercise ids")
        return self


class VocabEntry(BaseModel):
    lemma: str
    article: Literal["der", "die", "das"] | None = None
    plural: str | None = None
    en: str
    ur: str
    ex: str
    cat: str
    level: Literal["basics", "A1"] = "A1"
