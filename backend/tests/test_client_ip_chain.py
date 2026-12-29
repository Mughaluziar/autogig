"""Which address is the caller's (app/clientip.py), found behind Render's internal load balancer and Cloudflare.

Production showed the sessions list stuck on addresses like 10.196.165.x: with TRUSTED_PROXY_HOPS=1 the last
X-Forwarded-For entry was Render's own. Infrastructure entries are now skipped, the first public entry after them is the
caller, and nothing a caller sends can change that."""
import json
import logging

import pytest
from starlette.requests import Request

from app import clientip, security
from app.config import get_settings
from conftest import bearer, signup

CLIENT = "93.184.216.34"
CLIENT6 = "2a00:1450:4001:abcd::7"
CF = "104.16.9.9"                       # inside Cloudflare's 104.16.0.0/13
CF6 = "2606:4700:10::1"
INTERNAL = "10.196.165.4"
FORGED = ["6.6.6.6", "7.7.7.7", "10.0.0.1", "104.16.1.1", "fd00::1", "8.8.8.8"]


def req(xff=None, peer=INTERNAL, extra=()):
    headers = [(b"x-forwarded-for", xff.encode())] if xff is not None else []
    headers += [(k.encode(), v.encode()) for k, v in extra]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers, "client": (peer, 1234)})


@pytest.fixture
def hops(monkeypatch):
    def set_hops(n):
        monkeypatch.setattr(get_settings(), "trusted_proxy_hops", n)
    set_hops(1)
    return set_hops


@pytest.mark.parametrize("chain", [
    f"{CLIENT}, {INTERNAL}",                       # the client, then Render's load balancer
    f"{CLIENT}, {CF}, {INTERNAL}",                 # ... with a Cloudflare edge in between
    f"{CLIENT}, {CF6}, {CF}, {INTERNAL}",
    f"{CLIENT}",                                   # the shape the old setting assumed
    f"{CLIENT}, 10.1.1.1, 100.64.0.5, {CF}",       # more internal hops, shared address space, a Cloudflare edge last
])
def test_the_first_public_entry_after_our_own_infrastructure_is_the_caller(hops, chain):
    assert security.client_ip(req(chain)) == CLIENT
    for forged in FORGED:                          # whatever the caller put in front changes nothing
        assert security.client_ip(req(f"{forged}, {chain}")) == CLIENT
    assert security.client_ip(req(", ".join(FORGED) + ", " + chain)) == CLIENT


def test_an_ipv6_caller_and_ports_and_mapped_addresses(hops):
    assert security.client_ip(req(f"{CLIENT6}, {CF6}, {INTERNAL}")) == CLIENT6
    assert security.client_ip(req(f"[{CLIENT6}]:5000, {INTERNAL}")) == CLIENT6
    assert security.client_ip(req(f"{CLIENT}:5000, {INTERNAL}")) == CLIENT
    assert security.client_ip(req(f"::ffff:{CLIENT}, {INTERNAL}")) == CLIENT


def test_an_entry_we_cannot_read_in_the_trusted_part_is_never_guessed(hops):
    assert security.client_ip(req(f"{CLIENT}, not-an-address")) == INTERNAL       # falls back to the socket peer
    assert security.client_ip(req(f"{CLIENT}, {INTERNAL}, unknown")) == INTERNAL


def test_only_internal_entries_fall_back_to_the_peer(hops):
    assert security.client_ip(req(f"10.1.1.1, {CF}, {INTERNAL}")) == INTERNAL
    assert security.client_ip(req(None)) == INTERNAL


def test_a_second_public_proxy_is_counted_by_the_setting(hops):
    hops(2)                                                                       # e.g. a public proxy, then Render
    assert security.client_ip(req(f"6.6.6.6, {CLIENT}, 76.76.21.21, {INTERNAL}")) == CLIENT
    assert security.client_ip(req(f"{CLIENT}, {INTERNAL}")) == INTERNAL           # chain shorter than promised: peer
    hops(0)
    assert security.client_ip(req(f"{CLIENT}, {INTERNAL}")) == INTERNAL           # 0 = header ignored


def test_other_headers_never_change_the_address(hops):
    extra = [("cf-connecting-ip", "6.6.6.6"), ("true-client-ip", "7.7.7.7"), ("x-real-ip", "8.8.8.8"),
             ("x-edge-ip", "9.9.9.9"), ("forwarded", "for=5.5.5.5"), ("x-client-ip", "4.4.4.4")]
    assert security.client_ip(req(f"{CLIENT}, {INTERNAL}", extra=extra)) == CLIENT


