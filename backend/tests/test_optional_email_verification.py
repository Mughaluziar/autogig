"""EMAIL_VERIFICATION_REQUIRED=false: accounts work at once without proving their address, stay marked unverified,
and can't touch money features or owner rights until verification exists."""
import pytest

from conftest import bearer, run
from app import auth, db, oauth, ratelimit
from app.config import get_settings
from app.main import app
from app.routers import auth as auth_routes

PASSWORD = "a-long-password-123"
MONEY_REFUSAL = "Verify your email address to use money features."


@pytest.fixture
def settings(monkeypatch):
    """Production behaviour with no email sender, as deployed today."""
    s = get_settings()
    for name, value in {"environment": "production", "email_verification": True, "email_verification_required": True,
                        "resend_api_key": None, "smtp_host": None, "simulated_modules": "all",
                        "allow_public_simulated_modules": True}.items():
        monkeypatch.setattr(s, name, value)
    return s


@pytest.fixture
def optional(settings, monkeypatch):
    monkeypatch.setattr(settings, "email_verification_required", False)
    return settings


def register(client, email="new@example.com", role="freelancer"):
    ratelimit._auth_hits.clear()
    return client.post("/api/auth/signup", json={"name": "New Person", "email": email, "password": PASSWORD, "role": role})


def login(client, email="new@example.com"):
    return client.post("/api/auth/login", json={"email": email, "password": PASSWORD})


def stored(client, email="new@example.com"):
    return run(client, db.find_user, email)


def make_account(client, email, role="freelancer", verified=True):
    async def create():
        return await db.create_user("Old Person", email, auth.hash_password(PASSWORD), role, None,
                                    extra={"email_verified": verified, "profile": {}})
    run(client, create)


# ------------------------------------------------------------------------------------------------ enabled (default)
def test_verification_is_required_by_default():
    assert type(get_settings()).model_fields["email_verification_required"].default is True


def test_required_signup_without_an_email_sender_creates_nothing(client, settings):
    assert register(client).status_code == 503
    assert stored(client) is None


# ----------------------------------------------------------------------------------------------------------- disabled
def test_signup_and_login_work_at_once_and_the_address_stays_unverified(client, optional):
    res = register(client)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["user"]["emailVerified"] is False and body["user"]["verificationRequired"] is False
    assert stored(client)["email_verified"] is False and "verify" not in stored(client)
    assert stored(client)["password_hash"] != PASSWORD and auth.verify_password(stored(client), PASSWORD)
    again = login(client)
    assert again.status_code == 200, again.text
    assert client.get("/api/auth/me", headers=bearer(again.json()["token"])).status_code == 200
    assert client.get("/api/pool/specs", headers=bearer(again.json()["token"])).status_code == 200


def test_a_second_signup_cannot_take_over_the_account(client, optional):
    assert register(client).status_code == 200
    first = stored(client)["id"]
    assert register(client).status_code == 409
    assert stored(client)["id"] == first


def test_weak_password_and_signup_rate_limit_still_apply(client, optional):
    ratelimit._auth_hits.clear()
    weak = client.post("/api/auth/signup", json={"name": "A", "email": "w@example.com", "password": "short", "role": "freelancer"})
    assert weak.status_code == 422
    codes = [client.post("/api/auth/signup", json={"name": "A", "email": f"r{i}@example.com", "password": PASSWORD,
                                                   "role": "freelancer"}).status_code for i in range(25)]
    assert 429 in codes


def money_routes():
    """Every state-changing route under a money prefix, with placeholders filled in."""
    found = []
    for path, operations in app.openapi()["paths"].items():
        methods = {m.upper() for m in operations} & {"POST", "PUT", "PATCH", "DELETE"}
        relative = path.removeprefix("/api")
        if not methods or "webhook" in relative or relative.startswith("/pay/"):
            continue  # signed provider callbacks and the client's pay link have no account
        if any(relative == p or relative.startswith(p + "/") for p in auth.MONEY_PATHS):
            url = "/".join("x" if part.startswith("{") else part for part in path.split("/"))
            found += [(m, url) for m in methods]
    return found


def test_every_money_route_refuses_an_unverified_account(client, optional):
    headers = bearer(register(client).json()["token"])
    routes = money_routes()
    assert len(routes) > 60
    for method, url in routes:
        res = client.request(method, url, headers=headers, json={})
        assert res.status_code == 403 and MONEY_REFUSAL in res.text, f"{method} {url} -> {res.status_code} {res.text[:80]}"


def test_a_verified_account_keeps_its_money_features(client, optional):
    make_account(client, "old@example.com")
    headers = bearer(login(client, "old@example.com").json()["token"])
    res = client.post("/api/banking/accounts", headers=headers, json={})
    assert res.status_code == 422, res.text  # reached the route: only the empty body is refused


def test_an_owner_address_cannot_be_registered_unverified(client, optional):
    res = register(client, "owner@example.com", role="admin")
    assert res.status_code == 403
    assert stored(client, "owner@example.com") is None


def test_an_unverified_account_holding_an_owner_address_gets_no_access(client, optional):
    make_account(client, "owner@example.com", role="admin", verified=False)
    res = login(client, "owner@example.com")
    assert res.status_code == 200 and res.json()["user"]["owner"] is False
    assert client.get("/api/pool/specs", headers=bearer(res.json()["token"])).status_code == 403


def test_password_recovery_stays_unavailable_without_an_email_sender(client, optional):
    ratelimit._auth_hits.clear()
    res = client.post("/api/auth/forgot-password", json={"email": "new@example.com"})
    assert res.status_code == 503 and "email" in res.json()["detail"].lower()
    providers = client.get("/api/auth/providers").json()
    assert providers["emailVerification"] == {"enforced": False, "delivery": "off"}
    assert providers["passwordReset"] is False


def test_turning_verification_back_on_needs_only_the_flag(client, optional, monkeypatch):
    make_account(client, "old@example.com")
    token = register(client).json()["token"]
    monkeypatch.setattr(optional, "email_verification_required", True)
    assert client.get("/api/pool/specs", headers=bearer(token)).status_code == 403
    assert login(client).json()["user"]["verificationRequired"] is True
    old = login(client, "old@example.com").json()
    assert old["user"]["verificationRequired"] is False
    assert client.get("/api/pool/specs", headers=bearer(old["token"])).status_code == 200


def test_linking_a_social_login_to_an_unverified_account_removes_the_old_password(client, optional):
    assert register(client).status_code == 200
    ident = oauth.Identity("subject-1", "new@example.com", True, "New Person")
    doc, created = run(client, auth_routes._account_for, ident, "google", "freelancer")
    assert created is False and doc["email_verified"] is True
    assert not doc.get("password_hash")
    assert login(client).status_code == 401


def signup_statuses(client, count, prefix):
    """Back-to-back signups from one address, without clearing the request counters."""
    ratelimit._auth_hits.clear()
    return [client.post("/api/auth/signup", json={"name": "New Person", "email": f"{prefix}{i}@example.com",
                                                  "password": PASSWORD, "role": "freelancer"}).status_code
            for i in range(count)]


def test_signups_without_email_proof_are_capped_per_address(client, optional):
    assert signup_statuses(client, 7, "burst") == [200] * 5 + [429] * 2
    assert stored(client, "burst5@example.com") is None
    assert login(client, "burst0@example.com").status_code == 200   # signing in keeps its own allowance


def test_the_tighter_signup_cap_does_not_apply_while_email_is_proven(client, settings):
    assert 429 not in signup_statuses(client, 7, "proven")
