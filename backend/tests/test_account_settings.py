"""Account settings: where you're signed in, two-step sign-in, sign-in methods, and display preferences."""
import json
import time
from urllib.parse import parse_qs, urlparse

import jwt
import pytest

from app import auth, crypto, db
from app.account_settings import devices, two_step
from app.config import get_settings
from conftest import bearer, run, signup
from test_auth_oauth import finish, providers, sign_in  # noqa: F401  (fixture)

CHROME_WINDOWS = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/131.0.0.0 Safari/537.36")
SAFARI_IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                 "Version/18.1 Mobile/15E148 Safari/604.1")
STEP = 60_000_000          # a fixed TOTP time step, so codes don't depend on the clock


@pytest.fixture
def fixed_clock(monkeypatch):
    monkeypatch.setattr(two_step, "current_step", lambda now=None: STEP)
    return STEP


def login(client, email="agency@example.com", password="correct-horse", **headers):
    res = client.post("/api/auth/login", json={"email": email, "password": password}, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def headers_for(token, ua=CHROME_WINDOWS):
    return {**bearer(token), "User-Agent": ua}


def sessions_of(client, token, ua=CHROME_WINDOWS):
    res = client.get("/api/me/sessions", headers=headers_for(token, ua))
    assert res.status_code == 200, res.text
    return res.json()["sessions"]


def turn_on_two_step(client, token, password="correct-horse"):
    setup = client.post("/api/me/two-step/setup", json={"password": password}, headers=bearer(token))
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"].replace(" ", "")
    res = client.post("/api/me/two-step/enable", json={"code": two_step.code_at(secret, STEP)}, headers=bearer(token))
    assert res.status_code == 200, res.text
    return secret, res.json()["recoveryCodes"]


# --------------------------------------------------------------------------------------------------------------
# Where you're signed in
# --------------------------------------------------------------------------------------------------------------
def test_device_label_and_short_address():
    assert devices.device_label(CHROME_WINDOWS) == "Chrome on Windows"
    assert devices.device_label(SAFARI_IPHONE) == "Safari on iPhone"
    assert devices.device_label("Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0") == "Firefox on Linux"
    assert devices.device_label("") == "Unknown device"
    assert devices.ip_hint("93.184.216.77") == "93.184.216.x"
    assert devices.ip_hint("2a00:1450:4001:12::1") == "2a00:1450:4001::/48"
    assert devices.ip_hint("testclient") == ""
    for internal in ("10.196.165.4", "172.16.0.9", "192.168.1.5", "100.64.0.3", "127.0.0.1", "169.254.1.1", "fd00::1",
                     "fe80::1", "::1", "104.16.1.1"):       # internal, loopback, link-local, shared, a Cloudflare edge
        assert devices.ip_hint(internal) == "", internal


def test_the_list_shows_this_session_without_its_token(client):
    token = signup(client)["token"]
    [row] = sessions_of(client, token)
    assert row["current"] is True and row["device"] == "Chrome on Windows" and row["methodLabel"] == "Password"
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["jti"] not in json.dumps(row) and len(row["id"]) == 24
    assert row["signedInAt"] and row["lastSeenAt"] and row["expiresAt"]


def test_two_sign_ins_are_listed_and_one_can_end_the_other(client):
    signup(client)
    laptop = login(client)["token"]
    phone = login(client)["token"]
    assert client.get("/api/notifications", headers=headers_for(phone, SAFARI_IPHONE)).status_code == 200
    rows = sessions_of(client, laptop)
    devices_seen = {r["device"]: r for r in rows}
    assert set(devices_seen) >= {"Chrome on Windows", "Safari on iPhone"}
    other = devices_seen["Safari on iPhone"]
    assert other["current"] is False
    res = client.delete(f"/api/me/sessions/{other['id']}", headers=headers_for(laptop))
    assert res.status_code == 200, res.text
    assert "Safari on iPhone" not in {r["device"] for r in res.json()["sessions"]}
    ended = client.get("/api/notifications", headers=bearer(phone))
    assert ended.status_code == 401 and "Session ended" in ended.json()["detail"]
    assert client.get("/api/notifications", headers=bearer(laptop)).status_code == 200
    assert client.delete(f"/api/me/sessions/{other['id']}", headers=bearer(laptop)).status_code == 404


def test_the_current_session_is_ended_with_sign_out_not_from_the_list(client):
    token = signup(client)["token"]
    [row] = sessions_of(client, token)
    res = client.delete(f"/api/me/sessions/{row['id']}", headers=bearer(token))
    assert res.status_code == 409 and "Sign out" in res.json()["detail"]
    assert client.delete("/api/me/sessions/not-an-id", headers=bearer(token)).status_code == 404


def test_signing_out_removes_the_session_from_the_list(client):
    signup(client)
    laptop, phone = login(client)["token"], login(client)["token"]
    client.get("/api/notifications", headers=headers_for(phone, SAFARI_IPHONE))
    assert client.post("/api/auth/logout", headers=bearer(phone)).status_code == 200
    assert {r["device"] for r in sessions_of(client, laptop)} == {"Chrome on Windows"}


def test_sign_out_everywhere_else_keeps_this_browser_signed_in(client):
    signup(client)
    laptop, phone = login(client)["token"], login(client)["token"]
    client.get("/api/notifications", headers=headers_for(phone, SAFARI_IPHONE))
    old_claims = jwt.decode(laptop, options={"verify_signature": False})
    res = client.post("/api/me/sessions/sign-out-others", headers=bearer(laptop))
    assert res.status_code == 200, res.text
    fresh = res.json()["token"]
    for gone in (laptop, phone):
        assert client.get("/api/notifications", headers=bearer(gone)).status_code == 401
    [row] = sessions_of(client, fresh)
    assert row["current"] is True
    # The new token is a re-issue, not a new sign-in: same method, same sign-in time.
    claims = jwt.decode(fresh, options={"verify_signature": False})
    assert claims["amr"] == "password" and claims["auth_time"] == old_claims["auth_time"]


def test_api_key_requests_are_not_listed_as_sessions(client):
    token = signup(client)["token"]
    key = client.post("/api/api-keys", json={"name": "CI", "scopes": ["read"], "expiresInDays": 90},
                      headers=bearer(token)).json()["secret"]
    assert client.get("/api/notifications", headers={"Authorization": f"Bearer {key}"}).status_code == 200
    assert len(sessions_of(client, token)) == 1
    assert client.get("/api/me/sessions", headers={"Authorization": f"Bearer {key}"}).status_code == 403


# --------------------------------------------------------------------------------------------------------------
# Two-step sign-in
# --------------------------------------------------------------------------------------------------------------
def test_totp_matches_the_rfc_6238_reference_values():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"       # base32 of the RFC's "12345678901234567890"
    assert two_step.code_at(secret, 59 // 30) == "287082"
    assert two_step.code_at(secret, 1111111109 // 30) == "081804"
    assert two_step.code_at(secret, 2000000000 // 30) == "279037"


def test_a_code_is_valid_one_step_either_side_and_only_after_the_last_used(fixed_clock):
    secret = two_step.new_secret()
    for step in (STEP - 1, STEP, STEP + 1):
        assert two_step.matching_step(secret, two_step.code_at(secret, step)) == step
    assert two_step.matching_step(secret, two_step.code_at(secret, STEP + 2)) is None
    assert two_step.matching_step(secret, two_step.code_at(secret, STEP), after=STEP) is None
    assert two_step.matching_step(secret, "12345") is None


def test_turning_it_on_needs_the_password_and_a_first_code(client, fixed_clock):
    token = signup(client)["token"]
    assert client.post("/api/me/two-step/setup", json={}, headers=bearer(token)).status_code == 403
    assert client.post("/api/me/two-step/setup", json={"password": "wrong-horse"}, headers=bearer(token)).status_code == 403
    setup = client.post("/api/me/two-step/setup", json={"password": "correct-horse"}, headers=bearer(token)).json()
    uri = urlparse(setup["otpauthUri"])
    assert uri.scheme == "otpauth" and uri.netloc == "totp"
    assert parse_qs(uri.query)["issuer"] == ["AutoGig"] and setup["digits"] == 6 and setup["period"] == 30
    secret = setup["secret"].replace(" ", "")
    assert client.get("/api/me/two-step", headers=bearer(token)).json() == {
        "enabled": False, "enabledAt": None, "recoveryCodesLeft": 0, "setupPending": True}
    wrong = client.post("/api/me/two-step/enable", json={"code": "000000"}, headers=bearer(token))
    assert wrong.status_code == 400 and "isn't right" in wrong.json()["detail"]
    on = client.post("/api/me/two-step/enable", json={"code": two_step.code_at(secret, STEP)}, headers=bearer(token))
    assert on.status_code == 200, on.text
    codes = on.json()["recoveryCodes"]
    assert len(codes) == 10 and len(set(codes)) == 10 and all(len(c) == 11 and c[5] == "-" for c in codes)
    status = client.get("/api/me/two-step", headers=bearer(token)).json()
    assert status["enabled"] is True and status["recoveryCodesLeft"] == 10
    assert client.get("/api/auth/me", headers=bearer(token)).json()["user"]["twoStepEnabled"] is True
    assert client.post("/api/me/two-step/setup", json={"password": "correct-horse"},
                       headers=bearer(token)).status_code == 409


def test_setup_gives_up_after_five_wrong_codes(client, fixed_clock):
    token = signup(client)["token"]
    secret = client.post("/api/me/two-step/setup", json={"password": "correct-horse"},
                         headers=bearer(token)).json()["secret"].replace(" ", "")
    for _ in range(5):
        assert client.post("/api/me/two-step/enable", json={"code": "000000"}, headers=bearer(token)).status_code == 400
    res = client.post("/api/me/two-step/enable", json={"code": two_step.code_at(secret, STEP)}, headers=bearer(token))
    assert res.status_code == 429


def test_the_secret_is_encrypted_at_rest(client, fixed_clock, monkeypatch):
    token = signup(client)["token"]
    secret, _ = turn_on_two_step(client, token)
    stored = run(client, db.find_user, "agency@example.com")
    assert stored["totp_secret"].startswith("f1:") and secret not in json.dumps(stored, default=str)
    assert two_step.unseal(stored["totp_secret"]) == secret
    assert all(len(h) == 64 for h in stored["totp_recovery"])
    # Without TOKEN_ENCRYPTION_KEY a key derived from SECRET_KEY seals it instead.
    monkeypatch.setattr(get_settings(), "token_encryption_key", "")
    assert not crypto.configured()
    sealed = two_step.seal(secret)
    assert sealed.startswith("s1:") and two_step.unseal(sealed) == secret
    with pytest.raises(two_step.SecretUnavailable):
        two_step.unseal("x1:" + secret)


def test_password_sign_in_then_asks_for_a_code(client, fixed_clock):
    token = signup(client)["token"]
    secret, _ = turn_on_two_step(client, token)
    first = client.post("/api/auth/login", json={"email": "agency@example.com", "password": "correct-horse"},
                        headers={"X-Session-Mode": "cookie"})
    assert first.status_code == 200
    body = first.json()
    assert body["twoStepRequired"] is True and "token" not in body and "user" not in body
    assert "autopilot_session" not in first.cookies
    # The challenge is not a session.
    assert client.get("/api/notifications", headers=bearer(body["challenge"])).status_code == 401
    done = client.post("/api/auth/login/two-step", json={"challenge": body["challenge"],
                                                         "code": two_step.code_at(secret, STEP + 1)})
    assert done.status_code == 200, done.text
    session = done.json()["token"]
    assert jwt.decode(session, options={"verify_signature": False})["amr"] == "password+totp"
    rows = sessions_of(client, session)
    assert next(r for r in rows if r["current"])["methodLabel"] == "Password and authenticator code"


def test_a_code_works_once_and_a_challenge_works_once(client, fixed_clock):
    token = signup(client)["token"]
    secret, _ = turn_on_two_step(client, token)
    challenge = login(client)["challenge"]
    code = two_step.code_at(secret, STEP + 1)
    assert client.post("/api/auth/login/two-step", json={"challenge": challenge, "code": code}).status_code == 200
    again = client.post("/api/auth/login/two-step", json={"challenge": challenge, "code": code})
    assert again.status_code == 400 and "expired" in again.json()["detail"]
    replay = client.post("/api/auth/login/two-step", json={"challenge": login(client)["challenge"], "code": code})
    assert replay.status_code == 400 and "already used" in replay.json()["detail"]
    # The code that turned it on can't sign in either.
    enabling = client.post("/api/auth/login/two-step", json={"challenge": login(client)["challenge"],
                                                             "code": two_step.code_at(secret, STEP)})
    assert enabling.status_code == 400


def test_wrong_codes_lock_the_second_step_for_fifteen_minutes(client, fixed_clock):
    token = signup(client)["token"]
    secret, _ = turn_on_two_step(client, token)
    challenge = login(client)["challenge"]
    for _ in range(5):
        res = client.post("/api/auth/login/two-step", json={"challenge": challenge, "code": "000000"})
        assert res.status_code == 400
    locked = client.post("/api/auth/login/two-step", json={"challenge": challenge,
                                                           "code": two_step.code_at(secret, STEP + 1)})
    assert locked.status_code == 429


def test_a_bad_or_stale_challenge_is_refused(client, fixed_clock):
    token = signup(client)["token"]
    secret, _ = turn_on_two_step(client, token)
    code = two_step.code_at(secret, STEP + 1)
    challenge = login(client)["challenge"]
    forged = jwt.encode(jwt.decode(challenge, options={"verify_signature": False}), "another-key-0000000000000000000000")
    assert client.post("/api/auth/login/two-step", json={"challenge": forged, "code": code}).status_code == 400
    # A session token is not a challenge either.
    assert client.post("/api/auth/login/two-step", json={"challenge": token, "code": code}).status_code == 400
    doc = run(client, db.find_user, "agency@example.com")
    expired = jwt.encode({**jwt.decode(challenge, options={"verify_signature": False}), "exp": int(time.time()) - 1},
                         two_step._challenge_key(), algorithm="HS256")
    assert client.post("/api/auth/login/two-step", json={"challenge": expired, "code": code}).status_code == 400
    # A password change after the first step ends the challenge.
    assert client.post("/api/auth/change-password", json={"currentPassword": "correct-horse",
                                                          "newPassword": "battery-staple-9"},
                       headers=bearer(token)).status_code == 200
    stale = client.post("/api/auth/login/two-step", json={"challenge": challenge, "code": code})
    assert stale.status_code == 400 and doc["id"]
    assert client.post("/api/auth/login/two-step", json={"challenge": challenge}).status_code in (400, 422)


def test_a_recovery_code_signs_in_once(client, fixed_clock):
    token = signup(client)["token"]
    _, codes = turn_on_two_step(client, token)
    res = client.post("/api/auth/login/two-step", json={"challenge": login(client)["challenge"],
                                                        "recoveryCode": codes[0].upper().replace("-", " ")})
    assert res.status_code == 200, res.text
    assert res.json()["recoveryCodesLeft"] == 9
    assert jwt.decode(res.json()["token"], options={"verify_signature": False})["amr"] == "password+recovery"
    again = client.post("/api/auth/login/two-step", json={"challenge": login(client)["challenge"],
                                                          "recoveryCode": codes[0]})
    assert again.status_code == 400 and "already used" in again.json()["detail"]
    both = client.post("/api/auth/login/two-step", json={"challenge": login(client)["challenge"],
                                                         "code": "123456", "recoveryCode": codes[1]})
    assert both.status_code == 422


def test_new_recovery_codes_replace_the_old_ones(client, fixed_clock):
    token = signup(client)["token"]
    secret, old = turn_on_two_step(client, token)
    res = client.post("/api/me/two-step/recovery-codes", json={"code": two_step.code_at(secret, STEP + 1)},
                      headers=bearer(token))
    assert res.status_code == 200, res.text
    new = res.json()["recoveryCodes"]
    assert set(new).isdisjoint(old)
    assert client.post("/api/auth/login/two-step", json={"challenge": login(client)["challenge"],
                                                         "recoveryCode": old[1]}).status_code == 400
    assert client.post("/api/auth/login/two-step", json={"challenge": login(client)["challenge"],
                                                         "recoveryCode": new[1]}).status_code == 200


def test_turning_it_off_needs_the_password_and_a_code(client, fixed_clock):
    token = signup(client)["token"]
    secret, codes = turn_on_two_step(client, token)
    code = two_step.code_at(secret, STEP + 1)
    assert client.post("/api/me/two-step/disable", json={"code": code}, headers=bearer(token)).status_code == 403
    assert client.post("/api/me/two-step/disable", json={"password": "correct-horse"},
                       headers=bearer(token)).status_code == 422
    assert client.post("/api/me/two-step/disable", json={"password": "correct-horse", "code": "000000"},
                       headers=bearer(token)).status_code == 400
    res = client.post("/api/me/two-step/disable", json={"password": "correct-horse", "recoveryCode": codes[3]},
                      headers=bearer(token))
    assert res.status_code == 200, res.text
    assert res.json()["enabled"] is False
    stored = run(client, db.find_user, "agency@example.com")
    assert not any(k in stored for k in two_step.FIELDS)
    assert "token" in login(client)


def test_social_sign_in_also_asks_for_a_code_and_keeps_where_to_go(client, providers, fixed_clock):
    providers.people["c1"] = {"claims": {"sub": "g-1", "email": "maya@example.com", "email_verified": True}}
    token = sign_in(client, "google", "c1", role="admin")["token"]
    # No password: a sign-in from the last 10 minutes is the proof.
    setup = client.post("/api/me/two-step/setup", json={}, headers=bearer(token))
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"].replace(" ", "")
    client.post("/api/me/two-step/enable", json={"code": two_step.code_at(secret, STEP)}, headers=bearer(token))
    providers.people["c2"] = {"claims": {"sub": "g-1", "email": "maya@example.com", "email_verified": True}}
    data = sign_in(client, "google", "c2", next="/dashboard/radar")
    assert data["twoStepRequired"] is True and "token" not in data
    done = client.post("/api/auth/login/two-step", json={"challenge": data["challenge"],
                                                         "code": two_step.code_at(secret, STEP + 1)}).json()
    assert done["next"] == "/dashboard/radar" and done["user"]["email"] == "maya@example.com"
    assert jwt.decode(done["token"], options={"verify_signature": False})["amr"] == "google+totp"


def test_the_export_never_contains_two_step_secrets(client, fixed_clock):
    token = signup(client)["token"]
    secret, codes = turn_on_two_step(client, token)
    res = client.post("/api/me/export", json={"password": "correct-horse"}, headers=bearer(token))
    assert res.status_code == 200, res.text
    text = res.text
    for field in ("totp_secret", "totp_recovery", "totp_last_step", "totp_pending"):
        assert field not in text
    assert secret not in text and codes[0] not in text
    assert "user_sessions" in res.json()["records"]


# --------------------------------------------------------------------------------------------------------------
# Sign-in methods
# --------------------------------------------------------------------------------------------------------------
def link(client, token, provider, code, password="correct-horse"):
    res = client.post(f"/api/me/sign-in-methods/{provider}/link", json={"password": password}, headers=bearer(token))
    assert res.status_code == 200, res.text
    url = urlparse(res.json()["url"])
    state = parse_qs(url.query)["state"][0]
    back, params = finish(client, provider, state, code)
    assert back.path == "/auth/callback", params
    return client.post("/api/auth/oauth/exchange", json={"code": params["code"]})


def methods(client, token):
    data = client.get("/api/me/sign-in-methods", headers=bearer(token)).json()
    return data, {p["id"]: p for p in data["providers"]}


def test_a_password_account_lists_its_methods(client, providers):
    token = signup(client)["token"]
    data, by_id = methods(client, token)
    assert data["password"] == {"set": True}
    assert set(by_id) == {"google", "apple", "github", "microsoft"}
    assert not any(p["linked"] for p in by_id.values()) and all(p["configured"] for p in by_id.values())


def test_linking_google_from_settings(client, providers):
    data = signup(client)
    token = data["token"]
    providers.people["c1"] = {"claims": {"sub": "g-7", "email": "me.personal@gmail.test", "email_verified": True}}
    res = link(client, token, "google", "c1")
    assert res.status_code == 200, res.text
    assert res.json() == {"ok": True, "linked": "google", "next": "/dashboard/security"}
    assert "autopilot_session" not in res.cookies
    _, by_id = methods(client, token)
    assert by_id["google"]["linked"] is True and by_id["google"]["email"] == "me.personal@gmail.test"
    assert by_id["google"]["canRemove"] is True
    # That Google account now signs in to this account, though its email is different.
    providers.people["c2"] = {"claims": {"sub": "g-7", "email": "me.personal@gmail.test", "email_verified": True}}
    again = sign_in(client, "google", "c2", intent="login")
    assert again["user"]["id"] == data["user"]["id"] and again["newAccount"] is False


def test_linking_needs_the_password(client, providers):
    token = signup(client)["token"]
    for body in ({}, {"password": "wrong-horse"}):
        res = client.post("/api/me/sign-in-methods/google/link", json=body, headers=bearer(token))
        assert res.status_code == 403
    assert client.post("/api/me/sign-in-methods/myspace/link", json={"password": "correct-horse"},
                       headers=bearer(token)).status_code == 404


def test_linking_is_refused_when_unconfigured(client):
    token = signup(client)["token"]
    res = client.post("/api/me/sign-in-methods/google/link", json={"password": "correct-horse"}, headers=bearer(token))
    assert res.status_code == 409 and "isn't set up" in res.json()["detail"]


def test_a_link_returns_to_the_page_that_asked_and_reports_errors_there(client, providers):
    token = signup(client)["token"]
    providers.people["c1"] = {"claims": {"sub": "g-7", "email": "me@gmail.test", "email_verified": True}}
    for asked, lands in (("/dashboard/security/sign-in", "/dashboard/security/sign-in"),
                         ("https://evil.test/x", "/dashboard/security"), ("//evil.test", "/dashboard/security")):
        res = client.post("/api/me/sign-in-methods/google/link", json={"password": "correct-horse", "next": asked},
                          headers=bearer(token))
        state = parse_qs(urlparse(res.json()["url"]).query)["state"][0]
        back, params = finish(client, "google", state, "c1", error="access_denied")
        assert back.path == lands and params == {"link_error": "denied"}


def test_a_link_only_finishes_in_the_browser_that_started_it(client, providers):
    token = signup(client)["token"]
    providers.people["c1"] = {"claims": {"sub": "g-7", "email": "me@gmail.test", "email_verified": True}}
    res = client.post("/api/me/sign-in-methods/google/link", json={"password": "correct-horse"}, headers=bearer(token))
    state = parse_qs(urlparse(res.json()["url"]).query)["state"][0]
    _, params = finish(client, "google", state, "c1")
    client.cookies.clear()
    stolen = client.post("/api/auth/oauth/exchange", json={"code": params["code"]})
    assert stolen.status_code == 400
    assert run(client, db.find_identity, "google", "g-7") is None


def test_an_identity_of_another_account_is_not_linked(client, providers):
    providers.people["c1"] = {"claims": {"sub": "g-1", "email": "maya@example.com", "email_verified": True}}
    sign_in(client, "google", "c1", role="admin")
    token = signup(client, email="other@example.com")["token"]
    providers.people["c2"] = {"claims": {"sub": "g-1", "email": "maya@example.com", "email_verified": True}}
    res = link(client, token, "google", "c2")
    assert res.status_code == 409 and "another AutoGig account" in res.json()["detail"]
    assert run(client, db.find_identity, "google", "g-1")["email"] == "maya@example.com"


def test_a_provider_account_whose_email_belongs_to_another_account_is_not_linked(client, providers):
    signup(client, email="maya@example.com")
    token = signup(client, email="other@example.com")["token"]
    providers.people["c1"] = {"claims": {"sub": "g-5", "email": "maya@example.com", "email_verified": True}}
    res = link(client, token, "google", "c1")
    assert res.status_code == 409 and "belongs to another AutoGig account" in res.json()["detail"]


def test_one_account_per_provider(client, providers):
    token = signup(client)["token"]
    providers.people["c1"] = {"claims": {"sub": "g-7", "email": "a@gmail.test", "email_verified": True}}
    assert link(client, token, "google", "c1").status_code == 200
    res = client.post("/api/me/sign-in-methods/google/link", json={"password": "correct-horse"}, headers=bearer(token))
    assert res.status_code == 409 and "already linked" in res.json()["detail"]


def test_proving_an_unverified_address_removes_what_the_registrant_set_up(client, providers, fixed_clock):
    # Someone registers another person's address (never proven), links their own GitHub and turns on two-step.
    data = signup(client, email="victim@example.com")
    assert data["user"]["emailVerified"] is False
    token = data["token"]
    providers.people["gh"] = {"user": {"id": 77, "login": "intruder", "name": "Intruder"},
                              "emails": [{"email": "intruder@example.net", "primary": True, "verified": True}]}
    assert link(client, token, "github", "gh").status_code == 200
    turn_on_two_step(client, token)
    # The owner of the address signs in with Google, which vouches for it.
    providers.people["g"] = {"claims": {"sub": "g-owner", "email": "victim@example.com", "email_verified": True}}
    owner = sign_in(client, "google", "g", intent="login")
    assert "token" in owner and owner["user"]["id"] == data["user"]["id"]
    stored = run(client, db.find_user, "victim@example.com")
    assert not stored.get("password_hash") and not any(k in stored for k in two_step.FIELDS)
    assert run(client, db.find_identity, "github", "77") is None
    assert [i["provider"] for i in run(client, db.list_identities, "victim@example.com")] == ["google"]
    assert client.get("/api/notifications", headers=bearer(token)).status_code == 401


def test_the_last_way_to_sign_in_cannot_be_removed(client, providers):
    providers.people["c1"] = {"claims": {"sub": "g-1", "email": "maya@example.com", "email_verified": True}}
    token = sign_in(client, "google", "c1", role="admin")["token"]
    data, by_id = methods(client, token)
    assert data["password"] == {"set": False} and by_id["google"]["canRemove"] is False
    res = client.delete("/api/me/sign-in-methods/google", headers=bearer(token))
    assert res.status_code == 409 and "only way to sign in" in res.json()["detail"]
    # With a password set, Google can go, and it doesn't link itself back through the matching email.
    assert client.post("/api/auth/change-password", json={"newPassword": "correct-horse"},
                       headers=bearer(token)).status_code == 200
    token = login(client, email="maya@example.com")["token"]
    res = client.delete("/api/me/sign-in-methods/google", headers=bearer(token))
    assert res.status_code == 200, res.text
    assert {p["id"]: p for p in res.json()["providers"]}["google"]["linked"] is False
    providers.people["c2"] = {"claims": {"sub": "g-1", "email": "maya@example.com", "email_verified": True}}
    from test_auth_oauth import start
    _, q = start(client, "google", intent="login")
    back, params = finish(client, "google", q["state"], "c2")
    assert back.path == "/login" and params == {"oauth_error": "unlinked"}
    # Linking it again from Settings lifts that.
    providers.people["c3"] = {"claims": {"sub": "g-1", "email": "maya@example.com", "email_verified": True}}
    assert link(client, token, "google", "c3").status_code == 200
    providers.people["c4"] = {"claims": {"sub": "g-1", "email": "maya@example.com", "email_verified": True}}
    assert sign_in(client, "google", "c4", intent="login")["user"]["email"] == "maya@example.com"
    assert client.delete("/api/me/sign-in-methods/github", headers=bearer(token)).status_code == 404


def test_an_account_without_password_must_have_signed_in_recently(client, providers):
    providers.people["c1"] = {"claims": {"sub": "g-1", "email": "maya@example.com", "email_verified": True}}
    user = sign_in(client, "google", "c1", role="admin")["user"]
    old = auth.create_access_token(user, method="google", auth_time=int(time.time()) - 3600)
    for path in ("/api/me/sign-in-methods/github/link", "/api/me/two-step/setup"):
        res = client.post(path, json={}, headers=bearer(old))
        assert res.status_code == 403 and "last 10 minutes" in res.json()["detail"]
    # Signing out of other sessions re-issues the token but keeps the old sign-in time.
    fresh = client.post("/api/me/sessions/sign-out-others", headers=bearer(old)).json()["token"]
    assert client.post("/api/me/two-step/setup", json={}, headers=bearer(fresh)).status_code == 403


# --------------------------------------------------------------------------------------------------------------
# Preferences
# --------------------------------------------------------------------------------------------------------------
def test_preferences_default_and_change(client):
    token = signup(client)["token"]
    data = client.get("/api/me/preferences", headers=bearer(token)).json()
    assert data["timeZone"] == "UTC" and data["currency"] == "USD" and data["settlementCurrency"] == "USD"
    assert {"code": "BDT", "name": "Bangladeshi taka"} in data["currencies"]
    res = client.patch("/api/me/preferences", json={"timeZone": "Asia/Dhaka", "currency": "bdt"}, headers=bearer(token))
    assert res.status_code == 200, res.text
    assert res.json()["timeZone"] == "Asia/Dhaka" and res.json()["currency"] == "BDT"
    assert client.get("/api/auth/me", headers=bearer(token)).json()["user"]["preferences"] == {
        "timeZone": "Asia/Dhaka", "currency": "BDT"}
    res = client.patch("/api/me/preferences", json={"currency": "EUR"}, headers=bearer(token))
    assert res.json()["timeZone"] == "Asia/Dhaka" and res.json()["currency"] == "EUR"


@pytest.mark.parametrize("body", [{}, {"timeZone": "Mars/Olympus"}, {"timeZone": "../../etc/passwd"},
                                  {"timeZone": ""}, {"currency": "XYZ"}, {"currency": "usd1"}])
def test_bad_preferences_are_refused(client, body):
    token = signup(client)["token"]
    assert client.patch("/api/me/preferences", json=body, headers=bearer(token)).status_code == 422


def test_a_new_fleet_starts_in_the_chosen_time_zone(client):
    token = signup(client)["token"]
    client.patch("/api/me/preferences", json={"timeZone": "America/New_York"}, headers=bearer(token))
    res = client.get("/api/fleet", headers=bearer(token))
    assert res.status_code == 200, res.text
    assert res.json()["fleet"]["guardrails"]["timezone"] == "America/New_York"
