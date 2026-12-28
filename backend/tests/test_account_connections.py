"""Order-account connection health, reconnecting, the Nango connection lifecycle, and the Account Keeper."""
import hashlib
import hmac
import json

import httpx
import pytest

from conftest import bearer, run, signup
from app import repo
from app.config import get_settings
from app.fleet import service as fleet_service
from app.orders import store as order_store
from app.orders.adapters.base import AccessRevoked, AdapterError
from test_orders import connect_upwork, upwork  # noqa: F401  (fixture)

ALICE = "alice@example.com"


def _alice(client):
    session = signup(client, email=ALICE, role="freelancer", name="Alice")
    return bearer(session["token"]), session["user"]["id"]


def _account(client, headers, account_id):
    return next(a for a in client.get("/api/orders/accounts", headers=headers).json() if a["id"] == account_id)


def _freelancer_profile(client, headers, user_id, status="active", **fields):
    """A Freelancer.com profile linked to a platform-token order connection (the case the Accounts page shows)."""
    acc = client.post("/api/marketplace-accounts", headers=headers,
                      json={"platform": "freelancer", "handle": "alice_dev"}).json()
    conn = run(client, order_store.add_account, user_id, {
        "platform": "Freelancer.com", "label": "Freelancer.com · alice_dev", "status": status, "handle": "alice_dev",
        "connection": {"kind": "platform_token"}, "external_account_id": "7", "consecutive_failures": 0, **fields})
    return acc, conn


def _profile(client, headers, acc_id):
    accounts = client.get("/api/marketplace-accounts", headers=headers).json()["accounts"]
    return next(a for a in accounts if a["id"] == acc_id)


# --------------------------------------------------------------------------- #
# Health and level
# --------------------------------------------------------------------------- #
def test_a_connection_that_needs_reauth_is_not_connected(client):
    alice, uid = _alice(client)
    acc, conn = _freelancer_profile(client, alice, uid)
    profile = _profile(client, alice, acc["id"])
    assert profile["level"] == "connected"
    assert profile["connection"]["health"] == {"status": "healthy", "lastSyncAt": None, "lastError": None,
                                               "consecutiveFailures": 0}

    run(client, order_store.update_account, uid, conn["id"], {
        "status": "needs_reauth", "last_sync_status": "error", "last_sync_error": "Token revoked",
        "consecutive_failures": 1})
    profile = _profile(client, alice, acc["id"])
    assert profile["level"] == "self_declared"
    assert profile["connection"]["health"]["status"] == "needs_reauth"
    assert profile["connection"]["health"]["lastError"] == "Token revoked"


def test_order_accounts_expose_health(client, upwork):  # noqa: F811
    alice, uid = _alice(client)
    account = connect_upwork(client, alice, "conn-a")
    assert account["health"]["status"] == "healthy"
    upwork.fail = AdapterError("Platform timed out")
    client.post(f"/api/orders/accounts/{account['id']}/sync", headers=alice)
    health = _account(client, alice, account["id"])["health"]
    assert health["status"] == "failing" and health["consecutiveFailures"] >= 1
    assert health["lastError"] == "Platform timed out"


# --------------------------------------------------------------------------- #
# Reconnect
# --------------------------------------------------------------------------- #
def test_reconnect_checks_the_platform_and_resumes_syncing(client, upwork):  # noqa: F811
    alice, uid = _alice(client)
    account = connect_upwork(client, alice, "conn-a")
    upwork.fail = AccessRevoked("Access was revoked")
    client.post(f"/api/orders/accounts/{account['id']}/sync", headers=alice)
    broken = _account(client, alice, account["id"])
    assert broken["status"] == "needs_reauth" and broken["nextSyncAt"] is None

    upwork.fail = None
    res = client.post(f"/api/orders/accounts/{account['id']}/reconnect", headers=alice)
    assert res.status_code == 200, res.text
    fixed = res.json()
    assert fixed["status"] == "active" and fixed["consecutiveFailures"] == 0 and fixed["lastSyncError"] is None
    assert fixed["health"]["status"] == "healthy"
    events = client.get("/api/orders/events", headers=alice, params={"type": "account_reconnected"}).json()
    assert len(events) == 1


