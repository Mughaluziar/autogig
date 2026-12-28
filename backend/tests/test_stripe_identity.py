"""Stripe Identity adapter (credential-gated, HTTP mocked), per-provider webhook verification and mapping, and issuer
card clearing / reversal events."""
import json
import time

import pytest

from conftest import bearer, run, signup
from app.capital import ledger, store as cstore
from app.config import get_settings
from app.providers import registry, webhooks
from app.verification import providers as vproviders
from test_capital import freelancer, owner, uid  # noqa: F401
from test_marketplace import fund_wallet

STRIPE_SECRET = "whsec_stripe_identity_test_secret_1"
GENERIC_SECRET = "whsec_simulated_test_secret_123"
IDENTITY = {"legalName": "Test Person", "dateOfBirth": "1990-04-02", "country": "US", "idType": "passport",
            "idNumber": "X12345678"}


@pytest.fixture
def stripe_identity(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "verification_provider", "stripe_identity")
    monkeypatch.setattr(s, "finance_providers_approved", True)
    monkeypatch.setattr(s, "stripe_identity_secret_key", "sk_test_identity_123")
    monkeypatch.setattr(s, "stripe_identity_return_url", "https://app.example.com/verification")
    monkeypatch.setattr(s, "provider_webhook_secrets", f"stripe_identity:{STRIPE_SECRET},simulated:{GENERIC_SECRET}")
    calls = []

    async def fake_post(self, path, form, idempotency_key):
        calls.append({"path": path, "form": form, "key": idempotency_key, "auth": self.key})
        n = len(calls)
        return 200, {"id": f"vs_test_{n}", "object": "identity.verification_session", "status": "requires_input",
                     "url": f"https://verify.stripe.com/start/test_{n}"}
    monkeypatch.setattr(vproviders.StripeIdentityProvider, "_post", fake_post)
    return calls


def stripe_event(client, event_type, session, *, event_id=None, secret=STRIPE_SECRET, t=None):
    body = json.dumps({"id": event_id or f"evt_{event_type}_{session['id']}", "type": event_type,
                       "data": {"object": session}}).encode()
    t = int(time.time()) if t is None else t
    sig = webhooks.sign(secret, body, t)        # Stripe uses the same t=,v1= HMAC scheme, in its own header
    return client.post("/api/providers/webhooks/stripe_identity", content=body, headers={"Stripe-Signature": sig})


def test_identity_creates_a_session_and_the_webhook_decides_it(client, stripe_identity):
    fl = bearer(signup(client, email="si@example.com")["token"])
    check = client.post("/api/verification/identity", headers=fl, json=IDENTITY).json()
    assert check["status"] == "pending" and check["sessionUrl"] == "https://verify.stripe.com/start/test_1"
    call = stripe_identity[0]
    assert call["path"] == "/identity/verification_sessions" and call["auth"] == "sk_test_identity_123"
    assert call["form"]["type"] == "document" and call["form"]["options[document][require_matching_selfie]"] == "true"
    assert call["form"]["metadata[check_id]"] == check["id"] and call["key"] == f"autogig-identity-{check['id']}"
    assert call["form"]["metadata[user_id]"] == uid(client, "si@example.com")
    assert "X12345678" not in json.dumps(call["form"])                       # the document number isn't sent

    session = {"id": "vs_test_1", "object": "identity.verification_session", "status": "requires_input",
               "type": "document", "last_error": {"code": "selfie_face_mismatch", "reason": "The selfie didn't match."}}
    res = stripe_event(client, "identity.verification_session.requires_input", session)
    assert res.status_code == 200 and res.json()["result"] == {"matched": True, "status": "in_review"}
    # The member retries in the same session; Stripe then verifies it.
    done = stripe_event(client, "identity.verification_session.verified", {**session, "status": "verified",
                                                                           "last_error": None})
    assert done.json()["result"] == {"matched": True, "status": "passed"}
    overview = client.get("/api/verification", headers=fl).json()
    assert overview["identityOk"] is True and overview["level"] == 1
    assert run(client, cstore.profile, uid(client, "si@example.com"))["kyc"]["status"] == "verified"
    assert stripe_event(client, "identity.verification_session.verified", session).json()["status"] == "duplicate"


def test_canceled_session_fails_and_other_stripe_events_are_ignored(client, stripe_identity):
    fl = bearer(signup(client, email="si2@example.com")["token"])
    client.post("/api/verification/identity", headers=fl, json=IDENTITY)
    res = stripe_event(client, "identity.verification_session.canceled", {"id": "vs_test_1", "status": "canceled"})
    assert res.json()["result"]["status"] == "failed"
    other = stripe_event(client, "identity.verification_session.processing", {"id": "vs_test_1"})
    assert other.json()["result"] == {"ignored": True}


