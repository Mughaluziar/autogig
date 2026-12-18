"""Agent Fleet on the server (app/fleet, /api/fleet): agents run without a browser tab, inside each user's guardrails,
put their drafts on the bid pipeline, wait for the user's OK, and the scheduler starts them on time."""
from datetime import datetime, timedelta, timezone

import pytest

from conftest import bearer, run, signup
from app import bids, datarights, db, job_sources, repo
from app.fleet import model, service, store
from app.routers import radar

SOURCES = {s.id: s for s in job_sources.SOURCES}
NO_QUIET = {"quietHours": {"enabled": False, "start": "23:00", "end": "07:00"}, "minMatch": 0}


def _row(source, ref, title, url, *, kind=None):
    return job_sources.job(SOURCES[source], ref=ref, title=title, url=url, company="Acme",
                           description="Build a Python API", tags=("python",), kind=kind)


@pytest.fixture(autouse=True)
def inline(monkeypatch):
    """Runs finish inside the request, so a test sees the result straight away."""
    monkeypatch.setattr(service, "BACKGROUND", False)


@pytest.fixture
def feed(monkeypatch):
    radar.reset_recent()
    rows = [
        _row("rok", 1, "Python API Developer", "https://remoteok.com/remote-jobs/1"),
        _row("rok", 2, "Django Contractor", "https://remoteok.com/remote-jobs/2", kind="gig"),
        _row("rok", 3, "FastAPI backend", "https://remoteok.com/remote-jobs/3"),
    ]
    monkeypatch.setattr(job_sources, "enabled_sources", lambda settings=None: [SOURCES["rok"]])

    async def fetch(source, client, skills):
        return rows

    monkeypatch.setattr(job_sources, "fetch_source", fetch)
    yield rows
    radar.reset_recent()


@pytest.fixture
def alice(client):
    return bearer(signup(client, email="fleet-alice@example.com")["token"])


def uid(client, email="fleet-alice@example.com"):
    return run(client, db.find_user, email)["id"]


def fleet(client, who):
    res = client.get("/api/fleet", headers=who)
    assert res.status_code == 200, res.text
    return res.json()


def agent(state, agent_id):
    return next(a for a in state["fleet"]["agents"] if a["id"] == agent_id)


def ready(client, who, **scout):
    """Quiet hours off, Scout searching for python, Writer on and chained after it."""
    assert client.patch("/api/fleet/guardrails", headers=who, json=NO_QUIET).status_code == 200
    assert client.patch("/api/fleet/agents/scout", headers=who,
                        json={"query": "python", "minMatch": 0, **scout}).status_code == 200
    assert client.patch("/api/fleet/agents/writer", headers=who, json={"state": "running"}).status_code == 200


def start(client, who, agent_id, **body):
    return client.post(f"/api/fleet/agents/{agent_id}/run", headers=who, json=body)


