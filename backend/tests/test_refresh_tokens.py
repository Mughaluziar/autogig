"""Refresh tokens for the native mobile app (app/refresh.py): issue, rotation, reuse, lost responses, expiry,
every revocation, and that the web login is unchanged. Runs in memory and MongoDB modes."""
import asyncio
import logging
from datetime import timedelta

import pytest

from app import db, refresh, security
from app.account_settings import two_step
from app.config import get_settings
from conftest import bearer, run, signup
from test_account_settings import STEP, fixed_clock, turn_on_two_step  # noqa: F401  (fixture)

NATIVE = {"X-Session-Mode": "native"}
PW = "correct-horse"
EMAIL = "agency@example.com"


def native_login(client, email=EMAIL, password=PW, **headers):
    res = client.post("/api/auth/login", json={"email": email, "password": password}, headers={**NATIVE, **headers})
    assert res.status_code == 200, res.text
    return res.json()


def do_refresh(client, token):
    return client.post("/api/auth/refresh", json={"refreshToken": token})


def me(client, access):
    return client.get("/api/auth/me", headers=bearer(access)).status_code


@pytest.fixture
def clock(monkeypatch):
    """Moves the refresh store's clock. clock.advance(seconds=...)."""
    class Clock:
        offset = timedelta(0)

        def advance(self, **kw):
            self.offset += timedelta(**kw)

    c = Clock()
    real = refresh._now
    monkeypatch.setattr(refresh, "_now", lambda: real() + c.offset)
    return c


def family_of(client, token):
    row = run(client, refresh._token, refresh.digest(token))
    return run(client, refresh._family, row["family"]) if row else None


# --------------------------------------------------------------------------------------------------------------
# Issuing
# --------------------------------------------------------------------------------------------------------------
def test_native_login_returns_a_refresh_token_and_keeps_the_60_minute_access_token(client):
    signup(client)
    body = native_login(client)
    assert body["refreshToken"].startswith("rt1_") and len(body["refreshToken"]) > 60
    assert body["refreshExpiresIn"] == 30 * 24 * 3600 and body["refreshAbsoluteExpiresAt"].endswith("Z")
    import jwt
    claims = jwt.decode(body["token"], options={"verify_signature": False})
    assert claims["exp"] - claims["iat"] == get_settings().access_token_expire_minutes * 60 == 3600
    assert me(client, body["token"]) == 200


def test_web_logins_are_unchanged(client):
    signup(client)
    plain = client.post("/api/auth/login", json={"email": EMAIL, "password": PW}).json()
    assert set(plain) == {"ok", "token", "user"}
    cookie = client.post("/api/auth/login", json={"email": EMAIL, "password": PW},
                         headers={"X-Session-Mode": "cookie", "Origin": "http://localhost:3000"})
    assert cookie.status_code == 200 and "token" not in cookie.json() and "refreshToken" not in cookie.json()
    assert set(cookie.json()) == {"ok", "user"} and "autopilot_session" in cookie.cookies
    assert "refreshToken" not in cookie.text
    import jwt
    assert "rf" not in jwt.decode(plain["token"], options={"verify_signature": False})
    assert run(client, refresh._families_of, plain["user"]["id"]) == []


def test_cookie_header_wins_over_nothing_else_native_needs_the_exact_header(client):
    signup(client)
    for value in ("Native", "NATIVE ", "mobile", "app"):
        res = client.post("/api/auth/login", json={"email": EMAIL, "password": PW}, headers={"X-Session-Mode": value})
        assert ("refreshToken" in res.json()) == (value.strip().lower() == "native")


def test_only_a_hash_is_stored(client):
    signup(client)
    token = native_login(client)["refreshToken"]
    assert run(client, refresh._token, token) is None                      # the plaintext is not a key
    row = run(client, refresh._token, refresh.digest(token))
    assert row and len(refresh.digest(token)) == 64
    assert token not in repr(row) and token not in repr(run(client, refresh._family, row["family"]))


def test_two_step_must_finish_before_a_refresh_token_exists(client, fixed_clock):
    token = signup(client)["token"]
    secret, _ = turn_on_two_step(client, token)
    first = native_login(client)
    assert first["twoStepRequired"] is True and "refreshToken" not in first and "token" not in first
    assert not run(client, refresh._families_of, run(client, db.find_user, EMAIL)["id"])
    done = client.post("/api/auth/login/two-step", headers=NATIVE,
                       json={"challenge": first["challenge"], "code": two_step.code_at(secret, STEP + 1)})
    assert done.status_code == 200, done.text
    rt = done.json()["refreshToken"]
    assert family_of(client, rt)["mfa"] is True
    assert do_refresh(client, rt).status_code == 200


