"""Automation engine — per-user job queue + human-in-the-loop approval.

This is the control plane for the Automation Worker (see /worker). The main app
never drives a browser itself; it enqueues jobs, tracks their state, and gates
every outbound step behind human approval.

Flow:
  POST /automation/jobs              -> enqueue a job (runs dry: prepares, then pauses)
  GET  /automation/jobs              -> the user's jobs (newest first)
  POST /automation/jobs/{id}/approve -> human approves -> worker finishes the outbound step
  POST /automation/jobs/{id}/cancel
  GET  /automation/status            -> which engine this user's jobs run on

Engines:
  worker      the real browser worker (WORKER_URL + WORKER_KEY). It drives one
              shared browser, not per-user sessions, so until users connect their
              own accounts (PLAN.md Phase 3) only platform owners can use it.
  simulation  a scripted step log, labelled as such — nothing is sent.

A real auto_apply uses one of the user's daily bid slots and spends one bid credit on approval; both come back if
it fails. Given a bidId (app/bids.py), the job sends that radar bid: the bid's listing is the job's link, the user's
bid rules apply, the bid is sent at most once, and a completed real send marks it Applied. A simulated run never
changes the bid.
"""
import asyncio
import logging
import time
from weakref import WeakValueDictionary
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from .. import bids, repo, urlsafety
from ..auth import current_user, is_owner
from ..config import get_settings

log = logging.getLogger("autopilot.automation")
router = APIRouter(tags=["automation"])
_create_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


def _create_lock(user_id: str) -> asyncio.Lock:
    lock = _create_locks.get(user_id)
    if lock is None:
        lock = asyncio.Lock()
        _create_locks[user_id] = lock
    return lock

_PLANS = {
    "auto_apply": ["Open the job posting", "Read the application form", "Fill your details",
                   "Attach resume / portfolio", "Answer screening questions", "Submit the application"],
    "post_gig": ["Open the gig form", "Fill title, description, packages", "Add tags & FAQ", "Publish the gig"],
    "send_message": ["Open the thread", "Compose the reply", "Send the message"],
    "custom": ["Plan the task", "Execute browser actions", "Complete the final action"],
}
_OUTBOUND_VERB = {"auto_apply": "Submit the application", "post_gig": "Publish the gig",
                  "send_message": "Send the message", "custom": "Complete the final action"}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _worker_for(user: dict) -> str | None:
    """The worker URL this user's jobs may use, or None for simulation."""
    s = get_settings()
    if not s.worker_url or not is_owner(user):
        return None
    if not s.worker_key:
        log.error("WORKER_URL is set but WORKER_KEY isn't — refusing to call an unauthenticated worker.")
        return None
    return s.worker_url.rstrip("/")


async def _call_worker(url: str, payload: dict) -> dict | None:
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(f"{url}/run", json=payload, headers={"X-Worker-Key": get_settings().worker_key})
            r.raise_for_status()
            return r.json()
    except Exception:
        log.exception("Worker call failed for job %s", payload.get("job_id"))
        return None


_WORKER_DOWN = {
    "status": "failed",
    "steps": [{"step": "Contact the automation worker", "status": "failed",
               "detail": "The worker didn't respond — nothing was done."}],
}


def _simulate(kind: str, dry_run: bool) -> dict:
    plan = _PLANS.get(kind, _PLANS["custom"])
    steps = []
    for label in plan:
        is_outbound = label == _OUTBOUND_VERB.get(kind)
        if is_outbound and dry_run:
            steps.append({"step": label, "status": "paused", "detail": "Awaiting your approval."})
            return {"status": "needs_approval", "steps": steps, "engine": "simulation"}
        steps.append({"step": label, "status": "done"})
    return {"status": "completed", "steps": steps, "engine": "simulation"}


async def _open_count(uid: str) -> int:
    return sum(1 for j in await repo.list_for("automation_jobs", uid, limit=MAX_OPEN_JOBS + 50)
               if j.get("status") in ("running", "needs_approval"))


def _age_seconds(iso: str) -> float:
    try:
        return (datetime.now(timezone.utc) - datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)).total_seconds()
    except (TypeError, ValueError):
        return 0.0


