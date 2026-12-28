"""Bids inside Job Radar and Gigs (app/bids.py, app/routers/bids.py): one server record per listing, the radar shows
it, AI drafts land on it, and AutoGig sends it at most once, under the user's rules, cap and credits."""
from datetime import timedelta

import httpx
import pytest

from conftest import bearer, run, signup
from app import bids, datarights, db, job_sources, records, urlsafety
from app.config import get_settings
from app.routers import automation, radar

SOURCES = {s.id: s for s in job_sources.SOURCES}
PROPOSAL = "Hi, I have built this kind of API before and can start this week. What is your timeline?"


def _row(source, ref, title, url, *, tags=("python",), kind=None):
    return job_sources.job(SOURCES[source], ref=ref, title=title, url=url, company="Acme",
                           description="Build a Python API", tags=tags, kind=kind)


@pytest.fixture
def feed(monkeypatch):
    radar.reset_recent()
    rows = [
        _row("rok", 1, "Python API Developer", "https://remoteok.com/remote-jobs/1"),
        _row("rok", 2, "Django Contractor", "https://remoteok.com/remote-jobs/2", kind="gig"),
        _row("flx", 555, "FastAPI backend", "https://www.freelancer.com/projects/fastapi-555"),
    ]
    monkeypatch.setattr(job_sources, "enabled_sources", lambda settings=None: [SOURCES["rok"]])

    async def fetch(source, client, skills):
        return rows

    monkeypatch.setattr(job_sources, "fetch_source", fetch)
    yield rows
    radar.reset_recent()


@pytest.fixture
def people(client):
    return {
        "alice": bearer(signup(client, email="bids-alice@example.com")["token"]),
        "bob": bearer(signup(client, email="bids-bob@example.com")["token"]),
        "owner": bearer(signup(client, email="owner@example.com")["token"]),
    }


def scan(client, who):
    return {j["id"]: j for j in client.get("/api/radar/jobs?q=python&kind=all", headers=who).json()["jobs"]}


def track(client, who, listing_id, **fields):
    return client.post("/api/bids", headers=who, json={"listingId": listing_id, **fields})


def credits(client, who):
    return client.get("/api/user-monetization", headers=who).json()["bidCredits"]


# --------------------------------------------------------------------------- #
# Tracking and the radar
# --------------------------------------------------------------------------- #
def test_tracking_a_scanned_listing_uses_the_servers_copy_and_shows_on_the_radar(client, feed, people):
    alice = people["alice"]
    assert scan(client, alice)["rok-1"]["bid"] is None
    forged = {"title": "Forged", "url": "https://evil.example.com/x", "source": "Elsewhere"}
    created = track(client, alice, "rok-1", listing=forged, stage="Saved")
    assert created.status_code == 201
    bid = created.json()
    assert (bid["title"], bid["url"], bid["kind"]) == ("Python API Developer", "https://remoteok.com/remote-jobs/1", "job")
    assert bid["stage"] == "Saved" and bid["submittedAt"] is None and bid["trackedAt"]

    again = track(client, alice, "rok-1", proposal="First draft", bidAmount=900)
    assert again.status_code == 200 and again.json()["id"] == bid["id"]
    assert again.json()["proposal"] == "First draft" and again.json()["bidAmount"] == 900

    listed = scan(client, alice)["rok-1"]["bid"]
    assert listed["id"] == bid["id"] and listed["stage"] == "Saved" and listed["bidAmount"] == 900
    detail = client.get("/api/radar/jobs/rok-1", headers=alice).json()
    assert detail["bid"]["id"] == bid["id"] and detail["bid"]["proposal"] == "First draft"
    assert all("bid" in s for s in detail["similar"])


def test_a_listing_the_server_no_longer_has_needs_its_snapshot(client, feed, people):
    alice = people["alice"]
    assert track(client, alice, "gone-1").status_code == 422
    plain_http = {"title": "Old job", "url": "http://example.com/job"}
    assert track(client, alice, "gone-1", listing=plain_http).status_code == 422
    ok = track(client, alice, "gone-1", listing={"title": "Old job", "url": "https://example.com/job", "kind": "gig",
                                                 "matchScore": 64, "rateType": "hourly"})
    assert ok.status_code == 201
    assert ok.json()["kind"] == "gig" and ok.json()["matchScore"] == 64 and ok.json()["listing"]["rateType"] == "hourly"
    assert track(client, alice, "gone-2", unknown=1, listing={"title": "x", "url": "https://e.com"}).status_code == 422


