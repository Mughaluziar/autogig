"""current_user reads the revocation list and the account together (one database round trip of waiting, not two),
and still refuses exactly what it refused before."""
import asyncio

from app import db, session as sessions
from conftest import bearer, signup


def test_revocation_and_account_are_read_together(client, monkeypatch):
    headers = bearer(signup(client)["token"])
    started = []
    real_find, real_revoked = db.find_user, sessions.is_revoked

    async def find_user(email):
        started.append("account")
        await asyncio.sleep(0.01)
        return await real_find(email)

    async def is_revoked(jti):
        started.append("revoked")
        await asyncio.sleep(0.01)
        started.append("revoked-done")
        return await real_revoked(jti)

    monkeypatch.setattr(db, "find_user", find_user)
    monkeypatch.setattr(sessions, "is_revoked", is_revoked)
    assert client.get("/api/fleet/runs", headers=headers).status_code == 200
    assert started.index("account") < started.index("revoked-done")


def test_a_revoked_session_is_still_refused(client, monkeypatch):
    headers = bearer(signup(client)["token"])

    async def revoked(jti):
        return True

    monkeypatch.setattr(sessions, "is_revoked", revoked)
    response = client.get("/api/fleet/runs", headers=headers)
    assert response.status_code == 401 and "Session ended" in response.json()["detail"]


def test_an_unreadable_account_is_still_a_503(client, monkeypatch):
    headers = bearer(signup(client)["token"])

    async def broken(email):
        raise RuntimeError("database down")

    monkeypatch.setattr(db, "find_user", broken)
    assert client.get("/api/fleet/runs", headers=headers).status_code == 503