def test_stripe_signatures_are_checked_with_its_own_header_and_secret(client, stripe_identity):
    session = {"id": "vs_nope"}
    assert stripe_event(client, "identity.verification_session.verified", session, secret=GENERIC_SECRET).status_code == 401
    assert stripe_event(client, "identity.verification_session.verified", session, t=int(time.time()) - 600).status_code == 401
    body = json.dumps({"id": "evt_x", "type": "noop", "data": {}}).encode()
    # The generic header isn't accepted for a provider with its own scheme.
    res = client.post("/api/providers/webhooks/stripe_identity", content=body,
                      headers={"X-Provider-Signature": webhooks.sign(STRIPE_SECRET, body)})
    assert res.status_code == 401
    # Several v1 signatures (Stripe rolling secrets): any match is enough.
    t = int(time.time())
    good = webhooks.sign(STRIPE_SECRET, body, t).split("v1=")[1]
    res = client.post("/api/providers/webhooks/stripe_identity", content=body,
                      headers={"Stripe-Signature": f"t={t},v1=deadbeef,v1={good}"})
    assert res.status_code == 200 and res.json()["result"] == {"ignored": True}


def test_adapter_is_refused_without_approval_or_with_a_live_key(client, stripe_identity, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "finance_providers_approved", False)
    fl = bearer(signup(client, email="si3@example.com")["token"])
    assert client.post("/api/verification/identity", headers=fl, json=IDENTITY).status_code == 503
    monkeypatch.setattr(s, "finance_providers_approved", True)
    monkeypatch.setattr(s, "stripe_identity_secret_key", "")
    monkeypatch.setattr(s, "stripe_secret_key", "")
    assert client.post("/api/verification/identity", headers=fl, json=IDENTITY).status_code == 503
    monkeypatch.setattr(s, "stripe_secret_key", "sk_test_fallback")             # falls back to STRIPE_SECRET_KEY
    res = client.post("/api/verification/identity", headers=fl, json=IDENTITY)
    assert res.status_code == 200 and stripe_identity[-1]["auth"] == "sk_test_fallback"
    from app.config import Settings
    prod = Settings(environment="production", stripe_identity_secret_key="sk_live_x")
    assert any("STRIPE_IDENTITY_SECRET_KEY" in p for p in prod.production_problems())
    readiness = registry.readiness()
    row = next(r for r in readiness["capabilities"] if r["capability"] == "verification")
    assert row["provider"] == "stripe_identity" and all(c["ok"] for c in row["checks"])


def test_provider_errors_free_the_check_slot(client, stripe_identity, monkeypatch):
    async def refused(self, path, form, idempotency_key):
        return 400, {"error": {"message": "Identity isn't activated on this account."}}
    monkeypatch.setattr(vproviders.StripeIdentityProvider, "_post", refused)
    fl = bearer(signup(client, email="si4@example.com")["token"])
    assert client.post("/api/verification/identity", headers=fl, json=IDENTITY).status_code == 503

    async def works(self, path, form, idempotency_key):
        return 200, {"id": "vs_retry", "status": "requires_input", "url": "https://verify.stripe.com/start/retry"}
    monkeypatch.setattr(vproviders.StripeIdentityProvider, "_post", works)
    again = client.post("/api/verification/identity", headers=fl, json=IDENTITY)     # the failed attempt freed the slot
    assert again.status_code == 200 and again.json()["status"] == "pending"


def test_issuer_clearing_and_reversal_events_adjust_the_balance(client, owner, monkeypatch):
    monkeypatch.setattr(get_settings(), "provider_webhook_secrets", f"simulated:{GENERIC_SECRET}")
    fl = freelancer(client, owner)
    fund_wallet(client, fl, 100_00)
    client.post("/api/banking/cards", headers=fl)
    user_id = uid(client, "fl@example.com")
    ref = run(client, cstore.find, "debit_cards", {"user_id": user_id})[0]["provider_ref"]

    def event(eid, etype, data):
        body = json.dumps({"id": eid, "type": etype, "data": data}).encode()
        return client.post("/api/providers/webhooks/simulated", content=body,
                           headers={"X-Provider-Signature": webhooks.sign(GENERIC_SECRET, body)}).json()
    base = {"card_reference": ref, "merchant": "Figma", "category": "software", "channel": "online"}
    assert event("a1", "card.authorization.request", {**base, "amount_cents": 30_00, "authorization_id": "au1"})["result"]["approved"]
    assert event("a2", "card.authorization.request", {**base, "amount_cents": 20_00, "authorization_id": "au2"})["result"]["approved"]
    wallet = lambda: ledger.usd(run(client, ledger.balances), f"wallet:{user_id}")  # noqa: E731
    assert wallet() == 50_00
    cleared = event("c1", "card.transaction.cleared", {"card_reference": ref, "authorization_id": "au1", "amount_cents": 25_00})
    assert cleared["result"] == {"matched": True, "status": "approved"} and wallet() == 55_00
    event("c1b", "card.transaction.cleared", {"card_reference": ref, "authorization_id": "au1", "amount_cents": 25_00})
    assert wallet() == 55_00                                                     # once
    reversed_ = event("r1", "card.transaction.reversed", {"card_reference": ref, "authorization_id": "au2"})
    assert reversed_["result"] == {"matched": True, "status": "reversed"} and wallet() == 75_00
    assert event("r2", "card.transaction.reversed", {"card_reference": ref, "authorization_id": "au1"})["result"]["status"] == "approved"
    assert event("r3", "card.transaction.reversed", {"card_reference": "nope", "authorization_id": "au1"})["result"] == {"matched": False}
