"""In-process background jobs (app/scheduler.py): leases, schedule, error isolation, status, and the Radar scan's
account filter (app/jobs.py)."""
import asyncio
from datetime import timedelta

import pytest

from conftest import bearer, run, signup
from app import db, jobs, records, repo, scheduler, seed
from app.config import get_settings


@pytest.fixture
def temp_jobs():
    """Register throwaway jobs for one test and restore the real set afterwards."""
    before = scheduler.registered()
    yield
    scheduler._JOBS.clear()
    scheduler._JOBS.update(before)


def test_the_built_in_jobs_are_registered():
    names = set(scheduler.registered())
    assert {"radar_scan", "email_sync", "order_sync", "capital_jobs", "token_sync"} <= names
    # The credit, fleet and deletion loops have their own runners; registering them here would run them twice.
    assert not names & {"credit_jobs", "fleet", "deletions"}


def test_runner_is_started_with_the_app_outside_tests_and_can_be_switched_off():
    import inspect
    from app import main
    from app.config import Settings
    assert Settings().jobs_runner is True
    src = inspect.getsource(main.startup)
    assert "jobs_runner" in src and "scheduler.run_forever" in src and 'environment != "test"' in src


def test_a_due_job_runs_once_and_waits_for_its_interval(client, temp_jobs):
    calls = []

    async def work():
        calls.append(1)
        return {"seen": 3, "rows": [1, 2, 3]}

    scheduler.register("t_once", 600, work)
    start = records.now()
    first = run(client, lambda: scheduler.run_job("t_once", now=start))
    assert first["last_status"] == "ok" and first["runs"] == 1 and first["last_result"] == {"seen": 3, "rows": 3}
    assert first["lease_until"] is None
    # Not due again until the interval has passed.
    assert run(client, lambda: scheduler.run_job("t_once", now=start + timedelta(seconds=300))) is None
    again = run(client, lambda: scheduler.run_job("t_once", now=start + timedelta(seconds=601)))
    assert again["runs"] == 2 and len(calls) == 2


def test_a_held_lease_keeps_other_instances_out_until_it_expires(client, temp_jobs, monkeypatch):
    calls = []

    async def work():
        calls.append(1)
        return {}

    job = scheduler.register("t_lease", 60, work, timeout_seconds=120)
    start = records.now()
    # Another instance took the lease and is still running.
    run(client, lambda: scheduler._acquire(job, start, due_only=True))
    monkeypatch.setattr(scheduler, "INSTANCE", "other-instance")
    assert run(client, lambda: scheduler.run_job("t_lease", due_only=False, now=start + timedelta(seconds=30))) is None
    assert calls == []
    # The holder crashed: once the lease expires, another instance takes the job over.
    late = start + timedelta(seconds=120 + scheduler.LEASE_MARGIN_SECONDS + 1)
    taken = run(client, lambda: scheduler.run_job("t_lease", now=late))
    assert taken["last_status"] == "ok" and taken["holder"] == "other-instance" and calls == [1]


def test_two_instances_racing_for_a_lease_only_one_wins(client, temp_jobs):
    job = scheduler.register("t_race", 60, lambda: asyncio.sleep(0))
    now = records.now()

    async def race():
        return await asyncio.gather(*(scheduler._acquire(job, now, due_only=True) for _ in range(5)))

    won = [r for r in run(client, race) if r is not None]
    assert len(won) == 1


def test_a_failing_job_is_recorded_and_does_not_raise(client, temp_jobs):
    async def boom():
        raise RuntimeError("provider down")

    scheduler.register("t_boom", 60, boom)
    now = records.now()
    rec = run(client, lambda: scheduler.run_job("t_boom", now=now))
    assert rec["last_status"] == "error" and rec["last_error"] == "RuntimeError: provider down"
    assert rec["failures"] == 1 and rec["consecutive_failures"] == 1
    rec = run(client, lambda: scheduler.run_job("t_boom", now=now + timedelta(seconds=61)))
    assert rec["consecutive_failures"] == 2
    scheduler.register("t_boom", 60, lambda: asyncio.sleep(0, result={"ok": True}))
    rec = run(client, lambda: scheduler.run_job("t_boom", now=now + timedelta(seconds=122)))
    assert rec["last_status"] == "ok" and rec["consecutive_failures"] == 0 and rec["failures"] == 2
    assert rec["last_error"] is None


def test_a_job_that_overruns_its_timeout_is_stopped_and_recorded(client, temp_jobs):
    async def slow():
        await asyncio.sleep(5)

    scheduler.register("t_slow", 60, slow, timeout_seconds=1)
    rec = run(client, lambda: scheduler.run_job("t_slow"))
    assert rec["last_status"] == "error" and "Timed out" in rec["last_error"] and rec["lease_until"] is None


def test_the_loop_keeps_running_other_jobs_when_one_fails(client, temp_jobs, monkeypatch):
    seen = []

    async def good():
        seen.append("good")

    async def bad():
        seen.append("bad")
        raise ValueError("nope")

    scheduler._JOBS.clear()
    scheduler.register("t_good", 1, good, jitter_seconds=0)
    scheduler.register("t_bad", 1, bad, jitter_seconds=0)
    monkeypatch.setattr(scheduler, "POLL_SECONDS", 0)

    async def go():
        task = asyncio.create_task(scheduler.run_forever())
        for _ in range(200):
            await asyncio.sleep(0.01)
            if "good" in seen and "bad" in seen:
                break
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    run(client, go)
    assert "good" in seen and "bad" in seen