def test_a_two_step_challenge_without_the_native_header_gets_no_refresh_token(client, fixed_clock):
    token = signup(client)["token"]
    secret, _ = turn_on_two_step(client, token)
    challenge = native_login(client)["challenge"]
    done = client.post("/api/auth/login/two-step", json={"challenge": challenge, "code": two_step.code_at(secret, STEP + 1)})
    assert done.status_code == 200 and "refreshToken" not in done.json()


# --------------------------------------------------------------------------------------------------------------
# Rotation, reuse, lost responses
# --------------------------------------------------------------------------------------------------------------
def test_each_refresh_rotates_and_returns_the_session_shape(client):
    signup(client)
    first = native_login(client)
    res = do_refresh(client, first["refreshToken"])
    assert res.status_code == 200, res.text
    second = res.json()
    assert res.headers["cache-control"] == "no-store"
    assert second["refreshToken"] != first["refreshToken"] and second["token"] != first["token"]
    assert set(second) >= {"ok", "token", "user", "refreshToken", "refreshExpiresIn", "refreshAbsoluteExpiresAt"}
    assert second["user"]["email"] == EMAIL and me(client, second["token"]) == 200
    import jwt
    a = jwt.decode(first["token"], options={"verify_signature": False})
    b = jwt.decode(second["token"], options={"verify_signature": False})
    assert (a["rf"], a["amr"], a["auth_time"]) == (b["rf"], b["amr"], b["auth_time"]) and a["jti"] != b["jti"]
    third = do_refresh(client, second["refreshToken"])
    assert third.status_code == 200


def test_a_used_token_after_the_retry_window_revokes_the_whole_family(client, clock):
    signup(client)
    first = native_login(client)
    second = do_refresh(client, first["refreshToken"]).json()
    clock.advance(seconds=refresh.RETRY_GRACE_SECONDS + 5)
    stolen = do_refresh(client, first["refreshToken"])                     # the old token comes back
    assert stolen.status_code == 401 and stolen.headers["www-authenticate"] == "Bearer"
    assert do_refresh(client, second["refreshToken"]).status_code == 401   # the newest one died with the family
    assert me(client, second["token"]) == 401                              # and so did its access token
    assert family_of(client, first["refreshToken"])["reason"] == "token_reuse"


def test_a_lost_response_can_be_retried_inside_the_window_without_counting_as_theft(client, clock):
    signup(client)
    first = native_login(client)
    lost = do_refresh(client, first["refreshToken"])                       # the app never received this answer
    assert lost.status_code == 200
    clock.advance(seconds=3)
    retry = do_refresh(client, first["refreshToken"])                      # so it sends the same token again
    assert retry.status_code == 200, retry.text
    fresh = retry.json()["refreshToken"]
    assert fresh != lost.json()["refreshToken"]
    assert family_of(client, first["refreshToken"])["revoked_at"] is None
    # Exactly one token of the family can still be used: the newest. The one from the lost answer is retired.
    assert do_refresh(client, fresh).status_code == 200


def test_the_retry_window_ends(client, clock):
    signup(client)
    first = native_login(client)
    assert do_refresh(client, first["refreshToken"]).status_code == 200
    clock.advance(seconds=refresh.RETRY_GRACE_SECONDS - 1)
    assert do_refresh(client, first["refreshToken"]).status_code == 200    # still inside
    clock.advance(seconds=2)
    assert do_refresh(client, first["refreshToken"]).status_code == 401    # outside: theft
    assert family_of(client, first["refreshToken"])["revoked_at"] is not None


def test_two_refreshes_at_once_never_count_as_theft_and_leave_one_usable_token(client):
    signup(client)
    first = native_login(client)

    async def both():
        return await asyncio.gather(refresh.rotate(first["refreshToken"]), refresh.rotate(first["refreshToken"]),
                                    refresh.rotate(first["refreshToken"]), return_exceptions=True)

    results = run(client, both)
    assert all(not isinstance(r, Exception) for r in results), results
    tokens = [r[2] for r in results]
    assert len(set(tokens)) == 3
    family = family_of(client, first["refreshToken"])
    assert family["revoked_at"] is None
    live = [t for t in tokens if (run(client, refresh._token, refresh.digest(t)) or {}).get("used_at") is None]
    assert len(live) == 1                                                  # one winner, the rest retired
    assert do_refresh(client, live[0]).status_code == 200