# --------------------------------------------------------------------------- #
# The fleet and who may use it
# --------------------------------------------------------------------------- #
def test_agency_and_freelancer_fleets_are_isolated_and_unauthenticated_accounts_are_refused(client):
    alice = bearer(signup(client, email="fleet-alice@example.com")["token"])
    first = fleet(client, alice)
    assert [a["id"] for a in first["fleet"]["agents"]] == ["scout", "writer", "applier", "closer", "keeper"]
    assert first["fleet"]["guardrails"]["timezone"] == "UTC" and first["fleet"]["running"] == []
    assert first["approvals"] == [] and first["runs"] == []
    assert fleet(client, alice)["fleet"]["agents"] == first["fleet"]["agents"]   # created once

    freelancer = bearer(signup(client, email="fleet-free@example.com", role="freelancer")["token"])
    assert fleet(client, freelancer)["fleet"]["agents"] == first["fleet"]["agents"]
    assert client.patch("/api/fleet/agents/scout", headers=freelancer, json={"query": "design"}).status_code == 200
    assert agent(fleet(client, freelancer), "scout")["query"] == "design"
    assert agent(fleet(client, alice), "scout")["query"] == ""
    assert client.patch("/api/fleet/agents/scout", headers=alice, json={"query": "python"}).status_code == 200
    assert agent(fleet(client, freelancer), "scout")["query"] == "design"
    assert client.get("/api/fleet").status_code == 401


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #
def test_scout_finds_listings_and_writer_drafts_them_onto_the_bid_pipeline(client, feed, alice):
    ready(client, alice)
    res = start(client, alice, "scout")
    assert res.status_code == 202, res.text
    scout_run = res.json()["run"]
    assert (scout_run["kind"], scout_run["status"], scout_run["trigger"]) == ("scout", "success", "manual")
    assert scout_run["summary"] == "3 new matches from 3 listings" and scout_run["finishedAt"]

    state = fleet(client, alice)
    writer_run = next(r for r in state["runs"] if r["kind"] == "writer")
    assert (writer_run["trigger"], writer_run["status"]) == ("chain", "success")
    assert writer_run["summary"] == "3 proposals ready for your OK"
    assert state["fleet"]["queue"] == [] and sorted(state["fleet"]["seen"]) == ["rok-1", "rok-2", "rok-3"]
    assert state["fleet"]["usage"]["actions"] == 3 and state["fleet"]["running"] == []
    assert agent(state, "scout")["lastStatus"] == "success" and agent(state, "writer")["lastRunAt"]

    approvals = {a["job"]["id"]: a for a in state["approvals"]}
    assert set(approvals) == {"rok-1", "rok-2", "rok-3"}
    assert all(a["kind"] == "proposal" and a["status"] == "pending" for a in approvals.values())
    pipeline = {b["listingId"]: b for b in client.get("/api/bids", headers=alice).json()["bids"]}
    assert {k: b["stage"] for k, b in pipeline.items()} == {"rok-1": "Drafted", "rok-2": "Drafted", "rok-3": "Drafted"}
    assert pipeline["rok-1"]["proposal"] == approvals["rok-1"]["body"]
    assert pipeline["rok-2"]["kind"] == "gig" and pipeline["rok-1"]["url"] == "https://remoteok.com/remote-jobs/1"
    # Chained work happened without the user watching: they are told approvals are waiting.
    notes = run(client, repo.list_for, "notifications", uid(client))
    assert any(n["title"].startswith("Writer:") for n in notes)

    # The next scan finds nothing new, and the writer has nothing to draft.
    again = start(client, alice, "scout").json()["run"]
    assert again["summary"] == "No new matches in 3 listings"
    assert start(client, alice, "writer").json()["run"]["summary"] == "No matches waiting"


def test_a_dry_run_reports_and_changes_nothing(client, feed, alice):
    ready(client, alice)
    before = fleet(client, alice)["fleet"]
    res = start(client, alice, "scout", dryRun=True).json()["run"]
    assert res["dryRun"] is True and res["trigger"] == "dry-run" and res["status"] == "success"
    assert any("Would hand 3 matches to Writer." == s["text"] for s in res["steps"])
    after = fleet(client, alice)
    assert after["fleet"]["queue"] == [] and after["fleet"]["seen"] == [] and after["approvals"] == []
    assert agent(after, "scout").get("lastRunAt") == next(a for a in before["agents"] if a["id"] == "scout").get("lastRunAt")
    assert [r["kind"] for r in after["runs"]] == ["scout"]   # no writer was chained
    assert client.get("/api/bids", headers=alice).json()["bids"] == []


def test_an_agent_runs_once_at_a_time_and_only_when_its_guardrails_allow(client, feed, alice):
    ready(client, alice)
    assert start(client, alice, "nobody").status_code == 404
    assert start(client, alice, "nobody").json()["detail"] == "That agent doesn't exist."

    client.patch("/api/fleet/guardrails", headers=alice, json={"killSwitch": True})
    blocked = start(client, alice, "scout")
    assert (blocked.status_code, blocked.json()["detail"]) == (409, "The kill switch is on.")
    assert start(client, alice, "scout", dryRun=True).status_code == 409
    client.patch("/api/fleet/guardrails", headers=alice, json={"killSwitch": False})

    client.post("/api/fleet/agents/state", headers=alice,
                json={"ids": ["scout"], "state": "stopped", "reason": "Stopped for the client demo."})
    assert start(client, alice, "scout").json()["detail"] == "Stopped for the client demo."
    client.post("/api/fleet/agents/state", headers=alice, json={"ids": "all", "state": "running"})

    # Another instance holds the agent.
    user_id = uid(client)
    run(client, lambda: store.mutate(user_id, lambda s: {"running": {"scout": {"runId": "run-x", "at": model.iso()}}}))
    busy = start(client, alice, "scout")
    assert (busy.status_code, busy.json()["detail"]) == (409, "Scout is already running.")
    assert fleet(client, alice)["fleet"]["running"] == ["scout"]