def test_stages_record_the_first_send_and_feed_the_summary(client, feed, people):
    alice = people["alice"]
    scan(client, alice)
    job = track(client, alice, "rok-1").json()
    gig = track(client, alice, "rok-2", stage="Drafted").json()
    assert gig["kind"] == "gig"

    sent = client.patch(f"/api/bids/{job['id']}", headers=alice, json={"stage": "Applied"}).json()
    assert sent["submittedAt"] and sent["submittedVia"] == "manual" and sent["stageChangedAt"]
    assert sent["submission"]["manual"] is False                       # already sent: no second send offered
    later = client.patch(f"/api/bids/{job['id']}", headers=alice, json={"stage": "Interview", "notes": "Call Tue"}).json()
    assert later["submittedAt"] == sent["submittedAt"] and later["notes"] == "Call Tue"

    every = client.get("/api/bids", headers=alice).json()
    assert every["summary"]["total"] == 2 and every["summary"]["sent"] == 1 and every["summary"]["replied"] == 1
    assert every["summary"]["sentThisWeek"] == 1 and every["summary"]["byStage"]["Drafted"] == 1
    gigs = client.get("/api/bids?kind=gig", headers=alice).json()
    assert [b["id"] for b in gigs["bids"]] == [gig["id"]] and gigs["summary"]["total"] == 1
    assert client.get("/api/bids?stage=Interview", headers=alice).json()["bids"][0]["id"] == job["id"]
    assert client.get("/api/bids?stage=Pending", headers=alice).status_code == 422
    assert client.patch(f"/api/bids/{job['id']}", headers=alice, json={"stage": "Sent"}).status_code == 422


def test_bids_are_private_to_each_agency_or_freelancer(client, feed, people):
    alice, bob = people["alice"], people["bob"]
    scan(client, alice)
    bid = track(client, alice, "rok-1").json()
    assert scan(client, bob)["rok-1"]["bid"] is None
    assert client.get(f"/api/bids/{bid['id']}", headers=bob).status_code == 404
    assert client.patch(f"/api/bids/{bid['id']}", headers=bob, json={"stage": "Won"}).status_code == 404
    assert client.delete(f"/api/bids/{bid['id']}", headers=bob).status_code == 404
    assert client.get("/api/bids", headers=bob).json()["bids"] == []
    freelancer = bearer(signup(client, email="bids-fl@example.com", role="freelancer")["token"])
    assert client.get("/api/bids", headers=freelancer).json()["bids"] == []
    assert client.get(f"/api/bids/{bid['id']}", headers=freelancer).status_code == 404
    assert client.get("/api/bids").status_code == 401


def test_removing_a_bid_frees_the_listing(client, feed, people):
    alice = people["alice"]
    scan(client, alice)
    bid = track(client, alice, "rok-1").json()
    assert client.delete(f"/api/bids/{bid['id']}", headers=alice).json() == {"ok": True}
    assert client.get(f"/api/bids/{bid['id']}", headers=alice).status_code == 404
    assert scan(client, alice)["rok-1"]["bid"] is None
    assert track(client, alice, "rok-1").status_code == 201


def test_an_ai_draft_lands_on_the_bid(client, feed, people):
    alice = people["alice"]
    scan(client, alice)
    bid = track(client, alice, "rok-1").json()
    res = client.post("/api/radar/proposal", headers=alice, json={"jobId": "rok-1", "jobTitle": "Python API Developer",
                                                                  "bidId": bid["id"]}).json()
    assert res["bid"]["proposal"] == res["proposal"] and res["bid"]["proposalId"] == res["proposalId"]
    assert res["bid"]["stage"] == "Drafted" and res["bid"]["aiDrafted"] is False     # no AI key in tests: the template
    missing = client.post("/api/radar/proposal", headers=alice, json={"jobTitle": "x", "bidId": "nope"})
    assert missing.status_code == 404
    assert credits(client, alice) == 10                                                # drafting is free


