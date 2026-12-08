import re
import smtplib
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.mailer import service as mail
from app.mailer.providers import SmtpSender
from app.users.models import AuthSession, EmailToken, User
from tests.helpers import register

PW, NEW = "a-long-password-1", "another-long-password-2"


class Outbox:
    def __init__(self):
        self.sent = []

    def send(self, to, subject, text, html=None):
        self.sent.append({"to": to, "subject": subject, "text": text, "html": html})

    def token(self, n=-1):
        return re.search(r"token=([A-Za-z0-9_\-]+)", self.sent[n]["text"]).group(1)


@pytest.fixture()
def outbox(monkeypatch):
    box = Outbox()
    monkeypatch.setattr(mail, "get_sender", lambda: box)
    return box


def post(c, path, body, **kw):
    return c.post(f"/api/v1/auth/{path}", json=body, **kw)


# ---- verification ----
def test_register_sends_verification_and_link_verifies(client, outbox):
    r = register(client, "new@example.com", verified=False)
    assert r.status_code == 201 and r.json()["email_verified"] is False
    assert len(outbox.sent) == 1 and outbox.sent[0]["to"] == "new@example.com"
    assert "/verify-email?token=" in outbox.sent[0]["text"] and settings.app_base_url in outbox.sent[0]["text"]
    assert post(client, "verify-email", {"token": outbox.token()}).json() == {"verified": True}
    assert client.get("/api/v1/auth/me").json()["email_verified"] is True


def test_verification_link_is_single_use_and_invalid_tokens_fail(client, outbox):
    register(client, "new@example.com", verified=False)
    tok = outbox.token()
    assert post(client, "verify-email", {"token": tok}).status_code == 200
    assert post(client, "verify-email", {"token": tok}).status_code == 400
    assert post(client, "verify-email", {"token": "x" * 40}).status_code == 400
    assert post(client, "verify-email", {"token": "short"}).status_code == 422


def test_expired_verification_link(client, outbox):
    register(client, "new@example.com", verified=False)
    with client.session_factory() as db:
        t = db.scalar(select(EmailToken))
        t.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert post(client, "verify-email", {"token": outbox.token()}).status_code == 400


def test_tokens_are_stored_hashed(client, outbox):
    register(client, "new@example.com", verified=False)
    with client.session_factory() as db:
        t = db.scalar(select(EmailToken))
        assert outbox.token() not in (t.token_hash, ) and len(t.token_hash) == 64


def test_resend_rules(client, outbox):
    assert post(client, "resend-verification", {}).status_code == 401
    register(client, "new@example.com", verified=False)
    assert post(client, "resend-verification", {}).status_code == 429          # just sent at registration
    with client.session_factory() as db:                                        # age the token past the cooldown
        for t in db.scalars(select(EmailToken)):
            t.created_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()
    assert post(client, "resend-verification", {}).status_code == 200 and len(outbox.sent) == 2
    old, new = outbox.token(0), outbox.token(1)
    assert post(client, "verify-email", {"token": old}).status_code == 400      # the older link was invalidated
    assert post(client, "verify-email", {"token": new}).status_code == 200
    assert post(client, "resend-verification", {}).status_code == 409           # already verified


def test_resend_reports_when_email_is_not_configured(client):
    register(client, "new@example.com", verified=False)
    r = post(client, "resend-verification", {})
    assert r.status_code == 503 and "not set up" in r.json()["detail"]


def test_registration_still_works_when_email_fails(client, monkeypatch):
    class Broken:
        def send(self, *a, **k):
            raise smtplib.SMTPException("down")
    monkeypatch.setattr(mail, "get_sender", lambda: Broken())
    assert register(client, "new@example.com", verified=False).status_code == 201


def test_unverified_user_cannot_start_checkout(client):
    register(client, "new@example.com", verified=False)
    settings.payment_provider = "dev"
    r = client.post("/api/v1/billing/checkout", json={"plan_code": "scholar"})
    assert r.status_code == 403 and "Verify your email" in r.json()["detail"]


# ---- forgot / reset ----
def test_forgot_password_never_reveals_which_emails_exist(client, outbox):
    register(client, "real@example.com")
    outbox.sent.clear()
    a = post(client, "forgot-password", {"email": "real@example.com"})
    b = post(client, "forgot-password", {"email": "nobody@example.com"})
    assert a.status_code == b.status_code == 200 and a.json() == b.json()
    assert len(outbox.sent) == 1 and outbox.sent[0]["to"] == "real@example.com"
    assert "reset-password?token=" in outbox.sent[0]["text"]


def test_full_reset_flow_signs_out_everywhere(client, outbox):
    register(client, "real@example.com")
    old_cookie = dict(client.cookies)
    post(client, "forgot-password", {"email": "real@example.com"})
    tok = outbox.token()
    assert post(client, "reset-password", {"token": tok, "password": NEW}).json() == {"reset": True}
    assert client.get("/api/v1/auth/me").status_code == 401                      # old session is gone
    client.cookies.clear()
    assert post(client, "login", {"email": "real@example.com", "password": PW}).status_code == 401
    assert post(client, "login", {"email": "real@example.com", "password": NEW}).status_code == 200
    assert old_cookie
    assert post(client, "reset-password", {"token": tok, "password": "third-long-password-3"}).status_code == 400   # single use