def test_stop_and_kill_switch_request_cancellation_of_an_active_run(client, alice):
    user_id = uid(client)
    fleet(client, alice)
    claim = {"scout": {"runId": "run-active", "at": model.iso()}}
    run(client, lambda: store.mutate(user_id, lambda s: {"running": claim}))
    stopped = client.post("/api/fleet/agents/state", headers=alice,
                          json={"ids": ["scout"], "state": "stopped"})
    assert stopped.status_code == 200
    assert run(client, store.load, user_id)["running"]["scout"]["stopRequested"] is True
    run(client, lambda: store.mutate(user_id, lambda s: {"running": claim}))
    killed = client.patch("/api/fleet/guardrails", headers=alice, json={"killSwitch": True})
    assert killed.status_code == 200
    assert run(client, store.load, user_id)["running"]["scout"]["stopRequested"] is True


def test_the_daily_cap_stops_drafting(client, feed, alice):
    ready(client, alice)
    client.patch("/api/fleet/guardrails", headers=alice, json={"dailyActionCap": 2})
    start(client, alice, "scout")
    state = fleet(client, alice)
    assert len(state["approvals"]) == 2 and len(state["fleet"]["queue"]) == 1
    capped = start(client, alice, "writer")
    assert (capped.status_code, capped.json()["detail"]) == (409, "Daily cap reached (2 drafts). It resets at midnight.")


def test_three_failed_runs_in_a_row_pause_the_agent_until_resumed(client, alice, monkeypatch):
    ready(client, alice, state="running")

    async def down(self, query, kind):
        return None

    monkeypatch.setattr(service.ServerDeps, "scan", down)
    start(client, alice, "scout", dryRun=True)          # dry runs don't count
    for _ in range(2):
        assert start(client, alice, "scout").json()["run"]["status"] == "error"
    assert agent(fleet(client, alice), "scout")["state"] == "running"
    assert start(client, alice, "scout").json()["run"]["status"] == "error"
    scout = agent(fleet(client, alice), "scout")
    assert scout["state"] == "paused" and scout["stoppedReason"].startswith("Paused after 3 failed runs in a row")
    assert scout["lastError"] == "Job service unreachable"

    resumed = client.patch("/api/fleet/agents/scout", headers=alice, json={"state": "running"}).json()["agent"]
    assert resumed["state"] == "running" and resumed["stoppedReason"] is None and resumed["lastError"] is None


def test_a_run_a_restart_interrupted_is_closed_and_the_agent_released(client, alice):
    user_id = uid(client)
    fleet(client, alice)
    old = model.iso(model.now() - timedelta(minutes=20))
    run(client, lambda: store.add_run(user_id, "run-old", {"agentId": "scout", "agentName": "Scout", "kind": "scout",
                                                           "trigger": "schedule", "dryRun": False, "startedAt": old,
                                                           "status": "running", "summary": "", "steps": [],
                                                           "metrics": {}}))
    run(client, lambda: store.mutate(user_id, lambda s: {"running": {"scout": {"runId": "run-old", "at": old}}}))
    state = fleet(client, alice)
    assert state["fleet"]["running"] == []
    interrupted = next(r for r in state["runs"] if r["id"] == "run-old")
    assert interrupted["status"] == "error" and interrupted["summary"].startswith("Interrupted")
    assert run(client, store.find, user_id)["running"] == {}


