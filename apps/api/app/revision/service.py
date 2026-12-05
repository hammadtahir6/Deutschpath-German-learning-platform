"""Deterministic revision engine. Pure functions: attempts in, explained recommendations out. No AI.
A topic is only rated when there is enough evidence; otherwise it is reported as 'not enough data'."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

WINDOW_DAYS = 14
RECENT_DAYS = 7
MIN_ATTEMPTS = 3
WEAK_ACCURACY = 0.7
MIN_RECENT_WRONG = 2

TAG_LABEL = {"articles": "article", "accusative": "accusative", "verb_conjugation": "verb conjugation",
             "word_order": "word order", "vocabulary": "vocabulary", "pronunciation": "pronunciation",
             "formality": "du/Sie", "numbers": "number"}
TAG_VOCAB = {"vocabulary": "Greetings", "numbers": "Numbers", "verb_conjugation": "Verbs"}


def tag_label(tag: str) -> str:
    return TAG_LABEL.get(tag, tag.replace("_", " "))


@dataclass(frozen=True)
class Attempt:
    tag: str
    correct: bool
    lesson_slug: str
    created_at: datetime


def _q(n: int) -> str:
    return f"{n} question{'' if n == 1 else 's'}"


def build_revision(attempts: list[Attempt], now: datetime, lesson_titles: dict[str, str]) -> dict:
    cutoff, recent_cutoff = now - timedelta(days=WINDOW_DAYS), now - timedelta(days=RECENT_DAYS)
    window = [a for a in attempts if a.created_at >= cutoff]
    by_tag: dict[str, list[Attempt]] = {}
    for a in window:
        by_tag.setdefault(a.tag, []).append(a)

    topics, weak = [], []
    for tag, rows in by_tag.items():
        n, wrong = len(rows), sum(1 for r in rows if not r.correct)
        wrong_7d = sum(1 for r in rows if not r.correct and r.created_at >= recent_cutoff)
        accuracy = round(1 - wrong / n, 2)
        is_weak = (n >= MIN_ATTEMPTS and accuracy < WEAK_ACCURACY) or wrong_7d >= MIN_RECENT_WRONG
        status = "weak" if is_weak else "not_enough_data" if n < MIN_ATTEMPTS else "ok"
        topics.append({"tag": tag, "label": tag_label(tag), "attempts": n, "wrong": wrong, "wrong_7d": wrong_7d,
                       "accuracy": accuracy, "status": status})
        if is_weak:
            weak.append((tag, rows, n, wrong, wrong_7d, accuracy))
    topics.sort(key=lambda t: (-t["wrong_7d"], -t["wrong"], t["tag"]))

    recs = []
    for tag, rows, n, wrong, wrong_7d, accuracy in sorted(weak, key=lambda w: (-w[4], -w[3], w[0])):
        label = tag_label(tag)
        when = "this week" if wrong_7d else f"in the last {WINDOW_DAYS} days"
        count = wrong_7d or wrong
        missed_in = Counter(r.lesson_slug for r in rows if not r.correct)
        top = sorted(missed_in.items(), key=lambda kv: (-kv[1], kv[0]))[:2]
        recs.append({
            "tag": tag, "label": label,
            "reason": f"Recommended because you missed {count} {label} {_q(count).split(' ', 1)[1]} {when}.",
            "detail": f"Accuracy in this topic: {round(accuracy * 100)}% over {n} attempt{'' if n == 1 else 's'} in the last {WINDOW_DAYS} days.",
            "lessons": [{"slug": s, "title": lesson_titles.get(s, s)} for s, _ in top],
            "vocab_category": TAG_VOCAB.get(tag),
        })

    notes = [f"Based only on your answers in the last {WINDOW_DAYS} days. A topic is rated once you have at least {MIN_ATTEMPTS} attempts.",
             "This shows where practice may help. It is not a measure of your German level."]
    return {"window_days": WINDOW_DAYS, "total_attempts": len(window), "topics": topics, "recommendations": recs, "notes": notes}
