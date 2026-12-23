"""Insurance partner accounts are deny-by-default: only the allowlisted (method, route template) pairs work for them,
whatever a route's own guard says. Other roles are unchanged. A new route becomes reachable by insurers only if it is
added to app/auth.py INSURER_ROUTES *and* to EXPECTED below, so widening the list is always a reviewed, visible change."""
import re

import pytest

from conftest import bearer, memory_only, run, signup
from app import auth, db, ratelimit, security
from app.access import store as access_store
from app.config import get_settings
from app.main import app
from app.routers.api_keys import hash_key  # noqa: F401  (keys are created through the API below)
from test_route_auth_sweep import PUBLIC, _routes

# The reviewed list, kept here on purpose and compared with the code (not imported from it).
EXPECTED = {
    ("GET", "/api/insurer/me"), ("PUT", "/api/insurer/profile"),
    ("POST", "/api/insurer/documents"), ("GET", "/api/insurer/documents/{doc_id}/file"),
    ("GET", "/api/insurer/products"), ("POST", "/api/insurer/products"), ("PATCH", "/api/insurer/products/{product_id}"),
    ("POST", "/api/insurer/products/{product_id}/submit"), ("POST", "/api/insurer/products/{product_id}/publish"),
    ("POST", "/api/insurer/products/{product_id}/unpublish"),
    ("GET", "/api/insurer/applications"), ("GET", "/api/insurer/applications/{app_id}/messages"),
    ("POST", "/api/insurer/applications/{app_id}/messages"), ("POST", "/api/insurer/applications/{app_id}/status"),
    ("GET", "/api/insurer/claims"), ("GET", "/api/insurer/analytics"),
    ("GET", "/api/auth/me"), ("POST", "/api/auth/verify-email"), ("POST", "/api/auth/resend-verification"),
    ("GET", "/api/me/terms"), ("POST", "/api/me/terms/accept"),
    ("GET", "/api/me/deletion"), ("GET", "/api/me/deletion/preview"), ("POST", "/api/me/deletion"),
    ("DELETE", "/api/me/deletion"), ("POST", "/api/me/export"),
}


@pytest.fixture(autouse=True)
def center_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "protection_center", "all")


def _insurer(client, email="ins-guard@example.com"):
    return bearer(signup(client, email=email, role="insurer")["token"])


def _reset_limits(client):
    """Clear the request budgets: in memory, and in the rate_limits collection when the tests run against Mongo
    (there the counters outlive the in-memory dicts, and a fast sweep of every route would otherwise hit 429)."""
    ratelimit.reset_memory()
    if ratelimit.backend() == "mongo":
        run(client, db._get_db().rate_limits.delete_many, {})


def _hit(client, headers, method, path):
    _reset_limits(client)
    url = re.sub(r"\{[^}]+\}", "x", path)
    kw = {"json": {}} if method not in ("GET", "DELETE") else {}
    return client.request(method, url, headers=headers, **kw)


def _denied_by_guard(resp) -> bool:
    return resp.status_code == 403 and resp.json().get("detail") == auth.INSURER_DENIED


def test_the_code_list_matches_the_reviewed_list_and_every_entry_is_a_real_route():
    prefix = get_settings().api_prefix
    assert {(m, prefix + p) for m, p in auth.INSURER_ROUTES} == EXPECTED
    real = set(_routes())
    stale = [e for e in EXPECTED if e not in real]
    assert not stale, f"allowlisted routes that no longer exist: {stale}"
    assert len(EXPECTED) == 26