# --------------------------------------------------------------------------- #
# Approvals
# --------------------------------------------------------------------------- #
def test_approving_a_proposal_sends_the_edited_text_to_the_pipeline_once(client, feed, alice):
    ready(client, alice)
    start(client, alice, "scout")
    approvals = {a["job"]["id"]: a for a in fleet(client, alice)["approvals"]}
    first, second = approvals["rok-1"], approvals["rok-2"]

    ok = client.post(f"/api/fleet/approvals/{first['id']}", headers=alice,
                     json={"status": "approved", "body": "My edited proposal"})
    assert ok.status_code == 200 and ok.json()["approval"]["status"] == "approved"
    assert ok.json()["approval"]["body"] == "My edited proposal" and ok.json()["approval"]["resolvedAt"]
    twice = client.post(f"/api/fleet/approvals/{first['id']}", headers=alice, json={"status": "rejected"})
    assert (twice.status_code, twice.json()["detail"]) == (409, "This approval was already handled.")

    client.post(f"/api/fleet/approvals/{second['id']}", headers=alice, json={"status": "rejected"})
    pipeline = {b["listingId"]: b for b in client.get("/api/bids", headers=alice).json()["bids"]}
    assert pipeline["rok-1"]["stage"] == "Applied" and pipeline["rok-1"]["proposal"] == "My edited proposal"
    assert pipeline["rok-1"]["submittedAt"]
    assert pipeline["rok-2"]["stage"] == "Drafted"
    saved = run(client, repo.get, "proposals", uid(client), first["proposalId"])
    assert saved["body"] == "My edited proposal"
    state = fleet(client, alice)
    assert state["fleet"]["streak"]["count"] == 1
    assert client.get("/api/fleet/approvals?status=pending", headers=alice).json()["approvals"][0]["job"]["id"] == "rok-3"
    assert client.post("/api/fleet/approvals/ap-missing", headers=alice,
                       json={"status": "approved"}).status_code == 404


def test_the_writer_never_rewrites_a_bid_already_sent(client, feed, alice):
    ready(client, alice)
    client.get("/api/radar/jobs?q=python&kind=all", headers=alice)
    sent = client.post("/api/bids", headers=alice, json={"listingId": "rok-1", "stage": "Applied", "proposal": "Sent"})
    assert sent.status_code == 201
    start(client, alice, "scout")
    pipeline = {b["listingId"]: b for b in client.get("/api/bids", headers=alice).json()["bids"]}
    assert pipeline["rok-1"]["stage"] == "Applied" and pipeline["rok-1"]["proposal"] == "Sent"
    assert pipeline["rok-3"]["stage"] == "Drafted"


def test_the_closer_drafts_replies_and_approving_one_saves_it_on_the_message(client, alice):
    user_id = uid(client)
    client.patch("/api/fleet/guardrails", headers=alice, json=NO_QUIET)
    message = run(client, repo.add_message, user_id, {
        "platform": "Fiverr", "thread_ref": "t-1", "message_ref": "m-1", "sender": "Dana Client",
        "subject": "Logo", "preview": "Can you start Monday?", "body": "Can you start Monday?",
        "deep_link": "", "received_at": "2026-12-17T08:00:00Z", "unread": True, "direction": "inbound"}, "digest-1")
    res = start(client, alice, "closer").json()["run"]
    assert res["summary"] == "1 reply drafted"
    reply = fleet(client, alice)["approvals"][0]
    assert (reply["kind"], reply["messageId"]) == ("reply", message["id"])
    assert start(client, alice, "closer").json()["run"]["summary"] == "Inbox zero"   # it isn't drafted twice

    client.post(f"/api/fleet/approvals/{reply['id']}", headers=alice,
                json={"status": "approved", "body": "Yes, Monday works."})
    stored = run(client, repo.get, "messages", user_id, message["id"])
    assert stored["reply_draft"] == "Yes, Monday works." and stored["unread"] is False


