from datetime import date, timedelta

from app.roadmap.service import LessonInfo, build_roadmap, estimate_days

PW = "a-long-password-1"
TODAY = date(2026, 12, 6)
VOCAB = {"due": 0, "new_available": 84, "learned": 0}
L = [LessonInfo("b1", "B one", "basics", "M1", 10, 1), LessonInfo("b2", "B two", "basics", "M1", 8, 2),
     LessonInfo("a1", "A one", "A1", "M2", 12, 3), LessonInfo("a2", "A two", "A1", "M2", 14, 4)]


def prof(**kw):
    base = dict(current_level="beginner", target_level="A1", goal="daily", daily_minutes=30,
                explanation_language="both", target_date=None)
    return {**base, **kw}


def test_estimate_days():
    assert estimate_days([10, 8, 12, 14], 30) == 2     # 10+8+12 fit day 1, 14 on day 2
    assert estimate_days([40], 15) == 3                # a long lesson spans days
    assert estimate_days([], 30) == 0


def test_beginner_gets_everything_in_order_with_reasons():
    r = build_roadmap(prof(), L, set(), VOCAB, TODAY)
    assert [i["slug"] for i in r["lessons"]] == ["b1", "b2", "a1", "a2"]
    assert [i["status"] for i in r["lessons"]] == ["next", "upcoming", "upcoming", "upcoming"]
    assert any("complete beginner" in x for x in r["reasons"]) and r["vocab_focus"][0] == "Greetings"


def test_a1_learner_skips_basics():
    r = build_roadmap(prof(current_level="A1", target_level="A2"), L, set(), VOCAB, TODAY)
    assert [i["slug"] for i in r["lessons"]] == ["a1", "a2"]
    assert any("Content beyond A1" in n or "Only Basics and A1" in n for n in r["notes"])


def test_level_without_content_is_honest():
    r = build_roadmap(prof(current_level="B1", target_level="B2"), L, set(), VOCAB, TODAY)
    assert r["lessons"] == [] and any("No lessons exist yet at B1" in n for n in r["notes"])


def test_unsure_starts_at_basics_with_placement_note():
    r = build_roadmap(prof(current_level="unsure"), L, set(), VOCAB, TODAY)
    assert r["lessons"][0]["slug"] == "b1" and any("placement test is not available" in x for x in r["reasons"])


def test_completed_moves_next_and_summary():
    r = build_roadmap(prof(), L, {"b1"}, VOCAB, TODAY)
    assert [i["status"] for i in r["lessons"]] == ["completed", "next", "upcoming", "upcoming"]
    assert r["summary"]["completed"] == 1 and r["summary"]["remaining_minutes"] == 34


def test_today_plan_respects_daily_minutes():
    r = build_roadmap(prof(daily_minutes=15), L, set(), VOCAB, TODAY)
    kinds = [(t["kind"], t["minutes"]) for t in r["today"]]
    assert kinds == [("lesson", 10), ("vocabulary", 5)]
    r2 = build_roadmap(prof(daily_minutes=30), L, set(), VOCAB, TODAY)
    assert [t["slug"] for t in r2["today"] if t["kind"] == "lesson"] == ["b1", "b2", "a1"]


def test_target_date_checks():
    ok = build_roadmap(prof(target_date=TODAY + timedelta(days=10)), L, set(), VOCAB, TODAY)["target_date_check"]
    tight = build_roadmap(prof(daily_minutes=10, target_date=TODAY + timedelta(days=2)), L, set(), VOCAB, TODAY)["target_date_check"]
    past = build_roadmap(prof(target_date=TODAY - timedelta(days=1)), L, set(), VOCAB, TODAY)["target_date_check"]
    assert (ok["status"], tight["status"], past["status"]) == ("on_track", "tight", "passed")
    assert "estimate" in ok["message"]


def test_exam_goal_does_not_overpromise():
    r = build_roadmap(prof(goal="exam"), L, set(), VOCAB, TODAY)
    assert any("does not issue certificates" in n for n in r["notes"])


# ---- API ----
ONB = {"current_level": "beginner", "goal": "work", "explanation_language": "both", "daily_minutes": 30, "target_level": "A1"}


def _login(c):
    c.post("/api/v1/auth/register", json={"email": "r@example.com", "password": PW})


def test_roadmap_requires_login_and_onboarding(client):
    assert client.get("/api/v1/roadmap").status_code == 401
    _login(client)
    r = client.get("/api/v1/roadmap")
    assert r.status_code == 409 and "onboarding" in r.json()["detail"].lower()


def test_roadmap_end_to_end(client):
    _login(client)
    assert client.put("/api/v1/profile/onboarding", json=ONB).status_code == 200
    r = client.get("/api/v1/roadmap").json()
    assert r["summary"]["total_lessons"] == 7 and r["lessons"][0]["status"] == "next"
    first = r["lessons"][0]["slug"]
    client.post(f"/api/v1/lessons/{first}/complete")
    r2 = client.get("/api/v1/roadmap").json()
    assert r2["summary"]["completed"] == 1 and r2["lessons"][0]["status"] == "completed" and r2["lessons"][1]["status"] == "next"


def test_goal_orders_new_vocabulary(client):
    _login(client)
    client.put("/api/v1/profile/onboarding", json=ONB)
    q = client.get("/api/v1/vocabulary/review/queue").json()
    assert q["focus_categories"] == ["Work & study", "Documents & travel"]
    assert q["items"][0]["category"] in q["focus_categories"]