def test_reset_validation_and_expiry(client, outbox):
    register(client, "real@example.com")
    post(client, "forgot-password", {"email": "real@example.com"})
    tok = outbox.token()
    assert post(client, "reset-password", {"token": tok, "password": "short"}).status_code == 422
    assert post(client, "reset-password", {"token": "y" * 40, "password": NEW}).status_code == 400
    with client.session_factory() as db:
        t = db.scalar(select(EmailToken).where(EmailToken.purpose == "reset_password"))
        t.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert post(client, "reset-password", {"token": tok, "password": NEW}).status_code == 400


def test_reset_marks_email_verified_and_verification_token_cannot_reset(client, outbox):
    register(client, "real@example.com", verified=False)
    verify_tok = outbox.token()
    assert post(client, "reset-password", {"token": verify_tok, "password": NEW}).status_code == 400   # purposes do not mix
    post(client, "forgot-password", {"email": "real@example.com"})
    post(client, "reset-password", {"token": outbox.token(), "password": NEW})
    with client.session_factory() as db:
        assert db.scalar(select(User)).email_verified is True


def test_forgot_cooldown_sends_only_one_email(client, outbox):
    register(client, "real@example.com")
    outbox.sent.clear()
    for _ in range(3):
        assert post(client, "forgot-password", {"email": "real@example.com"}).status_code == 200
    assert len(outbox.sent) == 1


def test_forgot_password_rate_limited_and_origin_checked(client, outbox):
    codes = [post(client, "forgot-password", {"email": f"x{i}@example.com"}).status_code for i in range(12)]
    assert 429 in codes
    assert post(client, "forgot-password", {"email": "a@example.com"}, headers={"Origin": "https://evil.example"}).status_code in (403, 429)


# ---- change password ----
def test_change_password(client):
    register(client, "real@example.com")
    assert post(client, "change-password", {"current_password": "wrong-password-1", "new_password": NEW}).status_code == 403
    assert post(client, "change-password", {"current_password": PW, "new_password": "short"}).status_code == 422
    other = client.__class__(client.app)         # a second browser/device
    other.session_factory = client.session_factory
    assert other.post("/api/v1/auth/login", json={"email": "real@example.com", "password": PW}).status_code == 200
    assert post(client, "change-password", {"current_password": PW, "new_password": NEW}).json() == {"changed": True}
    assert client.get("/api/v1/auth/me").status_code == 200                      # this device stays signed in
    assert other.get("/api/v1/auth/me").status_code == 401                       # other devices are signed out
    client.cookies.clear()
    assert post(client, "login", {"email": "real@example.com", "password": NEW}).status_code == 200


def test_change_password_requires_login(client):
    assert post(client, "change-password", {"current_password": "x", "new_password": NEW}).status_code == 401


# ---- delivery ----
def test_sender_selection(monkeypatch):
    settings.email_provider = ""
    assert mail.get_sender() is None and mail.send_email("a@b.co", "s", "t") is False
    settings.email_provider, settings.environment = "console", "production"
    assert mail.get_sender() is None                                            # dev console is refused in production
    settings.environment = "development"
    assert mail.get_sender() is not None
    settings.email_provider, settings.smtp_host, settings.smtp_from = "smtp", "", ""
    assert mail.get_sender() is None                                            # SMTP needs host and from address
    settings.smtp_host, settings.smtp_from = "smtp.example.com", "DeutschPath <no-reply@example.com>"
    assert isinstance(mail.get_sender(), SmtpSender)
    settings.email_provider = ""


def test_smtp_sender_builds_a_proper_message(monkeypatch):
    calls = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            calls["conn"] = (host, port)
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, context=None): calls["tls"] = True
        def login(self, u, p): calls["login"] = (u, p)
        def send_message(self, msg): calls["msg"] = msg

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    SmtpSender("smtp.example.com", 587, "user", "pw", "DeutschPath <no-reply@example.com>").send("to@example.com", "Hi", "plain", "<p>html</p>")
    m = calls["msg"]
    assert calls["conn"] == ("smtp.example.com", 587) and calls["tls"] and calls["login"] == ("user", "pw")
    assert m["To"] == "to@example.com" and m["Subject"] == "Hi" and m.get_body(("plain",)).get_content().strip() == "plain"
    assert m.get_body(("html",)) is not None


def test_send_email_never_raises_or_logs_the_body(monkeypatch, caplog):
    class Broken:
        def send(self, *a, **k):
            raise smtplib.SMTPException("secret-link-https://x/reset?token=ABC")
    monkeypatch.setattr(mail, "get_sender", lambda: Broken())
    with caplog.at_level("WARNING"):
        assert mail.send_email("a@b.co", "s", "body with token=ABC") is False
    assert "token=ABC" not in caplog.text and "SMTPException" in caplog.text
