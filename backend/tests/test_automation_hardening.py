"""Automation hardening: SSRF guard, per-kind fields, queue limit (incl. concurrency), stuck-job recovery."""
import asyncio
import filecmp
import pathlib

import httpx
import pytest

from app import repo, urlsafety
from app.routers import automation
from conftest import bearer, run, signup


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost/", "http://LOCALHOST./", "http://[::1]/", "http://10.0.0.5/",
    "http://192.168.1.1/", "http://172.16.0.1/", "http://169.254.169.254/latest/meta-data/",
    "http://2130706433/", "http://0x7f.0.0.1/", "http://0177.0.0.1/", "http://127.1/", "http://[::ffff:127.0.0.1]/",
    "http://[::ffff:169.254.169.254]/", "http://100.64.0.1/", "http://0.0.0.0/", "http://metadata.google.internal/",
    "http://printer.local/", "http://intranet/", "http://user:pw@example.com/", "http://example.com@127.0.0.1/",
    "https://example.com:8443/", "http://example.com:22/", "ftp://example.com/", "file:///etc/passwd",
    "javascript:alert(1)", "//example.com", "http://", "",
])
def test_url_problem_blocks_private_and_odd_targets(url):
    assert urlsafety.url_problem(url) is not None


@pytest.mark.parametrize("url", ["https://www.fiverr.com/x?y=1", "http://example.com", "https://example.com:443/a", "http://8.8.8.8/"])
def test_url_problem_allows_public(url):
    assert urlsafety.url_problem(url) is None


def test_resolve_blocks_names_that_resolve_privately(monkeypatch):
    import socket
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("10.1.2.3", 443))])
    assert "private" in urlsafety.resolve_problem("https://evil.example.com/")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443)), (2, 1, 6, "", ("127.0.0.1", 443))])
    assert urlsafety.resolve_problem("https://mixed.example.com/") is not None   # one bad answer is enough
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])
    assert urlsafety.resolve_problem("https://ok.example.com/") is None


class _Stub:
    """Stands in for httpx.AsyncClient (real sends are blocked in tests)."""
    def __init__(self, handler):
        self.handler = handler

    async def head(self, url):
        return self.handler(httpx.Request("HEAD", url))

    async def aclose(self):
        pass


def test_redirect_to_private_address_is_caught(monkeypatch):
    import socket
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])

    def handler(request):
        if request.url.host == "ok.example.com":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/"})
        return httpx.Response(200)
    client = _Stub(handler)
    problem = asyncio.run(urlsafety.redirect_problem("https://ok.example.com/", client))
    assert problem and "redirect" in problem.lower()


def test_redirect_loop_is_bounded(monkeypatch):
    import socket
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])
    client = _Stub(lambda r: httpx.Response(302, headers={"location": "/again"}))
    assert asyncio.run(urlsafety.redirect_problem("https://ok.example.com/", client)) == "Too many redirects."


def test_worker_copy_of_url_guard_is_identical():
    root = pathlib.Path(__file__).resolve().parents[2]
    assert filecmp.cmp(root / "backend/app/urlsafety.py", root / "worker/urlsafety.py", shallow=False)


def _admin(client):
    return bearer(signup(client, email="agency@example.com")["token"])


def test_private_urls_are_rejected_by_the_api(client):
    admin = _admin(client)
    for url in ("http://169.254.169.254/", "http://localhost:8000/admin", "http://2130706433/"):
        assert client.post("/api/automation/jobs", headers=admin, json={"platform": "Fiverr", "url": url}).status_code == 422
    r = client.post("/api/automation/jobs", headers=admin, json={"kind": "send_message", "platform": "x", "fields": {"threadUrl": "http://10.0.0.1/"}})
    assert r.status_code == 422


def test_fields_are_checked_per_kind(client):
    admin = _admin(client)
    post = lambda **b: client.post("/api/automation/jobs", headers=admin, json={"platform": "Fiverr", **b}).status_code
    assert post(kind="auto_apply", fields={"coverLetter": "Hi", "rate": 40, "skills": ["a", "b"]}) == 200
    assert post(kind="auto_apply", fields={"__proto__": "x"}) == 422
    assert post(kind="auto_apply", fields={"price": 5}) == 422                       # belongs to post_gig
    assert post(kind="auto_apply", fields={"rate": "free"}) == 422
    assert post(kind="auto_apply", fields={"rate": True}) == 422
    assert post(kind="auto_apply", fields={"coverLetter": "x" * 12001}) == 422
    assert post(kind="auto_apply", fields={"skills": ["x"] * 101}) == 422
    assert post(kind="send_message", fields={"message": {"nested": 1}}) == 422
    assert post(kind="post_gig", fields={"gigTitle": "Logo", "price": 50, "tags": ["a"]}) == 200


