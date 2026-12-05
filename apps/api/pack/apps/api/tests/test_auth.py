PW = "a-long-password-1"
ONBOARD = {"current_level": "A1", "goal": "daily", "explanation_language": "both",
           "daily_minutes": 30, "target_level": "A2", "target_date": None}


def reg(c, email="Learner@Example.com", pw=PW):
    return c.post("/api/v1/auth/register", json={"email": email, "password": pw})


def test_register_logs_in_and_normalizes_email(client):
    r = reg(client)
    assert r.status_code == 201
    assert r.json()["email"] == "learner@example.com"
    assert "password" not in r.text and "hash" not in r.text
    set_cookie = r.headers["set-cookie"].lower()
    assert "httponly" in set_cookie and "samesite=lax" in set_cookie
    assert client.get("/api/v1/auth/me").json()["onboarding_complete"] is False


def test_duplicate_email_rejected(client):
    assert reg(client).status_code == 201
    assert reg(client, "learner@example.com").status_code == 409


def test_short_password_rejected(client):
    assert reg(client, pw="short").status_code == 422


def test_login_wrong_password_and_unknown_email_same_error(client):
    reg(client)
    client.cookies.clear()
    a = client.post("/api/v1/auth/login", json={"email": "learner@example.com", "password": "wrong-password-1"})
    b = client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrong-password-1"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_login_me_logout(client):
    reg(client)
    client.cookies.clear()
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "learner@example.com", "password": PW}).status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 200
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


def test_foreign_origin_blocked(client):
    r = client.post("/api/v1/auth/register", json={"email": "x@example.com", "password": PW},
                    headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_onboarding_requires_login_and_saves(client):
    assert client.put("/api/v1/profile/onboarding", json=ONBOARD).status_code == 401
    reg(client)
    r = client.put("/api/v1/profile/onboarding", json=ONBOARD)
    assert r.status_code == 200 and r.json()["onboarding_complete"] is True
    assert client.get("/api/v1/auth/me").json()["onboarding_complete"] is True


def test_onboarding_validation(client):
    reg(client)
    bad = {**ONBOARD, "current_level": "C2", "daily_minutes": 0}
    assert client.put("/api/v1/profile/onboarding", json=bad).status_code == 422


def test_login_rate_limited(client):
    for _ in range(10):
        client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "wrong-password-1"})
    assert client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "wrong-password-1"}).status_code == 429