def test_reconnect_refuses_a_different_account_and_email_only_accounts(client, upwork, monkeypatch):  # noqa: F811
    alice, uid = _alice(client)
    account = connect_upwork(client, alice, "conn-a")
    # conn-b identifies as a different Upwork account.
    res = client.post(f"/api/orders/accounts/{account['id']}/reconnect", headers=alice, json={"connectionId": "conn-b"})
    assert res.status_code == 409 and "different" in res.json()["detail"]
    assert _account(client, alice, account["id"])["status"] == "active"

    email_only = run(client, order_store.add_account, uid, {
        "platform": "Fiverr", "label": "Fiverr", "status": "active", "connection": {"kind": "email"}})
    assert client.post(f"/api/orders/accounts/{email_only['id']}/reconnect", headers=alice).status_code == 422
    assert client.post("/api/orders/accounts/nope/reconnect", headers=alice).status_code == 404
    bob = bearer(signup(client, email="bob@example.com")["token"])
    assert client.post(f"/api/orders/accounts/{account['id']}/reconnect", headers=bob).status_code == 404
    assert client.post(f"/api/orders/accounts/{account['id']}/reconnect", headers=alice,
                       json={"bogus": True}).status_code == 422


def test_reconnect_keeps_the_failure_when_the_platform_still_refuses(client, upwork, monkeypatch):  # noqa: F811
    alice, uid = _alice(client)
    account = connect_upwork(client, alice, "conn-a")
    run(client, order_store.update_account, uid, account["id"], {"status": "needs_reauth"})

    async def refuse(acc):
        raise AccessRevoked("Still revoked")

    monkeypatch.setattr(upwork.adapter, "identify", refuse)
    res = client.post(f"/api/orders/accounts/{account['id']}/reconnect", headers=alice)
    assert res.status_code == 502
    assert _account(client, alice, account["id"])["status"] == "needs_reauth"


# --------------------------------------------------------------------------- #
# Nango lifecycle
# --------------------------------------------------------------------------- #
def _signed(body: dict) -> tuple[str, dict]:
    raw = json.dumps(body)
    return raw, {"X-Nango-Hmac-Sha256": hmac.new(b"signing-key", raw.encode(), hashlib.sha256).hexdigest()}


def test_a_failed_nango_auth_webhook_marks_accounts_for_reconnect_and_tells_the_user(client, upwork, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "nango_webhook_signing_key", "signing-key")
    alice, uid = _alice(client)
    account = connect_upwork(client, alice, "conn-a")
    raw, headers = _signed({"type": "auth", "operation": "refresh", "success": False, "providerConfigKey": "standin",
                            "connectionId": "conn-a", "error": {"type": "refresh_token_external_error",
                                                                 "description": "secret provider text"}})
    res = client.post("/api/orders/webhooks/nango", content=raw, headers=headers)
    assert res.status_code == 200 and res.json() == {"accepted": True, "matched": 1, "needsReauth": 1}
    broken = _account(client, alice, account["id"])
    assert broken["status"] == "needs_reauth" and broken["nextSyncAt"] is None
    assert broken["health"]["status"] == "needs_reauth"
    assert "secret provider text" not in json.dumps(broken)
    notes = run(client, repo.list_for, "notifications", uid)
    assert any(n["title"].startswith("Reconnect") for n in notes)

    # Repeated deliveries don't notify again; a successful auth event or an unknown connection changes nothing.
    assert client.post("/api/orders/webhooks/nango", content=raw, headers=headers).json()["needsReauth"] == 0
    ok_raw, ok_headers = _signed({"type": "auth", "operation": "refresh", "success": True,
                                  "providerConfigKey": "standin", "connectionId": "conn-b"})
    assert client.post("/api/orders/webhooks/nango", content=ok_raw, headers=ok_headers).json()["matched"] == 0
    # Unsigned events are refused as before.
    assert client.post("/api/orders/webhooks/nango", content=raw,
                       headers={"X-Nango-Hmac-Sha256": "0" * 64}).status_code == 401


def _save_nango(client, uid, key="github", connection_id="nc-1"):
    run(client, repo.update_settings_doc, uid,
        {"nangoConnections": {key: {"connectionId": connection_id, "connectedAt": "2026-12-01T00:00:00Z"}}}, {})