# --------------------------------------------------------------------------- #
# Send routes
# --------------------------------------------------------------------------- #
def test_each_listing_offers_only_the_routes_its_platform_allows(client, feed, people, monkeypatch):
    alice, owner = people["alice"], people["owner"]
    scan(client, alice)
    upwork = track(client, alice, "upwork-lead:1", listing={"title": "Upwork job", "source": "Upwork",
                                                            "url": "https://www.upwork.com/jobs/~01"}).json()
    assert upwork["submission"]["manual"] and upwork["submission"]["automatic"] is None
    assert "upwork.com" in upwork["submission"]["note"]
    fiverr = track(client, alice, "x-1", listing={"title": "Logo", "url": "https://www.fiverr.com/x"}).json()
    assert fiverr["submission"]["automatic"] is None

    board = track(client, alice, "rok-1").json()
    assert board["submission"]["automatic"] == {"via": "automation", "live": False}
    flx = track(client, alice, "flx-555").json()
    assert flx["submission"]["automatic"] is None and "freelancer.com" in flx["submission"]["note"]

    monkeypatch.setattr(get_settings(), "worker_url", "https://worker.example.com")
    monkeypatch.setattr(get_settings(), "worker_key", "k")
    monkeypatch.setattr(get_settings(), "freelancer_oauth_token", "platform-token")
    monkeypatch.setattr(get_settings(), "freelancer_sandbox", False)
    monkeypatch.setattr(get_settings(), "freelancer_api_approved", True)
    assert client.get(f"/api/bids/{board['id']}", headers=alice).json()["submission"]["automatic"]["live"] is False
    scan(client, owner)
    assert track(client, owner, "rok-1").json()["submission"]["automatic"] == {"via": "automation", "live": True}
    assert track(client, owner, "flx-555").json()["submission"]["automatic"] == {"via": "freelancer_api", "live": True}


# --------------------------------------------------------------------------- #
# AutoGig sends through the automation worker
# --------------------------------------------------------------------------- #
@pytest.fixture
def worker(monkeypatch):
    """A real-worker setup for the platform owner, with the worker and DNS checks replaced."""
    monkeypatch.setattr(get_settings(), "worker_url", "https://worker.example.com")
    monkeypatch.setattr(get_settings(), "worker_key", "k")
    monkeypatch.setattr(urlsafety, "resolve_problem", lambda url: None)

    async def no_redirect_problem(url):
        return None

    monkeypatch.setattr(urlsafety, "redirect_problem", no_redirect_problem)
    calls = []
    outcome = {"status": "completed"}

    async def call_worker(url, payload):
        calls.append(payload)
        if payload["dry_run"]:
            return {"status": "needs_approval", "steps": [{"step": "Submit the application", "status": "paused"}]}
        return {"status": outcome["status"], "steps": [{"step": "Submit the application", "status": "done"}]}

    monkeypatch.setattr(automation, "_call_worker", call_worker)
    return {"calls": calls, "outcome": outcome}


def prepare(client, who, bid_id, **extra):
    return client.post("/api/automation/jobs", headers=who, json={"kind": "auto_apply", "bidId": bid_id, **extra})


def test_a_simulated_run_never_changes_the_bid(client, feed, people):
    alice = people["alice"]
    scan(client, alice)
    bid = track(client, alice, "rok-1", stage="Drafted", proposal=PROPOSAL).json()
    job = prepare(client, alice, bid["id"]).json()
    assert job["url"] == "https://remoteok.com/remote-jobs/1" and job["engine"] == "simulation"
    assert client.get(f"/api/bids/{bid['id']}", headers=alice).json()["automationJobId"] == job["id"]
    assert prepare(client, alice, bid["id"]).status_code == 409                # one open job per bid
    done = client.post(f"/api/automation/jobs/{job['id']}/approve", headers=alice).json()
    assert done["status"] == "completed"
    after = client.get(f"/api/bids/{bid['id']}", headers=alice).json()
    assert after["stage"] == "Drafted" and after["submittedVia"] is None
    assert credits(client, alice) == 10


