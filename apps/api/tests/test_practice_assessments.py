import json
from datetime import timedelta

from sqlalchemy import select

from app.assessments.models import AssessmentAttempt
from app.billing.entitlements import now_utc
from app.curriculum.loader import load_lessons
from tests.helpers import grant, register

LESSONS = {l.slug: l for l in load_lessons()}


def correct_answer(lesson, ex):
    e = next(x for x in LESSONS[lesson].exercises if x.id == ex)
    return e.answer if e.type == "multiple_choice" else e.answers[0]


# ---- practice ----
def test_practice_free_limit_then_scholar_unlimited(client):
    register(client)
    st = client.get("/api/v1/practice/status").json()
    assert st["limit"] == 2 and st["remaining"] == 2
    for _ in range(2):
        r = client.post("/api/v1/practice/session", json={"size": 10})
        assert r.status_code == 200 and len(r.json()["items"]) == 10
    blocked = client.post("/api/v1/practice/session", json={"size": 10})
    assert blocked.status_code == 429 and "upgrade" in blocked.json()["detail"].lower()
    grant(client, "u@example.com", "scholar")
    assert client.post("/api/v1/practice/session", json={"size": 10}).status_code == 200
    assert client.get("/api/v1/practice/status").json()["remaining"] is None


def test_practice_hides_answers_and_prioritises_misses(client):
    register(client)
    client.post("/api/v1/lessons/accusative-introduction/check", json={"exercise_id": "c2", "response": "ein"})
    items = client.post("/api/v1/practice/session", json={"size": 5}).json()["items"]
    assert items[0]["exercise"]["id"] == "c2"
    assert all(set(i["exercise"]) <= {"id", "type", "prompt", "tag", "options", "words", "left", "right"} for i in items)


def test_practice_requires_login_and_valid_size(client):
    assert client.post("/api/v1/practice/session", json={"size": 10}).status_code == 401
    register(client)
    assert client.post("/api/v1/practice/session", json={"size": 1}).status_code == 422


# ---- assessments ----
def start(client, slug="basics-checkpoint"):
    return client.post(f"/api/v1/assessments/{slug}/start")


def all_correct(items):
    return {i["key"]: correct_answer(*i["key"].split(":")) for i in items}


def test_assessment_content_references_are_valid():
    from app.assessments.content import load_assessments
    a = load_assessments(list(LESSONS.values()))
    assert {x.slug for x in a} == {"basics-checkpoint", "a1-checkpoint"} and all(x.reviewed is False for x in a)


def test_free_user_sees_locked_assessments(client):
    register(client)
    r = client.get("/api/v1/assessments").json()
    assert r["entitled"] is False and len(r["items"]) == 2
    assert start(client).status_code == 403


def test_assessment_full_flow_scoring_and_review(client):
    register(client)
    grant(client, "u@example.com", "scholar")
    s = start(client).json()
    assert len(s["items"]) == 8 and s["minutes"] == 10
    assert "answer" not in json.dumps(s["items"]).lower().replace("answer fits", "")
    answers = all_correct(s["items"])
    answers["greetings-and-polite-phrases:g1"] = "Tschüss"          # one deliberate mistake
    r = client.post(f"/api/v1/assessments/attempts/{s['attempt_id']}/submit", json={"answers": answers}).json()
    assert (r["score"], r["total"], r["percent"], r["passed"]) == (7, 8, 88, True)
    wrong = [i for i in r["items"] if not i["correct"]]
    assert len(wrong) == 1 and wrong[0]["correct_answer"] == "Guten Morgen" and wrong[0]["explanation"]["en"]
    assert client.post(f"/api/v1/assessments/attempts/{s['attempt_id']}/submit", json={"answers": answers}).status_code == 409
    hist = client.get("/api/v1/assessments/attempts").json()
    assert hist[0]["percent"] == 88
    assert client.get(f"/api/v1/assessments/attempts/{s['attempt_id']}").json()["score"] == 7
    assert client.get("/api/v1/revision").json()["total_attempts"] == 8        # feeds the weakness profile
    listing = client.get("/api/v1/assessments").json()["items"]
    assert [i["slug"] for i in listing] == ["basics-checkpoint", "a1-checkpoint"] and listing[0]["best_percent"] == 88


