"""The agency Settings values the server acts on (app/agency_settings.py).

Job Radar alerts follow each account's match threshold, minimum client budget and "New matching jobs" switch. New
inbox messages alert only with "Proposal replies" on. Values the server can't use are refused when saved."""
import pytest

from conftest import bearer, run, signup
from app import agency_settings as prefs, jobs, repo, seed
from app.config import get_settings


def gig(**over):
    return {"kind": "gig", "currency": "USD", "budget": 300, **over}


def test_only_a_known_us_dollar_gig_budget_can_be_below_the_floor():
    assert prefs.below_floor(gig(), 500)
    assert not prefs.below_floor(gig(budget=500), 500)
    assert not prefs.below_floor(gig(), 0)
    assert not prefs.below_floor(gig(rateType="hourly"), 500)
    assert not prefs.below_floor(gig(currency="INR"), 500)
    assert not prefs.below_floor(gig(currency=None), 500)
    assert not prefs.below_floor(gig(kind="job"), 500)
    assert not prefs.below_floor(gig(budget=None), 500)


def test_unsaved_or_broken_values_fall_back_to_what_the_page_shows():
    assert prefs.match_threshold({}) == 80
    assert prefs.budget_floor({}, "admin") == 500
    # Freelancers don't have the page: no budget floor unless they saved one.
    assert prefs.budget_floor({}, "freelancer") == 0
    assert prefs.budget_floor({"budgetFloor": 250}, "freelancer") == 250
    # A value stored before the server checked it falls back too.
    assert prefs.match_threshold({"matchThreshold": "abc"}) == 80
    assert prefs.budget_floor({"budgetFloor": True}, "admin") == 500
    assert prefs.wants({}, "newJob") and prefs.wants({"notifications": {"newJob": True}}, "newJob")
    assert not prefs.wants({"notifications": {"newJob": False}}, "newJob")
    assert prefs.wants({"notifications": "broken"}, "newJob")


# --------------------------------------------------------------------------- #
# Job Radar alerts
# --------------------------------------------------------------------------- #
ROWS = [
    {"id": "j-90", "title": "React dashboard", "matchScore": 90},
    {"id": "j-70", "title": "React landing page", "matchScore": 70},
    {"id": "j-small", "title": "React bug fix", "matchScore": 95, "kind": "gig", "budget": 200, "currency": "USD"},
    {"id": "j-hourly", "title": "React hourly work", "matchScore": 95, "kind": "gig", "budget": 40, "currency": "USD",
     "rateType": "hourly"},
]


@pytest.fixture
def feed(monkeypatch):
    async def fake_radar_jobs(q, limit, kind, user):
        rows = [dict(r, source="Test", url=f"https://x.test/{r['id']}") for r in ROWS]
        return {"jobs": rows if q else [], "total": len(ROWS), "fetchedAt": "2026-12-22T00:00:00Z"}

    from app.routers import radar
    monkeypatch.setattr(radar, "radar_jobs", fake_radar_jobs)


def account(client, email, role="admin", **values):
    """A new account with React skills and these saved settings. Returns (user id, auth headers)."""
    made = signup(client, email=email, role=role)
    uid = made["user"]["id"]
    run(client, lambda: repo.update_settings_doc(uid, {"skillProfile": ["react"], **values}, seed.SETTINGS))
    return uid, bearer(made["token"])


def alerts(client, uid):
    rows = run(client, lambda: repo.list_for("notifications", uid, limit=50))
    prefix = "Strong job match: "
    return sorted(n["title"][len(prefix):] for n in rows if n["title"].startswith(prefix))


def test_radar_alerts_follow_each_agency_threshold_budget_and_switch(client, feed):
    default, _ = account(client, "default@agency.test")
    loose, _ = account(client, "loose@agency.test", matchThreshold=65, budgetFloor=0)
    muted, _ = account(client, "muted@agency.test", notifications={"newJob": False, "proposalReply": True})

    result = run(client, jobs.radar_scan)
    # 80% and $500: the $200 gig is skipped; an hourly rate isn't compared with a budget.
    assert alerts(client, default) == ["React dashboard", "React hourly work"]
    assert alerts(client, loose) == ["React bug fix", "React dashboard", "React hourly work", "React landing page"]
    assert alerts(client, muted) == []
    assert result["users"] == 2 and result["notified"] == 6