def test_automation_refuses_bids_it_must_not_send(client, feed, people):
    alice = people["alice"]
    scan(client, alice)
    upwork = track(client, alice, "upwork-lead:2", listing={"title": "Upwork job", "source": "Upwork",
                                                            "url": "https://www.upwork.com/jobs/~02"}).json()
    assert prepare(client, alice, upwork["id"]).status_code == 422
    flx = track(client, alice, "flx-555").json()
    assert prepare(client, alice, flx["id"]).status_code == 422               # Freelancer.com: its API only
    board = track(client, alice, "rok-1").json()
    other = prepare(client, alice, board["id"], url="https://remoteok.com/remote-jobs/999")
    assert other.status_code == 422 and "listing" in other.json()["detail"]
    assert client.post("/api/automation/jobs", headers=alice,
                       json={"kind": "post_gig", "bidId": board["id"]}).status_code == 422
    assert prepare(client, alice, "missing").status_code == 404
    client.patch(f"/api/bids/{board['id']}", headers=alice, json={"stage": "Applied"})
    assert prepare(client, alice, board["id"]).status_code == 409             # the user already sent it


def test_a_real_send_marks_the_bid_once_and_freezes_what_was_sent(client, feed, people, worker):
    owner = people["owner"]
    scan(client, owner)
    bid = track(client, owner, "rok-1", stage="Drafted", proposal=PROPOSAL, bidAmount=800).json()
    job = prepare(client, owner, bid["id"]).json()
    assert job["engine"] == "worker" and job["status"] == "needs_approval"
    done = client.post(f"/api/automation/jobs/{job['id']}/approve", headers=owner).json()
    assert done["status"] == "completed"

    sent = client.get(f"/api/bids/{bid['id']}", headers=owner).json()
    assert sent["stage"] == "Applied" and sent["submittedVia"] == "automation" and sent["sending"] is False
    assert sent["submission"] == {"manual": False, "automatic": None, "note": "AutoGig sent this bid."}
    # Owners have unlimited credits only on Pro; the owner here is on the free plan.
    assert credits(client, owner) == 9
    assert prepare(client, owner, bid["id"]).status_code == 409
    assert client.patch(f"/api/bids/{bid['id']}", headers=owner, json={"proposal": "changed"}).status_code == 409
    assert client.patch(f"/api/bids/{bid['id']}", headers=owner, json={"stage": "Drafted"}).status_code == 409
    assert client.delete(f"/api/bids/{bid['id']}", headers=owner).status_code == 409
    moved = client.patch(f"/api/bids/{bid['id']}", headers=owner, json={"stage": "Won", "notes": "Hired"})
    assert moved.status_code == 200 and moved.json()["stage"] == "Won"


def test_a_failed_send_gives_everything_back(client, feed, people, worker):
    owner = people["owner"]
    scan(client, owner)
    bid = track(client, owner, "rok-1", stage="Drafted", proposal=PROPOSAL).json()
    job = prepare(client, owner, bid["id"]).json()
    worker["outcome"]["status"] = "failed"
    assert client.post(f"/api/automation/jobs/{job['id']}/approve", headers=owner).json()["status"] == "failed"
    after = client.get(f"/api/bids/{bid['id']}", headers=owner).json()
    assert after["stage"] == "Drafted" and after["submittedVia"] is None and after["sending"] is False
    assert credits(client, owner) == 10
    client.put("/api/freelancer/bid-rules", headers=owner, json={"dailyBidCap": 1})
    worker["outcome"]["status"] = "completed"
    retry = prepare(client, owner, bid["id"]).json()
    assert client.post(f"/api/automation/jobs/{retry['id']}/approve", headers=owner).json()["status"] == "completed"


