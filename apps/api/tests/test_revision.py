from datetime import datetime, timedelta, timezone

from app.revision.service import Attempt, build_revision

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)
TITLES = {"acc": "Accusative", "art": "Articles"}
PW = "a-long-password-1"


def at(tag, ok, days_ago=1, lesson="acc"):
    return Attempt(tag, ok, lesson, NOW - timedelta(days=days_ago))


def test_weak_by_low_accuracy_with_enough_evidence():
    r = build_revision([at("accusative", False), at("accusative", False), at("accusative", True)], NOW, TITLES)
    t = r["topics"][0]
    assert t["status"] == "weak" and t["accuracy"] == 0.33 and r["recommendations"][0]["tag"] == "accusative"


def test_not_enough_data_is_not_rated():
    r = build_revision([at("articles", False)], NOW, TITLES)
    assert r["topics"][0]["status"] == "not_enough_data" and r["recommendations"] == []


def test_two_recent_misses_are_enough_even_with_two_attempts():
    r = build_revision([at("word_order", False), at("word_order", False)], NOW, TITLES)
    assert r["recommendations"][0]["reason"] == "Recommended because you missed 2 word order questions this week."


def test_good_performance_is_not_weak():
    r = build_revision([at("articles", True)] * 4 + [at("articles", False)], NOW, TITLES)
    assert r["topics"][0]["status"] == "ok" and r["recommendations"] == []


def test_old_attempts_outside_window_are_ignored():
    r = build_revision([at("accusative", False, days_ago=20)] * 5, NOW, TITLES)
    assert r["total_attempts"] == 0 and r["topics"] == []


def test_reason_wording_and_older_misses():
    r = build_revision([at("accusative", False, days_ago=10)] * 3 + [at("accusative", True, days_ago=1)], NOW, TITLES)
    rec = r["recommendations"][0]
    assert "this week" not in rec["reason"] and "last 14 days" in rec["reason"] and "3 accusative questions" in rec["reason"]
    one = build_revision([at("accusative", False)] * 2 + [at("accusative", True, 1)] * 0, NOW, TITLES)["recommendations"][0]
    assert "2 accusative questions this week" in one["reason"]


def test_ranking_and_lesson_mapping_and_vocab_hint():
    a = [at("accusative", False)] * 4 + [at("articles", False, lesson="art")] * 2 + [at("verb_conjugation", False)] * 2
    recs = build_revision(a, NOW, TITLES)["recommendations"]
    assert [x["tag"] for x in recs] == ["accusative", "articles", "verb_conjugation"]
    assert recs[0]["lessons"] == [{"slug": "acc", "title": "Accusative"}] and recs[2]["vocab_category"] == "Verbs"


# ---- API ----
def _login(c):
    from tests.helpers import grant
    c.post("/api/v1/auth/register", json={"email": "rev@example.com", "password": PW})
    grant(c, "rev@example.com", "scholar")


def _check(c, ex, resp):
    return c.post("/api/v1/lessons/accusative-introduction/check", json={"exercise_id": ex, "response": resp})


def test_revision_requires_login(client):
    assert client.get("/api/v1/revision").status_code == 401
    assert client.get("/api/v1/revision/quiz?tag=accusative").status_code == 401


def test_empty_state_for_new_learner(client):
    _login(client)
    r = client.get("/api/v1/revision").json()
    assert r["total_attempts"] == 0 and r["recommendations"] == []


def test_mistakes_become_explained_recommendation(client):
    _login(client)
    for ex, wrong in [("c1", "der"), ("c2", "ein"), ("c3", "den")]:
        assert _check(client, ex, wrong).json()["correct"] is False
    r = client.get("/api/v1/revision").json()
    rec = r["recommendations"][0]
    assert rec["reason"] == "Recommended because you missed 3 accusative questions this week."
    assert rec["lessons"][0]["slug"] == "accusative-introduction" and r["total_attempts"] == 3


def test_anonymous_checks_are_not_recorded(client):
    _check(client, "c1", "der")
    _login(client)
    assert client.get("/api/v1/revision").json()["total_attempts"] == 0


def test_revision_quiz_prioritises_missed_and_hides_answers(client):
    _login(client)
    _check(client, "c2", "ein")
    q = client.get("/api/v1/revision/quiz?tag=accusative").json()
    assert 1 <= len(q["items"]) <= 5 and q["items"][0]["exercise"]["id"] == "c2"
    assert all(i["exercise"]["tag"] == "accusative" for i in q["items"])
    assert '"answer"' not in str(q).replace("'", '"') and "explanation" not in str(q)
    assert client.get("/api/v1/revision/quiz?tag=nonsense").status_code == 404


def test_quiz_answers_feed_the_profile(client):
    _login(client)
    q = client.get("/api/v1/revision/quiz?tag=accusative").json()
    first = q["items"][0]
    client.post(f"/api/v1/lessons/{first['lesson_slug']}/check", json={"exercise_id": first["exercise"]["id"], "response": "zzz"})
    assert client.get("/api/v1/revision").json()["total_attempts"] == 1


def test_check_blocks_foreign_origin(client):
    r = client.post("/api/v1/lessons/accusative-introduction/check", json={"exercise_id": "c1", "response": "den"},
                    headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_roadmap_today_includes_revision(client):
    _login(client)
    client.put("/api/v1/profile/onboarding", json={"current_level": "beginner", "goal": "daily", "explanation_language": "both",
                                                   "daily_minutes": 45, "target_level": "A1"})
    for ex, wrong in [("c1", "der"), ("c2", "ein")]:
        _check(client, ex, wrong)
    today = client.get("/api/v1/roadmap").json()["today"]
    rev = [t for t in today if t["kind"] == "revision"]
    assert rev and rev[0]["tag"] == "accusative" and "missed 2 accusative" in rev[0]["detail"]


def test_vocab_queue_category_filter(client):
    _login(client)
    q = client.get("/api/v1/vocabulary/review/queue", params={"category": "Numbers"}).json()
    assert q["items"] and all(w["category"] == "Numbers" for w in q["items"])