def test_a_raised_threshold_alerts_only_later_matches_that_reach_it(client, feed):
    uid, headers = account(client, "strict@agency.test", matchThreshold=92, budgetFloor=0)
    run(client, jobs.radar_scan)
    assert alerts(client, uid) == ["React bug fix", "React hourly work"]
    # Lowering it through Settings alerts the match that now qualifies, and nothing twice.
    assert client.patch("/api/settings", headers=headers, json={"matchThreshold": 85}).status_code == 200
    run(client, jobs.radar_scan)
    assert alerts(client, uid) == ["React bug fix", "React dashboard", "React hourly work"]


def test_a_freelancer_with_nothing_saved_gets_the_same_alerts_as_before(client, feed):
    uid, _ = account(client, "fay@free.test", role="freelancer")
    run(client, jobs.radar_scan)
    assert alerts(client, uid) == ["React bug fix", "React dashboard", "React hourly work"]


# --------------------------------------------------------------------------- #
# Inbox alerts
# --------------------------------------------------------------------------- #
HOOK = {"Authorization": "Bearer test-webhook-secret"}


def test_proposal_replies_switch_controls_the_new_message_alert_but_keeps_the_message(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "inbound_email_domain", "in.example.test")
    monkeypatch.setattr(settings, "inbound_email_webhook_secret", "test-webhook-secret")
    monkeypatch.setattr(settings, "inbound_email_platforms", "Upwork,Fiverr")
    headers = bearer(signup(client, email="maya@agency.test", role="admin")["token"])
    address = client.get("/api/inbox/address", headers=headers).json()["address"]

    def message(message_id):
        return {"To": address, "From": "Upwork <donotreply@upwork.com>", "Subject": "New message from a client",
                "HtmlBody": "<p>Thanks for your proposal. Can we talk tomorrow?</p>", "TextBody": "",
                "MessageID": message_id}

    def message_alerts():
        return [n for n in client.get("/api/notifications", headers=headers).json() if n["title"] == "New Upwork message"]

    assert client.patch("/api/settings", headers=headers, json={"notifications": {"proposalReply": False}}).status_code == 200
    assert client.post("/api/inbox/inbound", headers=HOOK, json=message("<m1@example.test>")).json()["accepted"] is True
    assert message_alerts() == []
    assert len(client.get("/api/conversations", headers=headers).json()) == 1

    assert client.patch("/api/settings", headers=headers, json={"notifications": {"proposalReply": True}}).status_code == 200
    client.post("/api/inbox/inbound", headers=HOOK, json=message("<m2@example.test>"))
    assert len(message_alerts()) == 1


# --------------------------------------------------------------------------- #
# Saving
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("body, says", [
    ({"matchThreshold": 101}, "match threshold must be a number from 0 to 100"),
    ({"matchThreshold": "80"}, "match threshold must be a number from 0 to 100"),
    ({"matchThreshold": None}, "match threshold must be a number from 0 to 100"),
    ({"budgetFloor": -1}, "minimum client budget must be a number"),
    ({"budgetFloor": True}, "minimum client budget must be a number"),
    ({"notifications": {"newJob": "yes"}}, "must be on or off"),
    ({"notifications": {"digest": "hourly"}}, "digest must be"),
    ({"notifications": ["newJob"]}, "set of on and off switches"),
])
def test_values_the_server_cannot_use_are_refused(client, body, says):
    headers = bearer(signup(client, email="v@agency.test", role="admin")["token"])
    res = client.patch("/api/settings", headers=headers, json=body)
    assert res.status_code == 422 and says in res.json()["detail"]
    saved = client.get("/api/settings", headers=headers).json()
    assert saved["matchThreshold"] == 80 and saved["budgetFloor"] == 500


def test_good_values_are_saved_as_sent(client):
    headers = bearer(signup(client, email="ok@agency.test", role="admin")["token"])
    body = {"matchThreshold": 72.5, "budgetFloor": 0,
            "notifications": {"newJob": False, "proposalReply": True, "digest": "weekly", "extra": "kept"}}
    assert client.patch("/api/settings", headers=headers, json=body).status_code == 200
    saved = client.get("/api/settings", headers=headers).json()
    assert {k: saved[k] for k in body} == body