async def _recover_stuck(uid: str) -> int:
    """Fail jobs left 'running' by a crashed request and give back any bid credit they took.
    The status flip is an atomic compare-and-set, so the refund happens exactly once even if two
    requests recover the same job."""
    recovered = 0
    for j in await repo.list_for("automation_jobs", uid, limit=100):
        if j.get("status") != "running" or _age_seconds(j.get("updatedAt", "")) < STUCK_AFTER_SECONDS:
            continue
        won = await repo.update("automation_jobs", uid, j["id"], {
            "status": "failed", "updatedAt": _now(),
            "steps": [*j.get("steps", []), {"step": "Recovered", "status": "failed",
                                            "detail": "The job stopped responding and was closed. Nothing was sent."}],
        }, expect={"status": "running", "updatedAt": j.get("updatedAt")})
        if won:
            recovered += 1
            if j.get("creditCharged"):
                await repo.refund_credit(uid, "bid")
            if j.get("slotDay"):
                await bids.release_daily_slot(uid, j["slotDay"])
    return recovered


@router.get("/automation/status")
async def status(user: dict = Depends(current_user)):
    url = _worker_for(user)
    if not url:
        note = ("Jobs are simulated until you connect your own accounts — nothing is sent."
                if get_settings().worker_url else
                "Set WORKER_URL and WORKER_KEY to run real browser automation.")
        return {"workerConfigured": False, "engine": "simulation", "note": note}
    engine = "unknown"
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            engine = (await client.get(f"{url}/health")).json().get("engine", "unknown")
    except Exception:
        engine = "unreachable"
    return {"workerConfigured": True, "engine": engine}


@router.get("/automation/jobs")
async def list_jobs(user: dict = Depends(current_user)):
    await _recover_stuck(user["id"])
    return await repo.list_for("automation_jobs", user["id"])


# What the worker may be told, per kind. Anything else is refused rather than passed through to a browser agent.
_FIELDS = {
    # The first group is what the website sends today (components/radar/job-apply.tsx, components/gigs/gig-apply.tsx).
    "auto_apply": {"proposal": "text", "bidAmount": "number", "rateType": "short", "deliveryDays": "number",
                   "milestones": "milestones", "company": "short", "skills": "list", "profile": "object", "answers": "answers",
                   "coverLetter": "text", "rate": "number", "resumeUrl": "url", "portfolioUrl": "url", "availability": "short"},
    "post_gig": {"gigTitle": "short", "description": "text", "price": "number", "tags": "list", "deliveryDays": "number"},
    "send_message": {"message": "text", "threadUrl": "url"},
    "custom": {"notes": "text", "targetUrl": "url"},
}
_KINDS = set(_FIELDS)
MAX_OPEN_JOBS = 20              # running + awaiting approval, per user
STUCK_AFTER_SECONDS = 600       # a job still "running" after this long is presumed dead
MAX_FIELDS_CHARS = 60_000


class JobBody(BaseModel):
    kind: str = Field("custom", max_length=32)   # auto_apply | post_gig | send_message | custom
    platform: str = Field("", max_length=64)
    title: str = Field("", max_length=2000)      # human label, e.g. the job/gig title (shortened to 200)
    url: str = Field("", max_length=2048)
    instructions: str = Field("", max_length=16000)
    fields: dict = Field(default_factory=dict)
    bidId: str | None = Field(None, max_length=64)

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in _KINDS:
            raise ValueError(f"kind must be one of {sorted(_KINDS)}")
        return v

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        return v[:200]      # "<role> @ <company>" from a job board can be long; shorten rather than refuse

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        problem = urlsafety.url_problem(v) if v else None
        if problem:
            raise ValueError(problem)
        return v

    @model_validator(mode="after")
    def _fields_for_kind(self):
        allowed = _FIELDS[self.kind]
        unknown = sorted(set(self.fields) - set(allowed))
        if unknown:
            raise ValueError(f"fields not allowed for {self.kind}: {', '.join(unknown)[:200]}")
        if len(str(self.fields)) > MAX_FIELDS_CHARS:
            raise ValueError("fields is too large")
        for key, value in self.fields.items():
            problem = None if value is None else _field_problem(allowed[key], value)
            if problem:
                raise ValueError(f"{key} {problem}")
        return self