def test_an_insurer_gets_only_the_allowlist_and_public_routes_across_every_route(client):
    ins = _insurer(client)
    leaked, wrongly_blocked = [], []
    for method, path in sorted(_routes()):
        if (method, path) in PUBLIC or path == "/api/auth/login":      # sign-in itself needs no session
            continue
        resp = _hit(client, ins, method, path)
        if (method, path) in EXPECTED:
            if _denied_by_guard(resp):
                wrongly_blocked.append((method, path))
        elif not _denied_by_guard(resp):
            leaked.append((method, path, resp.status_code))          # a new route reachable without being allowlisted
        if resp.status_code == 401:                                   # a probe that ended its own session: sign back in
            ins = bearer(client.post("/api/auth/login", json={"email": "ins-guard@example.com", "password": "correct-horse"}).json()["token"])
    assert not leaked, f"routes an insurer can reach that are not allowlisted: {leaked}"
    assert not wrongly_blocked, f"allowlisted routes the guard refuses: {wrongly_blocked}"


def test_a_guard_refusal_does_not_end_the_session(client):
    ins = _insurer(client)
    denied = _hit(client, ins, "GET", "/api/banking/accounts")
    assert _denied_by_guard(denied)
    _reset_limits(client)
    assert client.get("/api/auth/me", headers=ins).status_code == 200      # still signed in
    assert client.get("/api/insurer/me", headers=ins).status_code == 200


def test_the_allowlist_matches_the_template_not_a_prefix(client):
    ins = _insurer(client)
    for path in ("/api/insurers", "/api/insurer-admin/queues", "/api/insurer/admin/queues", "/api/me/terms-of-use",
                 "/api/auth/me/extra", "/api/me/deletion/preview/x"):
        assert not client.get(path, headers=ins).status_code == 200, path
    assert _denied_by_guard(_hit(client, ins, "GET", "/api/insurer/admin/queues"))     # staff routes are not allowlisted
    assert _denied_by_guard(_hit(client, ins, "POST", "/api/me/sessions/sign-out-others"))   # same /me family, not listed


def test_an_owner_address_on_an_insurer_account_gets_no_extra_reach(client):
    both = _insurer(client, email="owner@example.com")                    # OWNER_EMAILS contains this address
    assert get_settings().owner_email_set and "owner@example.com" in get_settings().owner_email_set
    for method, path in (("GET", "/api/audit-log"), ("GET", "/api/capital/admin/verifications"),
                         ("GET", "/api/banking/accounts"), ("GET", "/api/insurer/admin/queues")):
        assert _denied_by_guard(_hit(client, both, method, path)), path
    assert client.get("/api/insurer/me", headers=both).status_code == 200


@memory_only
def test_an_api_key_on_an_insurer_account_is_held_to_the_same_list(client):
    access_store.reset_memory()
    data = signup(client, email="key-ins@example.com")
    headers = bearer(auth.create_access_token(data["user"]))
    secret = client.post("/api/api-keys", json={"name": "k", "scopes": ["read", "write"], "expiresInDays": 30}, headers=headers).json()["secret"]
    run(client, db.update_user, "key-ins@example.com", {"role": "insurer"})        # the account becomes an insurer account
    for hdr in ({"X-API-Key": secret}, bearer(secret)):
        assert _denied_by_guard(client.get("/api/banking/accounts", headers=hdr))
        assert _denied_by_guard(client.get("/api/notifications", headers=hdr))
        assert not _denied_by_guard(client.get("/api/auth/me", headers=hdr))
    access_store.reset_memory()


def test_other_roles_are_unchanged(client):
    """No route answers an agency, freelancer or owner account with the insurer refusal, and the usual ones still work."""
    people = {"agency": bearer(signup(client, email="ag-guard@example.com", role="admin")["token"]),
              "freelancer": bearer(signup(client, email="fl-guard@example.com", role="freelancer")["token"])}
    for who, hdr in people.items():
        for method, path in sorted(_routes()):
            if (method, path) in PUBLIC or path.startswith("/api/auth/") or path.startswith("/api/me/sessions"):
                continue
            assert not _denied_by_guard(_hit(client, hdr, method, path)), (who, method, path)
    _reset_limits(client)
    assert client.get("/api/auth/me", headers=people["agency"]).status_code == 200
    assert client.get("/api/notifications", headers=people["freelancer"]).status_code == 200