def test_the_payloads_the_website_sends_are_accepted(client):
    """Regression: the per-kind allow-list must cover components/radar/job-apply.tsx and components/gigs/gig-apply.tsx."""
    admin = _admin(client)
    job_apply = {"proposal": "Hello " * 500, "company": "Acme", "skills": ["react"] * 30,
                 "profile": {"headline": "Dev", "summary": "s" * 900, "links": {"github": "https://github.com/x"}, "library": {"Why?": "Because"}},
                 "answers": [{"q": "Why this role?", "a": ""}, {"q": "Notice period?", "a": "Two weeks"}]}
    gig_apply = {"proposal": "Hi", "bidAmount": None, "rateType": "fixed", "deliveryDays": 7,
                 "milestones": [{"title": "Design", "amount": 100.5}]}
    for fields in (job_apply, gig_apply):
        res = client.post("/api/automation/jobs", headers=admin, json={
            "kind": "auto_apply", "platform": "Fiverr", "title": "Very long role " * 30, "url": "https://www.fiverr.com/x",
            "instructions": "Use this cover letter: " + "c" * 9000, "fields": fields})
        assert res.status_code == 200, res.text
        assert len(res.json()["title"]) == 200
    bad = {"milestones": [{"title": "x", "amount": "free"}]}, {"answers": [{"q": "a", "evil": 1}]}, {"profile": "text"}
    for fields in bad:
        assert client.post("/api/automation/jobs", headers=admin, json={"kind": "auto_apply", "platform": "x", "fields": fields}).status_code == 422


def test_queue_limit_per_user_and_isolation(client):
    a, b = _admin(client), bearer(signup(client, email="b@example.com")["token"])
    for _ in range(automation.MAX_OPEN_JOBS):
        assert client.post("/api/automation/jobs", headers=a, json={"platform": "Fiverr"}).status_code == 200
    over = client.post("/api/automation/jobs", headers=a, json={"platform": "Fiverr"})
    assert over.status_code == 429
    assert len(client.get("/api/automation/jobs", headers=a).json()) == automation.MAX_OPEN_JOBS   # rejected job is not left behind
    assert client.post("/api/automation/jobs", headers=b, json={"platform": "Fiverr"}).status_code == 200   # other users unaffected
    first = client.get("/api/automation/jobs", headers=a).json()[0]
    assert client.post(f"/api/automation/jobs/{first['id']}/cancel", headers=a).status_code == 200
    assert client.post("/api/automation/jobs", headers=a, json={"platform": "Fiverr"}).status_code == 200   # slot freed


def test_concurrent_creates_never_exceed_the_limit(client, monkeypatch):
    monkeypatch.setattr(automation, "MAX_OPEN_JOBS", 5)
    a = _admin(client)
    uid = client.get("/api/auth/me", headers=a).json()["user"]["id"]

    async def burst():
        return await asyncio.gather(*[
            automation.create_job(automation.JobBody(platform="Fiverr"), {"id": uid, "role": "admin", "email": "x@y.z"})
            for _ in range(15)], return_exceptions=True)
    results = run(client, burst)
    admitted = [r for r in results if isinstance(r, dict)]
    assert 1 <= len(admitted) <= 5
    assert run(client, automation._open_count, uid) <= 5


def test_stuck_running_jobs_are_failed_once_and_credit_refunded(client):
    a = _admin(client)
    uid = client.get("/api/auth/me", headers=a).json()["user"]["id"]
    old = "2020-01-01T00:00:00Z"

    async def seed():
        await repo.spend_credit(uid, "bid")          # the approval took one credit before the process died
        stuck = await repo.add("automation_jobs", uid, {"kind": "auto_apply", "title": "s", "status": "running", "steps": [],
                                                       "updatedAt": old, "creditCharged": True})
        fresh = await repo.add("automation_jobs", uid, {"kind": "custom", "title": "f", "status": "running", "steps": [],
                                                       "updatedAt": automation._now()})
        before = (await repo.get_billing(uid))["bidCredits"]
        r1, r2 = await asyncio.gather(automation._recover_stuck(uid), automation._recover_stuck(uid))
        return stuck, fresh, before, r1 + r2, (await repo.get_billing(uid))["bidCredits"]
    stuck, fresh, before, recovered, after = run(client, seed)
    jobs = {j["id"]: j for j in client.get("/api/automation/jobs", headers=a).json()}
    assert jobs[stuck["id"]]["status"] == "failed" and "Nothing was sent" in jobs[stuck["id"]]["steps"][-1]["detail"]
    assert jobs[fresh["id"]]["status"] == "running"
    assert recovered == 1 and after == before + 1      # two racing recoveries, one refund