# --------------------------------------------------------------------------- #
# The scheduler
# --------------------------------------------------------------------------- #
def test_the_scheduler_starts_due_agents_and_waits_out_quiet_hours(client, feed, alice):
    user_id = uid(client)
    ready(client, alice)
    client.post("/api/fleet/agents/state", headers=alice, json={"ids": ["scout"], "state": "running"})
    doc = run(client, store.find, user_id)
    assert doc["next_due_at"] is not None          # Scout is due now: it has never run

    result = run(client, service.scheduled_pass)
    assert result["started"] >= 1
    state = fleet(client, alice)
    kinds = {(r["kind"], r["trigger"]) for r in state["runs"]}
    assert ("scout", "schedule") in kinds and ("writer", "chain") in kinds
    due = model.parse(state["fleet"]["nextDueAt"])
    assert due > model.now() + timedelta(minutes=50)    # Scout runs hourly; the rest are paused

    # Quiet hours in the user's own time zone hold the next run until they end.
    client.patch("/api/fleet/guardrails", headers=alice, json={
        "timezone": "Asia/Dhaka", "quietHours": {"enabled": True, "start": "00:00", "end": "23:59"}})
    later = model.now() + timedelta(hours=2)
    assert run(client, service.scheduled_pass, later)["started"] == 0
    held = model.parse(fleet(client, alice)["fleet"]["nextDueAt"])
    assert held.astimezone(model.zone("Asia/Dhaka")).strftime("%H:%M") == "23:59"


def test_freelancer_schedule_runs_without_browser_and_stays_in_its_account(client, feed, alice):
    freelancer_email = "fleet-freelancer-schedule@example.com"
    freelancer = bearer(signup(client, email=freelancer_email, role="freelancer")["token"])
    ready(client, freelancer)
    assert client.post("/api/fleet/agents/state", headers=freelancer,
                       json={"ids": ["scout"], "state": "running"}).status_code == 200

    # The scheduler uses stored account state. No browser request starts this run.
    assert run(client, service.scheduled_pass)["started"] >= 1
    own_runs = fleet(client, freelancer)["runs"]
    assert any(r["kind"] == "scout" and r["trigger"] == "schedule" for r in own_runs)
    assert fleet(client, alice)["runs"] == []
    freelancer_id = uid(client, freelancer_email)
    assert all(r["user_id"] == freelancer_id for r in run(client, store.list_runs, freelancer_id))


def test_the_scheduler_leaves_accounts_that_cannot_use_the_fleet(client, alice):
    user_id = uid(client)
    ready(client, alice)
    client.post("/api/fleet/agents/state", headers=alice, json={"ids": ["scout"], "state": "running"})
    run(client, lambda: db.update_user("fleet-alice@example.com", {"deletion_scheduled_for": datetime.now(timezone.utc) + timedelta(days=14)}))
    assert run(client, service.scheduled_pass)["started"] == 0
    assert run(client, store.find, user_id)["next_due_at"] is None
    assert run(client, store.list_runs, user_id) == []


# --------------------------------------------------------------------------- #
# Agents and guardrails
# --------------------------------------------------------------------------- #
def test_agents_are_validated_capped_and_removed_with_their_pending_approvals(client, feed, alice):
    bad = client.post("/api/fleet/agents", headers=alice, json={"kind": "scout", "name": "X", "lastRunAt": "now"})
    assert bad.status_code == 422
    assert client.patch("/api/fleet/agents/scout", headers=alice, json={"perRunLimit": 99}).status_code == 422
    assert client.patch("/api/fleet/guardrails", headers=alice, json={"timezone": "Mars/Base"}).status_code == 422

    made = client.post("/api/fleet/agents", headers=alice, json={"kind": "scout", "name": "Gig Scout", "scanKind": "gig"})
    assert made.status_code == 201
    new = made.json()["agent"]
    assert new["state"] == "paused" and new["scanKind"] == "gig" and new["perRunLimit"] == 3
    copy = client.post(f"/api/fleet/agents/{new['id']}/duplicate", headers=alice).json()["agent"]
    assert copy["name"] == "Gig Scout copy" and copy["id"] != new["id"]
    for i in range(model.MAX_AGENTS - 7):
        assert client.post("/api/fleet/agents", headers=alice, json={"kind": "keeper", "name": f"K{i}"}).status_code == 201
    full = client.post("/api/fleet/agents", headers=alice, json={"kind": "keeper", "name": "One more"})
    assert (full.status_code, full.json()["detail"]) == (409, "A fleet can have up to 20 agents.")

    ready(client, alice)
    start(client, alice, "scout")
    assert len(fleet(client, alice)["approvals"]) == 3
    assert client.delete("/api/fleet/agents/writer", headers=alice).json() == {"ok": True}
    assert fleet(client, alice)["approvals"] == []
    assert client.delete("/api/fleet/agents/writer", headers=alice).status_code == 404


