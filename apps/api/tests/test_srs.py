from datetime import datetime, timedelta, timezone

import pytest

from app.vocabulary.srs import next_state

NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)
PW = "a-long-password-1"


def test_again_resets_and_returns_in_ten_minutes():
    i, e, r, l, due = next_state(7.5, 2.5, 4, 0, "again", NOW)
    assert (i, r, l) == (0.0, 0, 1) and e == pytest.approx(2.3) and due == NOW + timedelta(minutes=10)


def test_good_progression():
    i1, e, r, l, _ = next_state(0, 2.5, 0, 0, "good", NOW)
    i2, e, r, l, _ = next_state(i1, e, r, l, "good", NOW)
    i3, *_ = next_state(i2, e, r, l, "good", NOW)
    assert (i1, i2, i3) == (1.0, 3.0, 7.5)


def test_easy_first_review_and_ease_floor():
    assert next_state(0, 2.5, 0, 0, "easy", NOW)[0] == 3.0
    assert next_state(1, 1.3, 2, 0, "hard", NOW)[1] == 1.3
    assert next_state(0, 1.3, 0, 0, "again", NOW)[1] == 1.3


def test_unknown_rating():
    with pytest.raises(ValueError):
        next_state(0, 2.5, 0, 0, "perfect", NOW)


def _login(c):
    c.post("/api/v1/auth/register", json={"email": "v@example.com", "password": PW})


def test_review_requires_login(client):
    assert client.get("/api/v1/vocabulary/review/queue").status_code == 401
    assert client.post("/api/v1/vocabulary/review", json={"word_id": 1, "rating": "good"}).status_code == 401


def test_queue_starts_with_new_words_and_stats(client):
    _login(client)
    q = client.get("/api/v1/vocabulary/review/queue").json()
    assert len(q["items"]) == 10 and all(w["is_new"] for w in q["items"])
    assert q["stats"]["due"] == 0 and q["stats"]["learned"] == 0 and q["stats"]["new_available"] >= 80


def test_rating_schedules_future_and_removes_from_queue(client):
    _login(client)
    wid = client.get("/api/v1/vocabulary/review/queue").json()["items"][0]["id"]
    r = client.post("/api/v1/vocabulary/review", json={"word_id": wid, "rating": "good"}).json()
    assert r["interval_days"] == 1.0 and r["reps"] == 1
    q = client.get("/api/v1/vocabulary/review/queue").json()
    assert wid not in [w["id"] for w in q["items"]]
    assert q["stats"]["learned"] == 1 and q["stats"]["due"] == 0


def test_again_is_not_due_immediately_but_counts_a_lapse(client):
    _login(client)
    wid = client.get("/api/v1/vocabulary/review/queue").json()["items"][0]["id"]
    client.post("/api/v1/vocabulary/review", json={"word_id": wid, "rating": "again"})
    q = client.get("/api/v1/vocabulary/review/queue").json()
    assert wid not in [w["id"] for w in q["items"]] and q["stats"]["learned"] == 0


def test_review_validation(client):
    _login(client)
    assert client.post("/api/v1/vocabulary/review", json={"word_id": 1, "rating": "perfect"}).status_code == 422
    assert client.post("/api/v1/vocabulary/review", json={"word_id": 99999, "rating": "good"}).status_code == 404


def test_progress_is_per_user(client):
    _login(client)
    wid = client.get("/api/v1/vocabulary/review/queue").json()["items"][0]["id"]
    client.post("/api/v1/vocabulary/review", json={"word_id": wid, "rating": "easy"})
    client.cookies.clear()
    client.post("/api/v1/auth/register", json={"email": "other@example.com", "password": PW})
    assert client.get("/api/v1/vocabulary/review/stats").json()["learned"] == 0
