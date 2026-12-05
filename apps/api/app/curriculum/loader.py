from pathlib import Path

import yaml

from app.curriculum.content_models import LessonContent, VocabEntry

# repo-root/content (this file: apps/api/app/curriculum/loader.py)
CONTENT_DIR = Path(__file__).resolve().parents[4] / "content"


def load_lessons(content_dir: Path = CONTENT_DIR) -> list[LessonContent]:
    lessons = []
    for f in sorted((content_dir / "lessons").glob("*.yaml")):
        try:
            lessons.append(LessonContent.model_validate(yaml.safe_load(f.read_text(encoding="utf-8"))))
        except Exception as e:  # report which file is broken
            raise ValueError(f"Invalid lesson file {f.name}: {e}") from e
    slugs = [l.slug for l in lessons]
    if len(set(slugs)) != len(slugs):
        raise ValueError("Duplicate lesson slugs")
    return lessons


def load_vocab(content_dir: Path = CONTENT_DIR) -> list[VocabEntry]:
    raw = yaml.safe_load((content_dir / "vocabulary.yaml").read_text(encoding="utf-8"))
    words = [VocabEntry.model_validate(r) for r in raw]
    keys = [(w.article, w.lemma) for w in words]
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate vocabulary entries")
    return words