def test_malformed_unknown_and_access_tokens_all_answer_the_same_401(client):
    signup(client)
    body = native_login(client)
    for bad in ("", "x", "rt1_" + "a" * 60, body["token"], "rt1_" + "b" * 500):
        res = do_refresh(client, bad)
        assert res.status_code in (401, 422), (bad[:10], res.status_code)
        if res.status_code == 401:
            assert res.json() == {"detail": "Session expired — please sign in again."}
    assert client.post("/api/auth/refresh", json={}).status_code == 422


# --------------------------------------------------------------------------------------------------------------
# Expiry
# --------------------------------------------------------------------------------------------------------------
def test_a_token_unused_for_30_days_expires(client, clock):
    signup(client)
    first = native_login(client)
    clock.advance(days=30, seconds=5)
    assert do_refresh(client, first["refreshToken"]).status_code == 401


def test_a_token_used_before_30_days_keeps_the_sign_in_alive_up_to_90_days(client, clock):
    signup(client)
    token = native_login(client)["refreshToken"]
    for _ in range(3):                                                     # day 29, 58, 87
        clock.advance(days=29)
        res = do_refresh(client, token)
        assert res.status_code == 200, res.text
        token = res.json()["refreshToken"]
    clock.advance(days=4)                                                  # day 91: past the 90-day maximum
    assert do_refresh(client, token).status_code == 401


def test_the_last_token_never_outlives_the_family(client, clock):
    signup(client)
    token = native_login(client)["refreshToken"]
    clock.advance(days=29); token = do_refresh(client, token).json()["refreshToken"]
    clock.advance(days=29); token = do_refresh(client, token).json()["refreshToken"]
    clock.advance(days=29); token = do_refresh(client, token).json()["refreshToken"]       # day 87
    row = run(client, refresh._token, refresh.digest(token))
    family = run(client, refresh._family, row["family"])
    assert refresh._aware(row["expires_at"]) == refresh._aware(family["abs_expires_at"])   # 87 + 30 > 90, so capped


# --------------------------------------------------------------------------------------------------------------
# Revocation
# --------------------------------------------------------------------------------------------------------------
def dead(client, body):
    return do_refresh(client, body["refreshToken"]).status_code == 401


def test_logout_revokes_the_refresh_token(client):
    signup(client)
    body = native_login(client)
    assert client.post("/api/auth/logout", headers=bearer(body["token"])).status_code == 200
    assert dead(client, body) and me(client, body["token"]) == 401


def test_logout_with_only_the_refresh_token_works_after_the_access_token_expired(client):
    signup(client)
    body = native_login(client)
    assert client.post("/api/auth/logout", json={"refreshToken": body["refreshToken"]}).status_code == 200
    assert dead(client, body)


def test_logout_without_a_body_still_works_for_the_web(client):
    signup(client)
    token = client.post("/api/auth/login", json={"email": EMAIL, "password": PW}).json()["token"]
    assert client.post("/api/auth/logout", headers=bearer(token)).status_code == 200
    assert me(client, token) == 401


def test_password_change_revokes_every_sign_in(client):
    signup(client)
    a, b = native_login(client), native_login(client)
    res = client.post("/api/auth/change-password", headers=bearer(a["token"]),
                      json={"currentPassword": PW, "newPassword": "a-new-password-1"})
    assert res.status_code == 200, res.text
    assert dead(client, a) and dead(client, b)
    assert family_of(client, a["refreshToken"])["reason"] == "password_changed"
    assert "refreshToken" in native_login(client, password="a-new-password-1")


def test_password_reset_revokes_every_sign_in(client):
    signup(client)
    body = native_login(client)
    link = client.post("/api/auth/forgot-password", json={"email": EMAIL}).json()["devResetLink"]
    res = client.post("/api/auth/reset-password", json={"token": link.split("token=")[1], "password": "brand-new-pass"})
    assert res.status_code == 200
    assert dead(client, body)
    assert family_of(client, body["refreshToken"])["reason"] == "password_reset"


def test_turning_two_step_on_revokes_and_the_next_sign_in_needs_the_code(client, fixed_clock):
    token = signup(client)["token"]
    body = native_login(client)
    turn_on_two_step(client, token)
    assert dead(client, body)
    assert family_of(client, body["refreshToken"])["reason"] == "two_step_changed"
    assert native_login(client)["twoStepRequired"] is True