def test_visits_chat_clearing_and_reset(client, feed, alice):
    first = client.post("/api/fleet/visit", headers=alice).json()
    assert first["prevVisitAt"] == "" and first["fleet"]["lastVisitAt"]
    assert client.post("/api/fleet/visit", headers=alice).json()["prevVisitAt"] == first["fleet"]["lastVisitAt"]
    said = client.post("/api/fleet/chat", headers=alice, json={"from": "user", "text": "pause the scout"})
    assert said.status_code == 201 and said.json()["message"]["from"] == "user"
    assert client.patch("/api/fleet", headers=alice, json={"setupDismissed": True}).json()["fleet"]["setupDismissed"]

    ready(client, alice)
    start(client, alice, "scout")
    assert client.delete("/api/fleet/runs", headers=alice).json()["removed"] == 2
    start(client, alice, "scout")
    client.patch("/api/fleet/guardrails", headers=alice, json={"timezone": "Asia/Dhaka"})
    reset = client.post("/api/fleet/reset", headers=alice).json()
    assert reset["runs"] == [] and reset["approvals"] == []
    assert reset["fleet"]["chat"] == [] and reset["fleet"]["streak"]["count"] == 1
    assert reset["fleet"]["guardrails"]["timezone"] == "Asia/Dhaka"
    assert agent(reset, "writer")["state"] == "paused"


# --------------------------------------------------------------------------- #
# Moving the browser's fleet to the server
# --------------------------------------------------------------------------- #
def test_the_browser_fleet_moves_across_once_with_every_field_checked(client, alice):
    slice_ = {
        "v": 1,
        "agents": [
            {"id": "scout", "kind": "scout", "name": "My Scout", "state": "running", "autonomy": "approve",
             "schedule": "1h", "query": "react", "lastRunAt": "2026-12-16T10:00:00.000Z", "lastStatus": "success",
             "createdAt": "2026-12-01T00:00:00.000Z", "secret": "dropped"},
            {"id": "bad", "kind": "hacker", "name": "Nope"},
            {"id": "scout", "kind": "writer", "name": "Duplicate id"},
        ],
        "guardrails": {"killSwitch": False, "dailyActionCap": 99999, "minMatch": 55, "timezone": "Mars/Base",
                       "quietHours": {"enabled": True, "start": "22:00", "end": "06:00"}},
        "queue": [{"id": "rok-9", "title": "Old match", "url": "javascript:alert(1)", "matchScore": 80,
                   "status": "new", "description": "x" * 5000}],
        "seen": ["rok-9", 42],
        "usage": {"day": "2026-12-16", "actions": 4},
        "streak": {"count": 3, "lastDay": "2026-12-16"},
        "chat": [{"id": "m1", "from": "copilot", "text": "Hi"}, {"from": "system", "text": "dropped"}],
        "approvals": [{"id": "a1", "kind": "proposal", "agentId": "writer", "agentName": "Writer", "title": "Old match",
                       "subtitle": "", "body": "Draft", "status": "pending", "createdAt": "2026-12-16T10:00:00.000Z",
                       "job": {"id": "rok-9", "title": "Old match", "url": "https://remoteok.com/remote-jobs/9"}},
                      {"kind": "bogus"}],
        "runs": [{"id": "r1", "agentId": "scout", "agentName": "My Scout", "kind": "scout", "trigger": "schedule",
                  "dryRun": False, "startedAt": "2026-12-16T10:00:00.000Z", "status": "running", "summary": "",
                  "steps": [{"at": "2026-12-16T10:00:00.000Z", "text": "Searching", "tone": "info"}],
                  "metrics": {}}],
        "setupDismissed": True,
    }
    res = client.post("/api/fleet/import", headers=alice, json={"fleet": slice_})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["imported"] == {"agents": 1, "approvals": 1, "runs": 1}
    fleet_ = body["fleet"]
    assert [(a["id"], a["name"], a["query"]) for a in fleet_["agents"]] == [("scout", "My Scout", "react")]
    assert "secret" not in fleet_["agents"][0] and fleet_["agents"][0]["lastRunAt"] == "2026-12-16T10:00:00.000Z"
    g = fleet_["guardrails"]
    assert (g["dailyActionCap"], g["minMatch"], g["timezone"]) == (30, 55, "UTC")
    assert g["quietHours"] == {"enabled": True, "start": "22:00", "end": "06:00"}
    assert len(fleet_["queue"][0]["description"]) == model.DESC_CHARS and fleet_["seen"] == ["rok-9"]
    assert fleet_["streak"] == {"count": 3, "lastDay": "2026-12-16"} and fleet_["setupDismissed"] is True
    assert [m["from"] for m in fleet_["chat"]] == ["copilot"]
    assert body["approvals"][0]["status"] == "pending" and body["approvals"][0]["job"]["id"] == "rok-9"
    assert body["runs"][0]["status"] == "error" and body["runs"][0]["summary"].startswith("Interrupted")

    again = client.post("/api/fleet/import", headers=alice, json={"fleet": slice_})
    assert (again.status_code, again.json()["detail"]) == (409, "Your fleet is already on the server.")

    # Approving the imported draft tracks the listing, with its link checked like any other.
    client.post(f"/api/fleet/approvals/{body['approvals'][0]['id']}", headers=alice, json={"status": "approved"})
    tracked = client.get("/api/bids", headers=alice).json()["bids"]
    assert [(b["listingId"], b["stage"], b["url"]) for b in tracked] == [
        ("rok-9", "Applied", "https://remoteok.com/remote-jobs/9")]