def test_the_hint_is_a_location_only_for_a_public_address():
    assert clientip.hint(CLIENT) == "93.184.216.x" and clientip.hint(CLIENT6) == "2a00:1450:4001::/48"
    for blank in ("", "garbage", INTERNAL, "127.0.0.1", "::1", "fd00::1", "169.254.1.1", CF, CF6, "100.64.0.1"):
        assert clientip.hint(blank) == "", blank
    assert clientip.display_hint("10.196.165.x") == "" and clientip.display_hint("fd00::/48") == ""
    assert clientip.display_hint("93.184.216.x") == "93.184.216.x"
    assert clientip.display_hint("2a00:1450:4001::/48") == "2a00:1450:4001::/48" and clientip.display_hint("junk") == ""


# ---- through the API ------------------------------------------------------------------------------------------------
def native_login(client, xff=None, device="Pixel"):
    headers = {"X-Session-Mode": "native", "X-Device-Name": device}
    if xff is not None:
        headers["X-Forwarded-For"] = xff
    res = client.post("/api/auth/login", json={"email": "agency@example.com", "password": "correct-horse"}, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def mobile_rows(client, token):
    res = client.get("/api/me/sessions", headers=bearer(token))
    assert res.status_code == 200, res.text
    return {r["device"]: r for r in res.json()["sessions"] if r["kind"] == "mobile"}


def test_the_sessions_list_shows_the_callers_network_not_the_proxys(client, hops):
    signup(client)
    a = native_login(client, f"6.6.6.6, {CLIENT}, {CF}, {INTERNAL}", "Real caller")
    native_login(client, INTERNAL, "Internal only")
    native_login(client, f"{CLIENT6}, {INTERNAL}", "IPv6 caller")
    rows = mobile_rows(client, a["token"])
    assert rows["Real caller"]["ipHint"] == "93.184.216.x"
    assert rows["IPv6 caller"]["ipHint"] == "2a00:1450:4001::/48"
    assert rows["Internal only"]["ipHint"] == ""                      # no location rather than an internal address
    assert "10." not in json.dumps(rows) and "104.16" not in json.dumps(rows)


def test_a_hint_saved_before_this_fix_is_not_shown(client, hops):
    from app import refresh
    from conftest import run
    signup(client)
    body = native_login(client, f"{CLIENT}, {INTERNAL}", "Old row")
    fid = run(client, refresh.family_id_of, body["refreshToken"])
    run(client, refresh._update_family, fid, {"ip_hint": "10.196.165.x"})   # what production stored
    assert mobile_rows(client, body["token"])["Old row"]["ipHint"] == ""


def test_web_sessions_also_hide_internal_addresses(client, hops):
    token = signup(client)["token"]
    client.get("/api/auth/me", headers={**bearer(token), "X-Forwarded-For": INTERNAL})
    rows = client.get("/api/me/sessions", headers={**bearer(token), "X-Forwarded-For": f"{CLIENT}, {INTERNAL}"}).json()["sessions"]
    assert all(not r["ipHint"].startswith("10.") for r in rows)


def test_refresh_is_limited_per_real_caller_not_per_proxy_and_not_per_forged_prefix(client, hops):
    signup(client)
    limit = 60
    from app import refresh as rf
    assert rf.IP_LIMIT_PER_MINUTE == limit
    codes = [client.post("/api/auth/refresh", json={"refreshToken": "rt1_x"},
                         headers={"X-Forwarded-For": f"10.9.{i % 250}.1, {CLIENT}, {INTERNAL}"}).status_code for i in range(limit + 3)]
    assert set(codes[:limit]) == {401} and set(codes[limit:]) == {429}      # one caller, however the prefix changes
    other = client.post("/api/auth/refresh", json={"refreshToken": "rt1_x"}, headers={"X-Forwarded-For": f"8.8.8.8, {INTERNAL}"})
    assert other.status_code == 401                                          # another caller behind the same proxy


# ---- the website's signed address (calls through autogig.com) -------------------------------------------------------
class TestThroughTheWebsite:
    @pytest.fixture(autouse=True)
    def edge_on(self, monkeypatch):
        monkeypatch.setattr(get_settings(), "edge_shared_secret", "s" * 40)
        monkeypatch.setattr(get_settings(), "edge_shared_secret_previous", None)
        monkeypatch.setattr(get_settings(), "require_edge_proof", False)

    def call(self, client, ip, forged=True, path="/api/diag/request"):
        from test_edge import signed
        extra = {"x-forwarded-for": f"6.6.6.6, 7.7.7.7, {INTERNAL}", "cf-connecting-ip": "5.5.5.5"} if forged else {}
        owner = bearer(signup(client, email="owner@example.com")["token"])
        return client.get(path, headers={**owner, **signed(path=path, ip=ip), **extra})

    @pytest.mark.parametrize("ip", [CLIENT, CLIENT6])
    def test_the_signed_address_wins_over_forged_headers(self, client, ip):
        assert self.call(client, ip).json()["clientIp"] == ip

    def test_a_forged_signature_is_ignored_and_the_chain_rules_apply(self, client, hops):
        import time, uuid
        owner = bearer(signup(client, email="owner@example.com")["token"])
        forged = {"x-edge-ts": str(int(time.time())), "x-edge-ip": "9.9.9.9", "x-edge-nonce": uuid.uuid4().hex, "x-edge-sig": "0" * 64}
        body = client.get("/api/diag/request", headers={**owner, **forged, "x-forwarded-for": f"6.6.6.6, {CLIENT}, {INTERNAL}"}).json()
        assert body["edgeProof"] != "verified" and body["clientIp"] == CLIENT

    def test_a_signed_internal_address_shows_no_location(self, client):
        from app import refresh
        from test_edge import signed
        signup(client)
        headers = {"X-Session-Mode": "native", "X-Device-Name": "Web proxy", **signed("POST", "/api/auth/login", ip=INTERNAL)}
        res = client.post("/api/auth/login", json={"email": "agency@example.com", "password": "correct-horse"}, headers=headers)
        assert mobile_rows(client, res.json()["token"])["Web proxy"]["ipHint"] == ""


# ---- the owner-only diagnostic --------------------------------------------------------------------------------------
@pytest.fixture
def owner(client):
    return bearer(signup(client, email="owner@example.com", role="admin")["token"])


def test_the_forwarding_diagnostic_is_off_by_default(client, owner):
    assert get_settings().diag_forwarding is False
    assert client.get("/api/diag/forwarding", headers=owner).status_code == 404


def test_the_forwarding_diagnostic_is_owner_only(client, owner, monkeypatch):
    monkeypatch.setattr(get_settings(), "diag_forwarding", True)
    agency = bearer(signup(client, email="agency@example.com", role="admin")["token"])
    assert client.get("/api/diag/forwarding").status_code == 401
    assert client.get("/api/diag/forwarding", headers=agency).status_code == 403
    assert client.get("/api/diag/forwarding", headers=owner).status_code == 200


def test_the_forwarding_diagnostic_shows_shapes_never_addresses(client, owner, monkeypatch, caplog, hops):
    monkeypatch.setattr(get_settings(), "diag_forwarding", True)
    caplog.set_level(logging.DEBUG)
    xff = f"6.6.6.6, {CLIENT}, {CF}, {INTERNAL}"
    res = client.get("/api/diag/forwarding", headers={**owner, "X-Forwarded-For": xff, "cf-connecting-ip": CLIENT,
                                                       "x-real-ip": INTERNAL})
    body = res.json()
    assert res.status_code == 200
    assert body["forwardedEntries"] == 4 and body["trustedProxyHops"] == 1
    assert [e["kind"] for e in body["entriesFromTheRight"]] == ["private", "proxy", "public", "public"]
    assert body["otherHeaders"] == {"cf-connecting-ip": "public", "true-client-ip": "absent", "x-real-ip": "private"}
    assert body["addressInUse"] == {"source": "forwarded entry", "positionFromTheRight": 3, "kind": "public"}
    assert body["usedSignedEdgeAddress"] is False and body["socketPeer"] in ("public", "private", "invalid")
    text = res.text + caplog.text
    for secret in ("6.6.6.6", CLIENT, CF, INTERNAL, "10.196", "93.184"):
        assert secret not in text, secret


# ---- the running commit ---------------------------------------------------------------------------------------------
def test_health_reports_the_running_commit_when_the_host_provides_it(client, monkeypatch):
    sha = "2a2b4c2c0c1159fd7cca01d94e68d03336905411"
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    assert "commit" not in client.get("/health").json()
    monkeypatch.setenv("RENDER_GIT_COMMIT", sha)
    assert client.get("/health").json()["commit"] == sha
    monkeypatch.setenv("RENDER_GIT_COMMIT", "not a commit; <script>")
    assert "commit" not in client.get("/health").json()
