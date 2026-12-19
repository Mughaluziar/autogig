"""A session token issued by an instance whose clock is a little ahead (or read after this clock stepped back) is
accepted; PyJWT would otherwise refuse it as "not yet valid (iat)" and sign the person out at random."""
import time

import jwt

from app import auth
from app.config import get_settings
from conftest import bearer, signup


def test_a_token_from_a_clock_a_few_seconds_ahead_is_accepted(client, monkeypatch):
    user = signup(client, email="clock@example.com")["user"]
    real = time.time
    monkeypatch.setattr(auth.time, "time", lambda: real() + 5)   # the issuing instance runs 5 s ahead
    token = auth.create_access_token({"id": user["id"], "email": user["email"], "role": user["role"]})
    monkeypatch.setattr(auth.time, "time", real)
    me = client.get("/api/auth/me", headers=bearer(token))
    assert me.status_code == 200, me.text


def test_leeway_is_small():
    assert 0 < auth.CLOCK_LEEWAY_SECONDS <= 60
    far = jwt.encode({"sub": "x", "iat": int(time.time()) + 600, "exp": int(time.time()) + 900},
                     get_settings().secret_key, algorithm="HS256")
    try:
        jwt.decode(far, get_settings().secret_key, algorithms=["HS256"], leeway=auth.CLOCK_LEEWAY_SECONDS)
        raise AssertionError("a token issued 10 minutes ahead must still be refused")
    except jwt.ImmatureSignatureError:
        pass
