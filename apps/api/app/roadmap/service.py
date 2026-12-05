"""Deterministic, explainable roadmap builder. Pure functions: no database, no AI.
Every recommendation carries the reason it was made, and nothing is claimed beyond the lessons that exist."""
import math
from dataclasses import dataclass
from datetime import date, timedelta

CURRENT_RANK = {"beginner": 0, "unsure": 0, "A1": 1, "A2": 2, "B1": 3, "B2": 4}
TARGET_RANK = {"A1": 1, "A2": 2, "B1": 3, "B2": 4}
LESSON_RANK = {"basics": 0, "A1": 1}
MAX_AVAILABLE_RANK = max(LESSON_RANK.values())

GOAL_LABEL = {"study": "studying in Germany", "ausbildung": "applying for an Ausbildung", "work": "working in Germany",
              "relocate": "relocating to Germany", "daily": "daily communication", "exam": "preparing for an exam",
              "interest": "personal interest"}
GOAL_FOCUS = {
    "study": ["Work & study", "Documents & travel"], "ausbildung": ["Work & study", "Documents & travel"],
    "work": ["Work & study", "Documents & travel"], "relocate": ["Documents & travel", "Places & time"],
    "daily": ["Greetings", "Food", "Places & time"], "exam": ["Greetings", "Numbers", "Verbs"],
    "interest": ["Greetings", "Food"],
}


@dataclass(frozen=True)
class LessonInfo:
    slug: str
    title: str
    level: str
    module: str
    minutes: int
    position: int


def estimate_days(minutes: list[int], daily: int) -> int:
    """Days needed when whole lessons are studied in order; a lesson longer than one day spans several."""
    days, free = 0, 0
    for m in minutes:
        if m > daily:
            days += math.ceil(m / daily)
            free = 0
            continue
        if m > free:
            days += 1
            free = daily
        free -= m
    return days


def build_roadmap(profile: dict, lessons: list[LessonInfo], completed: set[str], vocab: dict, today: date,
                  revision: list[dict] | None = None) -> dict:
    current, target, goal = profile["current_level"], profile["target_level"], profile["goal"]
    daily = profile["daily_minutes"]
    start_rank, target_rank = CURRENT_RANK[current], TARGET_RANK[target]
    notes = ["Estimates assume you study every day at your chosen pace. They are not guarantees.",
             "Lessons and vocabulary are demo content, not yet reviewed by a qualified German teacher."]
    reasons = []

    if current == "unsure":
        reasons.append("You chose 'Not sure', so the plan starts at Basics. A placement test is not available yet, so you can skip lessons you already know.")
    elif current == "beginner":
        reasons.append("You are a complete beginner, so the plan starts with Basics.")
    elif start_rank <= MAX_AVAILABLE_RANK:
        reasons.append(f"You said you are at {current}, so the plan starts at {current} and skips earlier levels.")
    else:
        notes.append(f"No lessons exist yet at {current}. Content beyond A1 is planned but not available.")

    reasons.append(f"Your goal is {GOAL_LABEL[goal]}, so new vocabulary from {', '.join(GOAL_FOCUS[goal])} is introduced first.")
    if target_rank > MAX_AVAILABLE_RANK:
        notes.append(f"You set {target} as your target. Only Basics and A1 lessons exist today, so the roadmap covers those; later levels are planned.")
    if goal == "exam":
        notes.append("DeutschPath does not issue certificates and does not offer exam simulation yet.")

    in_range = sorted(
        (l for l in lessons if start_rank <= LESSON_RANK[l.level] <= target_rank),
        key=lambda l: (LESSON_RANK[l.level], l.position),
    )
    items, found_next = [], False
    for l in in_range:
        if l.slug in completed:
            status = "completed"
        elif not found_next:
            status, found_next = "next", True
        else:
            status = "upcoming"
        items.append({"slug": l.slug, "title": l.title, "level": l.level, "module": l.module, "minutes": l.minutes, "status": status})

    remaining = [i for i in items if i["status"] != "completed"]
    remaining_minutes = sum(i["minutes"] for i in remaining)
    est_days = estimate_days([i["minutes"] for i in remaining], daily)
    finish = (today + timedelta(days=est_days - 1)).isoformat() if est_days else None

    check = None
    td = profile.get("target_date")
    if td:
        if td < today:
            check = {"target_date": td.isoformat(), "status": "passed", "message": "Your target date has already passed. Pick a new date when you edit your plan."}
        elif not remaining:
            check = {"target_date": td.isoformat(), "status": "on_track", "message": "You have completed every available lesson in this range."}
        else:
            avail = (td - today).days + 1
            if est_days <= avail:
                check = {"target_date": td.isoformat(), "status": "on_track",
                         "message": f"At {daily} minutes a day, the available lessons take about {est_days} days and you have {avail}. This is an estimate and covers only lessons that exist today."}
            else:
                check = {"target_date": td.isoformat(), "status": "tight",
                         "message": f"The available lessons take about {est_days} days at {daily} minutes a day, but your target date is {avail} days away. More daily time or a later date would help."}

    today_plan, cap = [], daily
    for i in remaining:
        if today_plan and i["minutes"] > cap:
            break
        today_plan.append({"kind": "lesson", "title": i["title"], "minutes": i["minutes"], "slug": i["slug"], "detail": None})
        cap -= min(i["minutes"], cap)
        if cap <= 0:
            break
    if remaining and remaining[0]["minutes"] > daily:
        notes.append("Your first lesson is longer than your daily time. Take it over more than one day.")
    if cap >= 5 and revision:
        top = revision[0]
        today_plan.append({"kind": "revision", "title": f"Revise: {top['label']}", "minutes": min(cap, 5), "slug": None,
                           "detail": top["reason"], "tag": top["tag"]})
        cap -= min(cap, 5)
    if cap >= 5 and (vocab["due"] > 0 or vocab["new_available"] > 0):
        today_plan.append({"kind": "vocabulary", "title": "Vocabulary review", "minutes": min(cap, 10), "slug": None,
                           "detail": f"{vocab['due']} due, {vocab['new_available']} new words available"})

    return {
        "start_level": current, "target_level": target, "goal": goal, "daily_minutes": daily,
        "explanation_language": profile["explanation_language"],
        "summary": {"total_lessons": len(items), "completed": len(items) - len(remaining),
                    "remaining_minutes": remaining_minutes, "est_days": est_days, "est_finish_date": finish},
        "target_date_check": check, "lessons": items, "today": today_plan,
        "vocab_focus": GOAL_FOCUS[goal], "reasons": reasons, "notes": notes,
    }
