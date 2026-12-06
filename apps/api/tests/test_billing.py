import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

from app.billing.entitlements import effective_plan_code
from app.core.config import settings
from tests.helpers import grant, register

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)
D = timedelta(days=1)


def test_effective_plan_rules():
    assert effective_plan_code("active", "scholar", NOW + D, None, NOW) == "scholar"
    assert effective_plan_code("active", "scholar", NOW - D, None, NOW) == "free"          # period over, not renewed
    assert effective_plan_code("trialing", "ai_pro", NOW + D, None, NOW) == "ai_pro"       # trial architecture
    assert effective_plan_code("past_due", "scholar", NOW - D, NOW + D, NOW) == "scholar"  # inside grace period
    assert effective_plan_code("past_due", "scholar", NOW - 9 * D, NOW - D, NOW) == "free"  # grace over
    assert effective_plan_code("expired", "scholar", NOW + D, None, NOW) == "free"


def test_plans_are_public_and_configured_in_database(client):
    p = client.get("/api/v1/billing/plans").json()
    assert p["billing_mode"] == "disabled" and [x["code"] for x in p["plans"]] == ["free", "scholar", "ai_pro"]
    assert [x["price_pkr_monthly"] for x in p["plans"]] == [0, 499, 999]
    ai = p["plans"][2]["features"]
    assert any(f["label"] == "AI messages: 100 per month" for f in ai)


def test_checkout_refuses_when_no_provider_and_takes_no_payment(client):
    register(client)
    r = client.post("/api/v1/billing/checkout", json={"plan_code": "scholar"})
    assert r.status_code == 503 and "No payment was taken" in r.json()["detail"]
    assert client.get("/api/v1/billing/subscription").json()["plan"]["code"] == "free"
    assert client.get("/api/v1/billing/history").json() == []


def test_dev_billing_is_labelled_and_never_in_production(client):
    register(client)
    settings.payment_provider = "dev"
    r = client.post("/api/v1/billing/checkout", json={"plan_code": "scholar"}).json()
    assert r["activated"] and "no real payment was taken" in r["message"]
    sub = client.get("/api/v1/billing/subscription").json()
    assert sub["plan"]["code"] == "scholar" and sub["provider"] == "dev" and sub["billing_mode"] == "dev"
    h = client.get("/api/v1/billing/history").json()
    assert h[0]["status"] == "dev_simulated" and h[0]["provider"] == "dev"      # never shown as a real payment
    settings.environment = "production"
    assert client.post("/api/v1/billing/checkout", json={"plan_code": "ai_pro"}).status_code == 503


def test_unknown_or_free_plan_rejected(client):
    register(client)
    settings.payment_provider = "dev"
    assert client.post("/api/v1/billing/checkout", json={"plan_code": "nope"}).status_code == 404
    assert client.post("/api/v1/billing/checkout", json={"plan_code": "free"}).status_code == 404


def test_upgrade_downgrade_cancel_resume(client):
    register(client)
    settings.payment_provider = "dev"
    client.post("/api/v1/billing/checkout", json={"plan_code": "scholar"})
    client.post("/api/v1/billing/checkout", json={"plan_code": "ai_pro"})              # upgrade
    assert client.get("/api/v1/billing/subscription").json()["plan"]["code"] == "ai_pro"
    c = client.post("/api/v1/billing/cancel").json()
    assert c["cancel_at_period_end"] is True
    s = client.get("/api/v1/billing/subscription").json()
    assert s["plan"]["code"] == "ai_pro" and s["cancel_at_period_end"] is True      # keeps access until period end
    assert client.post("/api/v1/billing/resume").json()["cancel_at_period_end"] is False
    assert client.post("/api/v1/billing/resume").status_code == 409
    client.post("/api/v1/billing/checkout", json={"plan_code": "scholar"})            # downgrade
    assert client.get("/api/v1/billing/subscription").json()["plan"]["code"] == "scholar"