def _is_text(value, limit: int) -> bool:
    return isinstance(value, str) and len(value) <= limit


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _field_problem(shape: str, value) -> str | None:
    """Why `value` does not have the expected shape, or None."""
    if shape in ("text", "short"):
        limit = 12000 if shape == "text" else 200
        return None if _is_text(value, limit) else f"must be text up to {limit} characters"
    if shape == "number":
        return None if _is_number(value) else "must be a number"
    if shape == "url":
        return urlsafety.url_problem(value) if isinstance(value, str) else "must be a URL"
    if shape == "list":
        ok = isinstance(value, list) and len(value) <= 100 and all(_is_text(i, 1000) for i in value)
        return None if ok else "must be a list of up to 100 short texts"
    if shape == "answers":
        ok = isinstance(value, list) and len(value) <= 60 and all(
            isinstance(i, dict) and set(i) <= {"q", "a"} and all(_is_text(v, 4000) for v in i.values()) for i in value)
        return None if ok else "must be a list of question and answer pairs"
    if shape == "milestones":
        ok = isinstance(value, list) and len(value) <= 40 and all(
            isinstance(i, dict) and set(i) <= {"title", "amount"} and _is_text(i.get("title", ""), 300)
            and _is_number(i.get("amount", 0)) for i in value)
        return None if ok else "must be a list of milestones"
    return None if isinstance(value, dict) else "must be an object"


def _targets_upwork(body: "JobBody") -> bool:
    host = (urlparse(body.url).hostname or "").lower() if body.url else ""
    return "upwork" in body.platform.lower() or host == "upwork.com" or host.endswith(".upwork.com")


async def _bid_for_job(body: "JobBody", user: dict) -> dict:
    """The radar bid this job will send, after checking the job may send it."""
    if body.kind != "auto_apply":
        raise HTTPException(422, "Only an auto_apply job can send a bid.")
    bid = await bids.get(user["id"], body.bidId)
    bids.check_sendable(bid, "automation", user)
    listing_url = (bid.get("listing") or {}).get("url", "")
    if body.url and body.url.rstrip("/") != listing_url.rstrip("/"):
        raise HTTPException(422, "The job's link isn't the listing this bid tracks.")
    open_job = await repo.get("automation_jobs", user["id"], bid["automation_job_id"]) if bid.get("automation_job_id") else None
    if open_job and open_job.get("status") in ("running", "needs_approval"):
        raise HTTPException(409, "This bid already has an automation job open. Approve or cancel it first.")
    return bid


@router.post("/automation/jobs")
async def create_job(body: JobBody, user: dict = Depends(current_user)):
    # Admit one job at a time for this account in this process, so a burst
    # cannot make every request reject itself. The count below still bounds
    # open jobs when separate server processes race.
    async with _create_lock(user["id"]):
        return await _create_job_locked(body, user)


async def _create_job_locked(body: JobBody, user: dict):
    # Upwork is human-in-the-loop only: drafts are copied and submitted by the
    # user themselves. No browser automation is ever pointed at Upwork.
    if _targets_upwork(body):
        raise HTTPException(422, "Automation is not available for Upwork. Copy the proposal and submit it "
                                 "yourself on upwork.com.")
    await _recover_stuck(user["id"])
    bid = await _bid_for_job(body, user) if body.bidId else None
    target = body.url or (bid["listing"].get("url", "") if bid else "")
    url = _worker_for(user)
    # Only a real worker ever visits the URL; simulation never touches the network.
    err = await asyncio.to_thread(urlsafety.resolve_problem, target) if (url and target) else None
    if err:
        raise HTTPException(422, err)
    title = body.title or body.kind
    job = await repo.add("automation_jobs", user["id"], {
        "kind": body.kind, "platform": body.platform, "title": title,
        "url": target, "instructions": body.instructions, "fields": body.fields,
        "status": "running", "steps": [], "engine": "worker" if url else "simulation",
        "createdAt": _now(), "updatedAt": _now(), **({"bidId": bid["id"]} if bid else {}),
    })
    # Admission control without a race: insert first, then count. Concurrent requests may both be turned away,
    # but never both admitted over the limit.
    if await _open_count(user["id"]) > MAX_OPEN_JOBS:
        await repo.delete("automation_jobs", user["id"], job["id"])
        raise HTTPException(429, f"You already have {MAX_OPEN_JOBS} jobs open. Approve or cancel some first.")
    if bid:
        await bids.change(user["id"], bid["id"], {"automation_job_id": job["id"]})
    payload = {"job_id": job["id"], "kind": body.kind, "platform": body.platform,
               "url": target, "instructions": body.instructions, "fields": body.fields, "dry_run": True}
    result = (await _call_worker(url, payload) or _WORKER_DOWN) if url else _simulate(body.kind, dry_run=True)
    job = await repo.update("automation_jobs", user["id"], job["id"], {
        "steps": result.get("steps", []),
        "status": result.get("status", "needs_approval"),
        "updatedAt": _now(),
    })
    await repo.log_activity(user["id"], "Automation Engine", f"Automation job '{title}' prepared — {job['status']}")
    return job