def test_rules_and_the_daily_cap_stop_a_send_before_any_credit(client, feed, people, worker):
    owner = people["owner"]
    scan(client, owner)
    bid = track(client, owner, "rok-1", stage="Drafted", proposal=PROPOSAL, bidAmount=100).json()
    job = prepare(client, owner, bid["id"]).json()

    client.put("/api/freelancer/bid-rules", headers=owner, json={"minimumBudget": 500, "dailyBidCap": 5})
    low = client.post(f"/api/automation/jobs/{job['id']}/approve", headers=owner)
    assert low.status_code == 422 and "minimum budget" in low.json()["detail"]
    assert client.get("/api/automation/jobs", headers=owner).json()[0]["status"] == "needs_approval"
    assert client.get(f"/api/bids/{bid['id']}", headers=owner).json()["sending"] is False

    client.put("/api/freelancer/bid-rules", headers=owner, json={"dailyBidCap": 0})
    capped = client.post(f"/api/automation/jobs/{job['id']}/approve", headers=owner)
    assert capped.status_code == 429
    assert credits(client, owner) == 10 and not any(not c["dry_run"] for c in worker["calls"])


def test_a_stale_send_lock_expires(client, feed, people):
    owner = people["owner"]
    scan(client, owner)
    bid = track(client, owner, "rok-1", stage="Drafted").json()
    user = {"id": run(client, db.find_user, "owner@example.com")["id"], "email": "owner@example.com"}
    run(client, bids.claim_send, user, bid["id"], "automation")
    with pytest.raises(Exception) as busy:
        run(client, bids.claim_send, user, bid["id"], "automation")
    assert getattr(busy.value, "status_code", None) == 409
    assert client.patch(f"/api/bids/{bid['id']}", headers=owner, json={"proposal": "x"}).status_code == 409
    assert client.delete(f"/api/bids/{bid['id']}", headers=owner).status_code == 409

    stored = run(client, bids.bids.get, bid["id"])
    old = records.now() - timedelta(seconds=bids.SEND_LOCK_SECONDS + 5)
    client.portal.call(lambda: bids.bids.update(bid["id"], {"sending": {"via": "automation", "at": old}},
                                                expect_version=stored["version"]))
    assert run(client, bids.claim_send, user, bid["id"], "automation")["sending"]["via"] == "automation"