def test_disabled_jobs_are_skipped_by_the_runner(client, temp_jobs, monkeypatch):
    seen = []

    async def work():
        seen.append(1)

    scheduler._JOBS.clear()
    scheduler.register("t_off", 1, work, jitter_seconds=0)
    monkeypatch.setattr(get_settings(), "jobs_disabled", "t_off, other")
    monkeypatch.setattr(scheduler, "POLL_SECONDS", 0)

    async def go():
        task = asyncio.create_task(scheduler.run_forever())
        await asyncio.sleep(0.05)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    run(client, go)
    assert seen == []


def test_status_endpoint_is_owner_only(client, temp_jobs):
    async def work():
        return {"notified": 2}

    scheduler.register("t_status", 900, work, description="A test job.")
    run(client, lambda: scheduler.run_job("t_status"))
    member = bearer(signup(client, email="member@example.com")["token"])
    assert client.get("/api/system/jobs", headers=member).status_code == 403
    assert client.get("/api/system/jobs").status_code == 401
    owner = bearer(signup(client, email="owner@example.com")["token"])
    res = client.get("/api/system/jobs", headers=owner)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["runner"] is False      # tests never start it
    rows = {r["name"]: r for r in body["jobs"]}
    assert {"radar_scan", "order_sync", "t_status"} <= set(rows)
    row = rows["t_status"]
    assert row["lastStatus"] == "ok" and row["lastResult"] == {"notified": 2} and row["runs"] == 1
    assert row["intervalSeconds"] == 900 and row["running"] is False and row["nextRunAt"] and row["enabled"]
    assert rows["radar_scan"]["lastStatus"] == "never" and rows["radar_scan"]["runs"] == 0


def test_arq_wrappers_run_through_the_same_lease(client, temp_jobs, monkeypatch):
    pytest.importorskip("arq")
    monkeypatch.setattr(get_settings(), "redis_url", "redis://localhost:6379/0")
    import importlib
    from app import queue
    importlib.reload(queue)
    calls = []

    async def work():
        calls.append(1)
        return {"accounts": 0}

    scheduler.register("order_sync", 900, work)
    first = run(client, lambda: queue.scheduled_order_sync({}))
    assert first["status"] == "ok" and first["result"] == {"accounts": 0}
    # arq owns the timing: the next cron tick runs it again even inside the interval.
    run(client, lambda: queue.scheduled_order_sync({}))
    assert len(calls) == 2


# --------------------------------------------------------------------------- #
# Radar scan: who gets alerts
# --------------------------------------------------------------------------- #
def test_radar_scan_only_alerts_accounts_that_can_use_radar(client, monkeypatch):
    agency = signup(client, email="agency@example.com", role="admin")
    freelancer = signup(client, email="free@example.com", role="freelancer", name="Fay")
    investor_doc = run(client, lambda: db.create_user("Ivy", "investor@example.com", "x" * 20, "investor", None))
    leaving = signup(client, email="leaving@example.com", role="freelancer", name="Lee")
    run(client, lambda: db.update_user("leaving@example.com", {"deletion_scheduled_for": "2099-01-01T00:00:00Z"}))
    ids = [agency["user"]["id"], freelancer["user"]["id"], investor_doc["id"], leaving["user"]["id"]]
    for uid in ids:
        run(client, lambda uid=uid: repo.update_settings_doc(uid, {"skillProfile": ["react"]}, seed.SETTINGS))
    run(client, lambda: repo.update_settings_doc(agency["user"]["id"], {"radarDismissed": ["job-2"]}, seed.SETTINGS))

    asked_for = []

    async def fake_radar_jobs(q, limit, kind, user):
        asked_for.append(user["id"])
        rows = [{"id": "job-1", "title": "React app", "matchScore": 92, "source": "Test", "url": "https://x.test/1"},
                {"id": "job-2", "title": "React site", "matchScore": 85, "source": "Test", "url": "https://x.test/2"}]
        return {"jobs": rows if q else [], "total": 2, "fetchedAt": "2026-12-19T00:00:00Z"}

    from app.routers import radar
    monkeypatch.setattr(radar, "radar_jobs", fake_radar_jobs)
    result = run(client, jobs.radar_scan)
    assert result["users"] == 2 and result["skipped"] == 2
    assert set(asked_for) - {"scheduler"} == {agency["user"]["id"], freelancer["user"]["id"]}
    # Dismissed listings are not alerted.
    assert result["notified"] == 3

    async def titles(uid):
        return [n["title"] for n in await repo.list_for("notifications", uid, limit=50)]

    assert run(client, lambda: titles(investor_doc["id"])) == []
    assert run(client, lambda: titles(leaving["user"]["id"])) == []
    assert sorted(t for t in run(client, lambda: titles(agency["user"]["id"])) if t.startswith("Strong")) == \
        ["Strong job match: React app"]
    # A second scan does not repeat alerts.
    assert run(client, jobs.radar_scan)["notified"] == 0


@pytest.mark.parametrize("name", ["stripe_event_replay", "circle_transfer_poll", "payment_reminders", "verification_retention"])
def test_provider_and_reminder_jobs_are_registered_and_harmless_without_credentials(client, name):
    """Wired from payments, Circle, pay-link reminders and verification retention: each runs cleanly with no
    Stripe or Circle keys (a no-op), so switching the runner on before credentials exist is safe."""
    assert name in scheduler.registered()
    rec = run(client, lambda: scheduler.run_job(name, due_only=False, now=records.now()))
    assert rec["last_status"] == "ok", rec.get("last_error")


def test_production_holds_the_backlog_jobs_until_told_otherwise(monkeypatch):
    from app import scheduler
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "jobs_disabled", None)
    monkeypatch.setattr(get_settings(), "environment", "production")
    assert scheduler.disabled_jobs() == {"capital_jobs", "order_sync", "radar_scan"}
    monkeypatch.setattr(get_settings(), "jobs_disabled", "")
    assert scheduler.disabled_jobs() == set()