def test_cancel_without_subscription(client):
    register(client)
    assert client.post("/api/v1/billing/cancel").status_code == 409


def test_billing_requires_login_and_origin(client):
    assert client.get("/api/v1/billing/subscription").status_code == 401
    register(client)
    settings.payment_provider = "dev"
    assert client.post("/api/v1/billing/checkout", json={"plan_code": "scholar"}, headers={"Origin": "https://evil.example"}).status_code == 403


# ---- webhooks ----
SECRET = "whsec_test"


def sign(body: bytes, secret=SECRET):
    return {"X-DeutschPath-Signature": hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(), "Content-Type": "application/json"}


def event(uid, typ="payment_succeeded", eid="evt_1", **kw):
    return json.dumps({"id": eid, "type": typ, "user_id": uid, "plan_code": "scholar", "amount_pkr": 499, "provider_ref": f"pay_{eid}", **kw}).encode()


def test_webhook_not_configured_and_bad_signature(client):
    body = event(1)
    assert client.post("/api/v1/billing/webhook/acme", content=body, headers=sign(body)).status_code == 503
    settings.payment_webhook_secret = SECRET
    assert client.post("/api/v1/billing/webhook/acme", content=body, headers=sign(body, "wrong")).status_code == 401
    assert client.post("/api/v1/billing/webhook/acme", content=body).status_code == 401


def test_webhook_activates_and_is_idempotent(client):
    uid = register(client).json()["id"]
    settings.payment_webhook_secret = SECRET
    body = event(uid)
    assert client.post("/api/v1/billing/webhook/acme", content=body, headers=sign(body)).json()["status"] == "processed"
    again = client.post("/api/v1/billing/webhook/acme", content=body, headers=sign(body))
    assert again.status_code == 200 and again.json()["status"] == "duplicate"
    assert client.get("/api/v1/billing/subscription").json()["plan"]["code"] == "scholar"
    assert len(client.get("/api/v1/billing/history").json()) == 1       # no double charge record


def test_renewal_extends_and_failed_payment_gets_grace(client):
    uid = register(client).json()["id"]
    settings.payment_webhook_secret = SECRET
    b1 = event(uid, eid="e1")
    client.post("/api/v1/billing/webhook/acme", content=b1, headers=sign(b1))
    end1 = client.get("/api/v1/billing/subscription").json()["period_end"]
    b2 = event(uid, eid="e2")
    client.post("/api/v1/billing/webhook/acme", content=b2, headers=sign(b2))
    assert client.get("/api/v1/billing/subscription").json()["period_end"] > end1       # renewal extends
    b3 = event(uid, "payment_failed", eid="e3")
    client.post("/api/v1/billing/webhook/acme", content=b3, headers=sign(b3))
    s = client.get("/api/v1/billing/subscription").json()
    assert s["status"] == "past_due" and s["plan"]["code"] == "scholar" and s["grace_until"]   # still has access in grace
    assert [h["status"] for h in client.get("/api/v1/billing/history").json()][0] == "failed"


def test_webhook_cancel_event(client):
    uid = register(client).json()["id"]
    settings.payment_webhook_secret = SECRET
    for eid, typ in [("a", "payment_succeeded"), ("b", "subscription_cancelled")]:
        b = event(uid, typ, eid=eid)
        client.post("/api/v1/billing/webhook/acme", content=b, headers=sign(b))
    assert client.get("/api/v1/billing/subscription").json()["cancel_at_period_end"] is True


# ---- entitlements enforced ----
def test_expired_plan_falls_back_to_free(client):
    register(client, "old@example.com")
    grant(client, "old@example.com", "scholar", days=-1)
    assert client.get("/api/v1/billing/subscription").json()["plan"]["code"] == "free"
    assert client.get("/api/v1/revision").status_code == 403


def test_free_user_blocked_from_revision_with_clear_message(client):
    register(client)
    r = client.get("/api/v1/revision")
    assert r.status_code == 403 and "Scholar" in r.json()["detail"]