def test_deleting_a_nango_connection_deletes_it_at_nango_and_here(client, monkeypatch):
    alice, uid = _alice(client)
    monkeypatch.setattr(get_settings(), "nango_secret_key", "nango-secret")
    _save_nango(client, uid)
    linked = run(client, order_store.add_account, uid, {
        "platform": "Upwork", "label": "Linked", "status": "active", "consecutive_failures": 0,
        "connection": {"kind": "nango", "integrationId": "github", "connectionId": "nc-1"}})
    seen = []

    async def send(self, request, **kwargs):
        seen.append(request)
        return httpx.Response(204, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    res = client.delete("/api/integrations/nango/github", headers=alice)
    assert res.status_code == 200, res.text
    assert res.json() == {"ok": True, "integrationId": "github", "remote": "deleted", "accountsNeedingReconnect": 1}
    assert seen[0].method == "DELETE" and seen[0].url.path.endswith("/connection/nc-1")
    assert seen[0].url.params["provider_config_key"] == "github"
    assert seen[0].headers["authorization"] == "Bearer nango-secret"
    assert client.get("/api/integrations/nango", headers=alice).json()["connections"] == {}
    assert run(client, order_store.get_account, uid, linked["id"])["status"] == "needs_reauth"
    assert client.delete("/api/integrations/nango/github", headers=alice).status_code == 404


@pytest.mark.parametrize("respond,remote", [
    (lambda request: httpx.Response(404, request=request), "already_gone"),
    (lambda request: httpx.Response(500, request=request), "failed"),
    (None, "failed"),     # network error
])
def test_local_settings_are_cleaned_even_when_nango_fails(client, monkeypatch, respond, remote):
    alice, uid = _alice(client)
    monkeypatch.setattr(get_settings(), "nango_secret_key", "nango-secret")
    _save_nango(client, uid)

    async def send(self, request, **kwargs):
        if respond is None:
            raise httpx.ConnectError("down", request=request)
        return respond(request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    res = client.delete("/api/integrations/nango/github", headers=alice)
    assert res.status_code == 200 and res.json()["remote"] == remote
    assert client.get("/api/integrations/nango", headers=alice).json()["connections"] == {}


def test_without_nango_configured_the_connection_is_only_forgotten_here(client):
    alice, uid = _alice(client)
    _save_nango(client, uid)
    res = client.delete("/api/integrations/nango/github", headers=alice)     # outbound HTTP would fail the test
    assert res.status_code == 200 and res.json()["remote"] == "skipped"


# --------------------------------------------------------------------------- #
# Account Keeper
# --------------------------------------------------------------------------- #
def test_the_keeper_counts_unhealthy_connections_as_issues(client, monkeypatch):
    monkeypatch.setattr(fleet_service, "BACKGROUND", False)
    alice, uid = _alice(client)
    _freelancer_profile(client, alice, uid, status="needs_reauth", last_sync_error="Token revoked")
    run(client, order_store.add_account, uid, {
        "platform": "Upwork", "label": "Studio Upwork", "status": "active", "consecutive_failures": 3,
        "last_sync_status": "error", "last_sync_error": "Timeout",
        "connection": {"kind": "nango", "integrationId": "standin", "connectionId": "c"}})
    run(client, order_store.add_account, uid, {
        "platform": "Fiverr", "label": "Fiverr mail", "status": "active", "connection": {"kind": "email"}})
    res = client.post("/api/fleet/agents/keeper/run", headers=alice, json={})
    assert res.status_code == 202, res.text
    run_ = res.json()["run"]
    texts = [s["text"] for s in run_["steps"]]
    assert ("Freelancer.com · alice_dev: the platform stopped accepting this connection. "
            "Reconnect it in Accounts & Gigs.") in texts
    assert "Studio Upwork: order sync is failing (3 attempts in a row). Check it in Accounts & Gigs." in texts
    assert not any("Fiverr mail" in t for t in texts)
    # The profile isn't connected any more, so it also counts as unverified.
    assert run_["metrics"]["connections"] == 2
    assert run_["metrics"]["issues"] >= 3