@router.post("/automation/jobs/{job_id}/approve")
async def approve_job(job_id: str, user: dict = Depends(current_user)):
    uid = user["id"]
    # Atomic claim: only one approval can move the job out of needs_approval.
    job = await repo.update("automation_jobs", uid, job_id, {"status": "running", "updatedAt": _now()},
                            expect={"status": "needs_approval"})
    if not job:
        existing = await repo.get("automation_jobs", uid, job_id)
        if not existing:
            raise HTTPException(404, "Job not found")
        raise HTTPException(409, f"Job is '{existing['status']}', not awaiting approval.")

    url = _worker_for(user) if job.get("engine") == "worker" else None
    if url and job.get("url"):
        # DNS can change between creating and approving a job; check again before anything is sent.
        err = await urlsafety.redirect_problem(job["url"])
        if err:
            await repo.update("automation_jobs", uid, job_id, {"status": "needs_approval", "updatedAt": _now()})
            raise HTTPException(422, err)
    charged = False
    day = None
    bid_id = job.get("bidId")
    claimed = False
    if url and job["kind"] == "auto_apply":
        try:
            if bid_id:
                bid = await bids.claim_send(user, bid_id, "automation")
                claimed = True
                await bids.check_rules(uid, bid["listing"].get("matchScore"), bid.get("bid_amount"))
            day = await bids.reserve_daily_slot(uid)
            if await repo.spend_credit(uid, "bid") is None:
                raise HTTPException(402, "No bid credits left — top up to send this application.")
        except HTTPException:
            if day:
                await bids.release_daily_slot(uid, day)
            if claimed:
                await bids.release_send(uid, bid_id)
            await repo.update("automation_jobs", uid, job_id, {"status": "needs_approval", "updatedAt": _now()})
            raise
        charged = True
        await repo.update("automation_jobs", uid, job_id, {"creditCharged": True, "slotDay": day})

    payload = {"job_id": job_id, "kind": job["kind"], "platform": job["platform"],
               "url": job["url"], "instructions": job["instructions"], "fields": job["fields"], "dry_run": False}
    result = (await _call_worker(url, payload) or _WORKER_DOWN) if url else _simulate(job["kind"], dry_run=False)
    status = result.get("status", "completed")
    if charged and status != "completed":
        await repo.refund_credit(uid, "bid")
        await bids.release_daily_slot(uid, day)
        await repo.update("automation_jobs", uid, job_id, {"creditCharged": False, "slotDay": None})
    if claimed:
        if status == "completed":
            await bids.mark_sent(uid, bid_id, "automation")
        else:
            await bids.release_send(uid, bid_id)
    job = await repo.update("automation_jobs", uid, job_id, {
        "steps": result.get("steps", []), "status": status, "updatedAt": _now(),
    })

    simulated = not url
    outcome = "simulated — nothing was sent" if simulated else status
    await repo.log_activity(uid, "Automation Engine", f"Automation job '{job['title']}' approved — {outcome}",
                            "success" if status == "completed" else "warning")
    if status == "completed":
        await repo.notify(uid, "Automation completed",
                          f"'{job['title']}' finished after your approval" + (" (simulation — nothing was sent)." if simulated else "."))
    return job


@router.post("/automation/jobs/{job_id}/cancel")
async def cancel_job(job_id: str, user: dict = Depends(current_user)):
    job = await repo.get("automation_jobs", user["id"], job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job["status"] in ("completed", "cancelled"):
        raise HTTPException(409, f"Job is already {job['status']}.")
    job = await repo.update("automation_jobs", user["id"], job_id, {"status": "cancelled", "updatedAt": _now()})
    await repo.log_activity(user["id"], "Automation Engine", f"Automation job '{job['title']}' cancelled", "warning")
    return job
