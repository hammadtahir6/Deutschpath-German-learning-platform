from app.curriculum.loader import load_lessons, load_vocab

PW = "a-long-password-1"


def test_all_content_files_validate():
    lessons, vocab = load_lessons(), load_vocab()
    assert len(lessons) >= 7 and len(vocab) >= 80
    assert all(len(l.exercises) >= 3 for l in lessons)
    assert all(l.reviewed is False for l in lessons)  # nothing may claim to be reviewed yet
    assert all(e.explanation.en for l in lessons for e in l.exercises)
    assert all(any("\u0600" <= ch <= "\u06ff" for ch in s.ur) for l in lessons for s in l.sections)
    assert all(w.plural is None or w.article for w in vocab)


def test_courses_listing(client):
    c = client.get("/api/v1/courses").json()[0]
    assert "not yet reviewed" in c["notice"]
    assert [lv["code"] for lv in c["levels"]] == ["basics", "A1"]
    assert sum(len(m["lessons"]) for lv in c["levels"] for m in lv["modules"]) == len(load_lessons())


def test_lesson_hides_answers(client):
    r = client.get("/api/v1/lessons/der-die-das-articles")
    assert r.status_code == 200
    text = r.text
    assert '"answer"' not in text and '"answers"' not in text and "explanation" not in text
    assert client.get("/api/v1/lessons/nope").status_code == 404


def test_check_multiple_choice_and_feedback(client):
    ok = client.post("/api/v1/lessons/der-die-das-articles/check", json={"exercise_id": "a1", "response": "der"}).json()
    bad = client.post("/api/v1/lessons/der-die-das-articles/check", json={"exercise_id": "a1", "response": "die"}).json()
    assert ok["correct"] is True and bad["correct"] is False
    assert bad["correct_answer"] == "der" and "masculine" in bad["explanation"]["en"] and bad["tag"] == "articles"


def test_check_fill_word_order_matching(client):
    chk = lambda slug, ex, resp: client.post(f"/api/v1/lessons/{slug}/check", json={"exercise_id": ex, "response": resp}).json()
    assert chk("accusative-introduction", "c1", " Den ")["correct"]
    assert not chk("accusative-introduction", "c1", "der")["correct"]
    assert chk("present-tense-regular-verbs", "p5", ["Heute", "lernen", "wir", "Deutsch"])["correct"]
    assert not chk("present-tense-regular-verbs", "p5", ["Deutsch", "wir", "lernen", "heute"])["correct"]
    pairs = {"Tisch": "der", "Frau": "die", "Kind": "das", "Brot": "das"}
    assert chk("der-die-das-articles", "a5", pairs)["correct"]
    assert not chk("der-die-das-articles", "a5", {**pairs, "Brot": "der"})["correct"]
    assert not chk("der-die-das-articles", "a5", "garbage")["correct"]


def test_check_unknown_exercise(client):
    r = client.post("/api/v1/lessons/der-die-das-articles/check", json={"exercise_id": "zzz", "response": "x"})
    assert r.status_code == 404


def test_vocabulary_filters(client):
    all_ = client.get("/api/v1/vocabulary?limit=200").json()
    assert all_["total"] >= 80
    food = client.get("/api/v1/vocabulary", params={"category": "Food"}).json()
    assert food["total"] > 0 and all(w["category"] == "Food" for w in food["items"])
    tisch = client.get("/api/v1/vocabulary", params={"q": "tisch"}).json()["items"][0]
    assert (tisch["article"], tisch["plural"]) == ("der", "Tische") and tisch["audio_url"] is None
    assert any(c["category"] == "Numbers" for c in client.get("/api/v1/vocabulary/categories").json())


def test_seed_is_idempotent(client):
    from app.core.db import get_db
    from app.curriculum.seed import seed_all
    from app.main import app
    db = next(app.dependency_overrides[get_db]())
    seed_all(db)
    assert client.get("/api/v1/vocabulary?limit=200").json()["total"] == len(load_vocab())


def test_complete_lesson_requires_login_and_is_idempotent(client):
    assert client.post("/api/v1/lessons/introducing-yourself/complete").status_code == 401
    client.post("/api/v1/auth/register", json={"email": "p@example.com", "password": PW})
    for _ in range(2):
        assert client.post("/api/v1/lessons/introducing-yourself/complete").json()["status"] == "completed"
    assert client.get("/api/v1/progress/lessons").json() == [{"slug": "introducing-yourself", "status": "completed"}]
    assert client.post("/api/v1/lessons/missing/complete").status_code == 404