def test_turning_two_step_off_and_new_recovery_codes_revoke(client, fixed_clock):
    token = signup(client)["token"]
    secret, codes = turn_on_two_step(client, token)

    def second_step(recovery_code):
        return client.post("/api/auth/login/two-step", headers=NATIVE,
                           json={"challenge": native_login(client)["challenge"], "recoveryCode": recovery_code}).json()

    first = second_step(codes[0])
    res = client.post("/api/me/two-step/recovery-codes", headers=bearer(first["token"]),
                      json={"code": two_step.code_at(secret, STEP + 1)})
    assert res.status_code == 200, res.text
    assert dead(client, first)
    new_codes = res.json()["recoveryCodes"]
    second = second_step(new_codes[0])
    off = client.post("/api/me/two-step/disable", headers=bearer(second["token"]),
                      json={"password": PW, "recoveryCode": new_codes[1]})
    assert off.status_code == 200, off.text
    assert dead(client, second)


def test_a_family_without_the_second_step_is_refused_once_two_step_is_on(client):
    """Defence in depth: even if two-step were switched on without revoking (e.g. directly in the database)."""
    signup(client)
    body = native_login(client)
    run(client, db.update_user, EMAIL, {"totp_secret": "f1:x"})
    assert two_step.enabled(run(client, db.find_user, EMAIL))
    assert dead(client, body)
    assert family_of(client, body["refreshToken"])["reason"] == "two_step_required"


def test_scheduled_deletion_revokes(client):
    signup(client)
    body = native_login(client)
    res = client.post("/api/me/deletion", headers=bearer(body["token"]), json={"password": PW, "confirm": "DELETE MY ACCOUNT"})
    assert res.status_code == 200, res.text
    assert dead(client, body)
    assert family_of(client, body["refreshToken"])["reason"] == "deletion_scheduled"


def test_a_deletion_scheduled_behind_the_apps_back_is_caught_on_refresh(client):
    signup(client)
    body = native_login(client)
    run(client, db.update_user, EMAIL, {"deletion_scheduled_for": "2099-01-01T00:00:00Z"})
    assert dead(client, body)


def test_the_deleted_account_cannot_refresh(client):
    signup(client)
    body = native_login(client)
    doc = run(client, db.find_user, EMAIL)
    run(client, __import__("app.datarights", fromlist=["x"]).execute_deletion, doc)
    assert dead(client, body)
    assert run(client, refresh._families_of, doc["id"]) == []              # its records went with it


def test_a_suspended_account_cannot_refresh(client):
    signup(client)
    for flag in ({"suspended": True}, {"status": "suspended"}):
        body = native_login(client)
        run(client, db.update_user, EMAIL, flag)
        assert dead(client, body)
        assert family_of(client, body["refreshToken"])["reason"] == "suspended"
        run(client, db.update_user, EMAIL, {"suspended": False, "status": "active"})


def test_the_role_is_read_again_on_every_refresh(client):
    signup(client)
    body = native_login(client)
    run(client, db.update_user, EMAIL, {"role": "freelancer"})
    import jwt
    res = do_refresh(client, body["refreshToken"])
    assert res.status_code == 200
    assert jwt.decode(res.json()["token"], options={"verify_signature": False})["role"] == "freelancer"
    assert res.json()["user"]["role"] == "freelancer"
    run(client, db.update_user, EMAIL, {"role": "client"})                   # a retired role
    assert do_refresh(client, res.json()["refreshToken"]).status_code == 401


def test_sign_out_other_sessions_keeps_this_native_sign_in_only(client):
    signup(client)
    mine, other = native_login(client), native_login(client)
    res = client.post("/api/me/sessions/sign-out-others", headers=bearer(mine["token"]))
    assert res.status_code == 200, res.text
    assert dead(client, other)
    kept = do_refresh(client, mine["refreshToken"])
    assert kept.status_code == 200, kept.text
    assert me(client, kept.json()["token"]) == 200


def test_email_change_revokes(client):
    signup(client)
    body = native_login(client)
    run(client, db.update_user, EMAIL, {"session_version": 5})               # what an email change does to the account
    assert dead(client, body)
    assert family_of(client, body["refreshToken"])["reason"] == "credentials_changed"