def test_an_empty_or_broken_slice_still_moves_across_with_the_defaults(client, alice):
    res = client.post("/api/fleet/import", headers=alice, json={"fleet": {"agents": "nope", "guardrails": []}})
    assert res.status_code == 201
    assert [a["id"] for a in res.json()["fleet"]["agents"]] == ["scout", "writer", "applier", "closer", "keeper"]


# --------------------------------------------------------------------------- #
# Time zones, export and deletion
# --------------------------------------------------------------------------- #
def test_quiet_hours_and_the_day_follow_the_users_time_zone():
    g = {**model.DEFAULT_GUARDRAILS, "timezone": "Asia/Dhaka"}          # UTC+6
    at = datetime(2026, 12, 17, 18, 30, tzinfo=timezone.utc)            # 00:30 in Dhaka
    assert model.in_quiet_hours(g, at) and not model.in_quiet_hours({**g, "timezone": "UTC"}, at)
    assert model.day_key(g, at) == "2026-12-18" and model.day_key({**g, "timezone": "UTC"}, at) == "2026-12-17"
    assert model.quiet_end_after(g, at) == datetime(2026, 12, 18, 1, 0, tzinfo=timezone.utc)   # 07:00 Dhaka


def test_the_fleet_is_exported_and_deleted_with_the_account(client, feed, alice):
    ready(client, alice)
    start(client, alice, "scout")
    exported = client.post("/api/me/export", headers=alice, json={"password": "correct-horse"}).json()["records"]
    assert len(exported["fleet_states"]) == 1 and len(exported["fleet_runs"]) == 2
    assert len(exported["fleet_approvals"]) == 3
    doc = run(client, db.find_user, "fleet-alice@example.com")
    plan = run(client, datarights.plan_deletion, doc)["willDelete"]
    assert (plan["fleet_states"], plan["fleet_runs"], plan["fleet_approvals"]) == (1, 2, 3)
    run(client, datarights.execute_deletion, doc)
    for coll in (store.states, store.runs, store.approvals):
        assert run(client, coll.count, {"user_id": doc["id"]}) == 0
    assert run(client, bids.bids.count, {"user_id": doc["id"]}) == 0