# --------------------------------------------------------------------------- #
# AutoGig sends through Freelancer.com's API
# --------------------------------------------------------------------------- #
@pytest.fixture
def freelancer_api(monkeypatch):
    monkeypatch.setattr(get_settings(), "freelancer_oauth_token", "platform-token")
    monkeypatch.setattr(get_settings(), "freelancer_sandbox", False)
    monkeypatch.setattr(get_settings(), "freelancer_api_approved", True)
    sent = []

    async def send(self, request, **kwargs):
        sent.append(request)
        return httpx.Response(200, json={"status": "success", "result": {"id": 987654}}, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    return sent


def place(client, who, project_id, bid_id=None, amount=300):
    return client.post("/api/freelancer/bid/place", headers=who, json={
        "projectId": project_id, "amount": amount, "proposal": PROPOSAL, "approved": True,
        **({"bidId": bid_id} if bid_id else {})})


def test_a_freelancer_com_bid_from_the_radar_is_placed_once(client, feed, people, freelancer_api):
    owner = people["owner"]
    scan(client, owner)
    bid = track(client, owner, "flx-555", stage="Drafted", proposal=PROPOSAL).json()
    assert place(client, owner, "flx-777", bid["id"]).status_code == 422       # not the tracked project
    res = place(client, owner, "flx-555", bid["id"])
    assert res.status_code == 200 and res.json()["ok"] is True
    assert '"project_id":555' in freelancer_api[-1].content.decode().replace(" ", "")
    placed = res.json()["bid"]
    assert placed["stage"] == "Applied" and placed["submittedVia"] == "freelancer_api"
    assert placed["externalBidId"] == "987654"
    assert place(client, owner, "flx-555", bid["id"]).status_code == 409
    assert len(freelancer_api) == 1 and credits(client, owner) == 9


def test_bidding_page_ids_still_place_and_bad_ids_cost_nothing(client, people, freelancer_api):
    owner = people["owner"]
    assert place(client, owner, "fl-123").json()["ok"] is True
    assert '"project_id":123' in freelancer_api[-1].content.decode().replace(" ", "")
    bad = place(client, owner, "fl-sb-1")
    assert bad.status_code == 422 and len(freelancer_api) == 1
    assert credits(client, owner) == 9


# --------------------------------------------------------------------------- #
# Moving the browser's pipeline to the server
# --------------------------------------------------------------------------- #
def workspace_row(job_id, stage="Applied", **extra):
    return {"id": f"ap{job_id}", "jobId": job_id, "kind": "gig", "title": f"Gig {job_id}", "company": "Acme",
            "url": f"https://remoteok.com/remote-jobs/{job_id}", "source": "RemoteOK", "budget": 1200,
            "currency": "USD", "tags": ["python"], "matchScore": 81, "postedAt": "2026-12-01T00:00:00Z",
            "description": "Build it", "stage": stage, "proposal": "My proposal", "appliedAt": "2026-12-02T10:00:00Z",
            "submittedAt": "2026-12-03T09:30:00Z", "notes": "", "bidAmount": 1100, "rateType": "fixed",
            "deliveryDays": 7, "milestones": [{"title": "Build", "amount": 1100}], **extra}


def test_importing_the_workspace_pipeline_is_safe_to_repeat(client, people):
    alice = people["alice"]
    rows = [workspace_row("w1"), workspace_row("w2", stage="Saved", submittedAt=""),
            workspace_row("w3", url="http://insecure.example.com"), {"jobId": "w4"}]
    first = client.post("/api/bids/import", headers=alice, json={"applications": rows}).json()
    assert first["imported"] == 2 and first["skipped"] == 0
    assert [e["index"] for e in first["errors"]] == [2, 3]
    again = client.post("/api/bids/import", headers=alice, json={"applications": rows[:2]}).json()
    assert again == {"imported": 0, "skipped": 2, "errors": []}

    by_listing = {b["listingId"]: b for b in client.get("/api/bids", headers=alice).json()["bids"]}
    w1 = by_listing["w1"]
    assert w1["submittedAt"] == "2026-12-03T09:30:00Z" and w1["trackedAt"] == "2026-12-02T10:00:00Z"
    assert w1["submittedVia"] == "imported" and w1["milestones"] == [{"title": "Build", "amount": 1100.0}]
    assert by_listing["w2"]["submittedAt"] is None and by_listing["w2"]["submittedVia"] is None
    too_many = client.post("/api/bids/import", headers=alice, json={"applications": [rows[0]] * 501})
    assert too_many.status_code == 422


# --------------------------------------------------------------------------- #
# Export and deletion
# --------------------------------------------------------------------------- #
def test_bids_are_exported_and_deleted_with_the_account(client, feed, people):
    alice = people["alice"]
    scan(client, alice)
    track(client, alice, "rok-1", proposal="Mine")
    exported = client.post("/api/me/export", headers=alice, json={"password": "correct-horse"}).json()
    assert [r["listing_id"] for r in exported["records"]["radar_bids"]] == ["rok-1"]
    doc = run(client, db.find_user, "bids-alice@example.com")
    assert run(client, datarights.plan_deletion, doc)["willDelete"]["radar_bids"] == 1
    run(client, datarights.execute_deletion, doc)
    assert run(client, bids.bids.count, {"user_id": doc["id"]}) == 0


@pytest.mark.parametrize("outcome", ["timeout", "missing_id", "rejected"])
def test_official_bid_requires_confirmation(client, feed, people, freelancer_api, monkeypatch, outcome):
    owner = people["owner"]
    scan(client, owner)
    assert client.get("/api/freelancer/bid/capability", headers=owner).json()["allowed"]
    bid = track(client, owner, "flx-555", stage="Drafted", proposal=PROPOSAL).json()

    async def send(self, request, **kwargs):
        freelancer_api.append(request)
        if outcome == "timeout":
            raise httpx.ReadTimeout("unknown")
        if outcome == "rejected":
            return httpx.Response(422, json={"status": "error"}, request=request)
        return httpx.Response(200, json={"status": "success"}, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    res = place(client, owner, "flx-555", bid["id"])
    current = client.get("/api/bids/" + bid["id"], headers=owner).json()
    assert current["stage"] == "Drafted"
    if outcome == "rejected":
        assert res.json()["ok"] is False and not current["sending"]
        assert credits(client, owner) == 10
    else:
        assert res.status_code == 502 and current["sending"]
        assert place(client, owner, "flx-555", bid["id"]).status_code == 409
        assert len(freelancer_api) == 1 and credits(client, owner) == 9