# --------------------------------------------------------------------------------------------------------------
# The sessions list
# --------------------------------------------------------------------------------------------------------------
def test_each_device_is_listed_once_and_can_be_ended(client):
    signup(client)
    phone = native_login(client, **{"X-Device-Name": "Zubaid's  iPhone"})
    tablet = native_login(client, **{"User-Agent": "Mozilla/5.0 (iPad; CPU OS 18_1) Version/18.1 Safari/605.1"})
    web = client.post("/api/auth/login", json={"email": EMAIL, "password": PW}).json()["token"]
    for token in (phone["token"], tablet["token"], web):
        assert me(client, token) == 200                                      # records each access session
    rows = client.get("/api/me/sessions", headers=bearer(phone["token"])).json()["sessions"]
    mobile = [r for r in rows if r.get("kind") == "mobile"]
    assert len(mobile) == 2 and len(rows) == 3                               # two devices once each, plus the web session
    assert rows[0]["current"] and rows[0]["device"] == "Zubaid's iPhone"
    assert {r["device"] for r in mobile} == {"Zubaid's iPhone", "Safari on iPad"}
    assert all(r["expiresAt"] and r["signedInAt"] and r["lastSeenAt"] for r in mobile)
    assert "refreshToken" not in repr(rows) and phone["refreshToken"] not in repr(rows)
    tablet_row = next(r for r in mobile if not r["current"])
    own = next(r for r in mobile if r["current"])
    assert client.delete(f"/api/me/sessions/{own['id']}", headers=bearer(phone["token"])).status_code == 409
    ended = client.delete(f"/api/me/sessions/{tablet_row['id']}", headers=bearer(phone["token"]))
    assert ended.status_code == 200, ended.text
    assert dead(client, tablet) and me(client, tablet["token"]) == 401
    assert len([r for r in ended.json()["sessions"] if r.get("kind") == "mobile"]) == 1
    assert client.delete(f"/api/me/sessions/{tablet_row['id']}", headers=bearer(phone["token"])).status_code == 404
    assert do_refresh(client, phone["refreshToken"]).status_code == 200


def test_the_web_sessions_list_has_no_mobile_rows_for_a_web_only_account(client):
    signup(client)
    token = client.post("/api/auth/login", json={"email": EMAIL, "password": PW}).json()["token"]
    rows = client.get("/api/me/sessions", headers=bearer(token)).json()["sessions"]
    assert rows and all("kind" not in r for r in rows)


def test_the_oldest_device_is_ended_past_the_limit(client):
    signup(client)
    first = native_login(client)
    for _ in range(refresh.MAX_FAMILIES):
        native_login(client)
    assert dead(client, first)
    assert len([f for f in run(client, refresh._families_of, run(client, db.find_user, EMAIL)["id"])
                if f.get("revoked_at") is None]) == refresh.MAX_FAMILIES


# --------------------------------------------------------------------------------------------------------------
# Rate limit, logging, expiry of records
# --------------------------------------------------------------------------------------------------------------
def test_the_refresh_route_is_rate_limited(client):
    signup(client)
    codes = [do_refresh(client, "rt1_" + "z" * 60).status_code for _ in range(25)]
    budget = security._AUTH_RATE_MAX - 1                                      # the signup above used one of the 20
    assert codes[:budget] == [401] * budget and codes[budget:] == [429] * (25 - budget)


def test_tokens_are_never_logged(client, caplog, clock):
    caplog.set_level(logging.DEBUG)
    signup(client)
    first = native_login(client)
    second = do_refresh(client, first["refreshToken"]).json()
    clock.advance(seconds=60)
    do_refresh(client, first["refreshToken"])                               # reuse: logs a warning
    seen = caplog.text
    for token in (first["refreshToken"], second["refreshToken"], first["token"], second["token"]):
        assert token not in seen
    assert "retired refresh token was presented again" in seen            # the warning is there, without the token


@pytest.mark.skipif(not __import__("os").environ.get("TEST_MONGODB_URI"), reason="TTL indexes exist only in MongoDB mode")
def test_expired_records_are_removed_by_ttl_indexes(client):
    run(client, refresh.ensure_indexes)
    d = db._get_db()
    for name in ("refresh_families", "refresh_tokens"):
        info = run(client, d[name].index_information)
        ttl = [v for v in info.values() if v["key"] == [("purge_at", 1)]]
        assert ttl and ttl[0]["expireAfterSeconds"] == 0, (name, info)
    info = run(client, d.refresh_tokens.index_information)
    assert any(v["key"] == [("family", 1)] for v in info.values())


def test_records_carry_a_purge_time_after_the_last_possible_use(client):
    signup(client)
    token = native_login(client)["refreshToken"]
    row = run(client, refresh._token, refresh.digest(token))
    family = run(client, refresh._family, row["family"])
    assert refresh._aware(family["purge_at"]) > refresh._aware(family["abs_expires_at"])
    assert refresh._aware(row["purge_at"]) > refresh._aware(row["expires_at"])