def test_unanswered_counts_wrong_and_fail(client):
    register(client)
    grant(client, "u@example.com", "scholar")
    s = start(client).json()
    r = client.post(f"/api/v1/assessments/attempts/{s['attempt_id']}/submit", json={"answers": {}}).json()
    assert r["score"] == 0 and r["passed"] is False and all(i["answered"] is False for i in r["items"])


def test_start_resumes_in_progress_attempt(client):
    register(client)
    grant(client, "u@example.com", "scholar")
    assert start(client).json()["attempt_id"] == start(client).json()["attempt_id"]


def test_time_limit_enforced(client):
    register(client)
    grant(client, "u@example.com", "scholar")
    s = start(client).json()
    with client.session_factory() as db:
        a = db.scalar(select(AssessmentAttempt))
        a.expires_at = now_utc() - timedelta(minutes=5)
        db.commit()
    r = client.post(f"/api/v1/assessments/attempts/{s['attempt_id']}/submit", json={"answers": all_correct(s["items"])})
    assert r.status_code == 410 and "Time is up" in r.json()["detail"]
    assert start(client).json()["attempt_id"] != s["attempt_id"]            # a new attempt can be started


def test_attempts_are_private(client):
    register(client, "a@example.com")
    grant(client, "a@example.com", "scholar")
    aid = start(client).json()["attempt_id"]
    client.cookies.clear()
    register(client, "b@example.com")
    assert client.get(f"/api/v1/assessments/attempts/{aid}").status_code == 404
    assert client.post(f"/api/v1/assessments/attempts/{aid}/submit", json={"answers": {}}).status_code == 404


# ---- progress ----
def test_progress_basic_for_free_and_analytics_for_scholar(client):
    register(client)
    client.post("/api/v1/lessons/accusative-introduction/check", json={"exercise_id": "c1", "response": "den"})
    client.post("/api/v1/lessons/introducing-yourself/complete")
    p = client.get("/api/v1/progress/summary").json()
    assert p["plan"] == "free" and p["analytics"] is None
    assert p["basic"]["lessons_completed"] == 1 and p["basic"]["streak_days"] == 1 and "not a measure" in p["notes"][0]
    grant(client, "u@example.com", "scholar")
    a = client.get("/api/v1/progress/summary").json()["analytics"]
    assert len(a["weekly_activity"]) == 7 and a["weekly_activity"][-1]["exercises"] == 1 and a["weekly_activity"][-1]["lessons"] == 1
    assert a["skills"][0]["tag"] == "accusative" and a["skills"][0]["status"] == "not_enough_data"   # no fake rating


def test_progress_vocab_retention(client):
    register(client)
    grant(client, "u@example.com", "scholar")
    q = client.get("/api/v1/vocabulary/review/queue").json()["items"]
    client.post("/api/v1/vocabulary/review", json={"word_id": q[0]["id"], "rating": "good"})
    client.post("/api/v1/vocabulary/review", json={"word_id": q[1]["id"], "rating": "easy"})
    p = client.get("/api/v1/progress/summary").json()
    assert p["basic"]["words_learned"] == 2 and p["analytics"]["retention"] == {"learning": 2, "mature": 0}


def test_streak_function():
    from datetime import date
    from app.progress.router import streak
    t = date(2026, 12, 6)
    assert streak(set(), t) == 0
    assert streak({t, t - timedelta(days=1), t - timedelta(days=2)}, t) == 3
    assert streak({t - timedelta(days=1)}, t) == 1          # yesterday still counts until today ends
    assert streak({t - timedelta(days=2)}, t) == 0
