"""Server-side answer checking and learner-safe views (answers never leave the server before checking)."""
import hashlib
from typing import Any

from app.curriculum.content_models import FillBlank, Matching, MultipleChoice, WordOrder, norm


def _shuffled(items: list[str], salt: str) -> list[str]:
    return sorted(items, key=lambda x: hashlib.sha1(f"{salt}:{x}".encode()).hexdigest())


def public_exercise(ex) -> dict:
    base = {"id": ex.id, "type": ex.type, "prompt": ex.prompt, "tag": ex.tag}
    if isinstance(ex, MultipleChoice):
        base["options"] = _shuffled(ex.options, ex.id)
    elif isinstance(ex, WordOrder):
        base["words"] = _shuffled(ex.words, ex.id)
    elif isinstance(ex, Matching):
        base["left"] = [a for a, _ in ex.pairs]
        base["right"] = _shuffled([b for _, b in ex.pairs], ex.id)
    return base


def check(ex, response: Any) -> tuple[bool, Any]:
    """Returns (correct, correct_answer_for_display). Malformed responses count as incorrect."""
    if isinstance(ex, MultipleChoice):
        return isinstance(response, str) and norm(response) == norm(ex.answer), ex.answer
    if isinstance(ex, FillBlank):
        ok = isinstance(response, str) and norm(response) in {norm(a) for a in ex.answers}
        return ok, ex.answers[0]
    if isinstance(ex, WordOrder):
        text = " ".join(response) if isinstance(response, list) else response
        ok = isinstance(text, str) and norm(text) in {norm(a) for a in ex.answers}
        return ok, ex.answers[0]
    if isinstance(ex, Matching):
        expected = {norm(a): norm(b) for a, b in ex.pairs}
        ok = (
            isinstance(response, dict)
            and {norm(str(k)): norm(str(v)) for k, v in response.items()} == expected
        )
        return ok, {a: b for a, b in ex.pairs}
    return False, None
