"""Deterministic spaced-repetition scheduler (SM-2 style). Pure functions, no database access."""
from datetime import datetime, timedelta

RATINGS = ("again", "hard", "good", "easy")
MIN_EASE = 1.3
AGAIN_DELAY = timedelta(minutes=10)


def next_state(interval: float, ease: float, reps: int, lapses: int, rating: str, now: datetime):
    """Returns (interval_days, ease, reps, lapses, due_at)."""
    if rating == "again":
        return 0.0, max(MIN_EASE, ease - 0.2), 0, lapses + 1, now + AGAIN_DELAY
    if rating == "hard":
        ease = max(MIN_EASE, ease - 0.15)
        interval = max(1.0, interval * 1.2)
    elif rating == "good":
        interval = 1.0 if reps == 0 else 3.0 if reps == 1 else interval * ease
    elif rating == "easy":
        ease += 0.15
        interval = 3.0 if reps == 0 else max(interval * ease * 1.3, interval + 1)
    else:
        raise ValueError(f"unknown rating {rating!r}")
    interval = round(interval, 2)
    return interval, round(ease, 2), reps + 1, lapses, now + timedelta(days=interval)
