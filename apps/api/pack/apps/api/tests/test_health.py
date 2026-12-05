from fastapi.testclient import TestClient

from app.core.security import hash_password, verify_password
from app.main import app


def test_health():
    r = TestClient(app).get("/api/v1/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_password_hashing():
    h = hash_password("correct horse")
    assert h != "correct horse" and verify_password("correct horse", h) and not verify_password("wrong", h)
