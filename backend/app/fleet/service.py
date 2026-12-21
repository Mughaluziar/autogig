"""Agent Fleet: runs, the scheduler, approvals, agent changes and the one-time import from the browser.

Runs
  start_run() claims the agent in fleet_states (compare-and-set, so two API instances or two tabs can't start it
  twice), records the run, and runs it in the background (BACKGROUND = False runs it inline, for tests).
  finish() saves the outcome, applies it to the fleet, pauses an agent after FAILS_BEFORE_PAUSE failures in a row,
  and starts chained agents (Scout → Writer).

Scheduler
  scheduled_pass() looks at fleets whose next_due_at has passed, recovers runs a restart interrupted, and starts every
  due agent that its guardrails allow. scheduler_loop() runs it every minute (FLEET_RUNNER).
"""
import asyncio
import contextvars
import logging
import time
from datetime import datetime, timedelta

from fastapi import HTTPException

from .. import bids, db, repo, seed, terms
from ..auth import is_owner
from ..config import get_settings
from . import drafts, engine, model, store, workflow

log = logging.getLogger("autopilot.fleet")

BACKGROUND = True
_tasks: set[asyncio.Task] = set()


# --------------------------------------------------------------------------- #
# What the agents call (lib/fleet-engine.ts FleetDeps, on the server)
# --------------------------------------------------------------------------- #
class ServerDeps:
    has_backend = True

    def __init__(self, user: dict, user_name: str, state: dict):
        self.user, self.user_name, self.state = user, user_name, state
        self._skills: list[str] | None = None

    async def scan(self, query: str, kind: str) -> dict | None:
        from ..routers import radar
        try:
            res = await radar.radar_jobs(q=query, limit=100, kind=kind, user=self.user)
        except Exception:
            log.warning("fleet scan failed for user %s", self.user["id"], exc_info=True)
            return None
        return {"jobs": res.get("jobs") or [], "sources": res.get("sources") or []}

    async def skills(self) -> list[str]:
        if self._skills is None:
            self._skills = list((await repo.get_settings_doc(self.user["id"], seed.SETTINGS)).get("skillProfile") or [])
        return self._skills

    async def draft(self, job: dict, agent: dict) -> dict | None:
        scout_query = next((a.get("query") for a in self.state["agents"] if a["kind"] == "scout" and a.get("query")), "")
        skills = agent.get("query") or scout_query or ", ".join(await self.skills())
        try:
            res = await drafts.write_proposal(
                self.user, job_id=job["id"], title=job["title"][:300], description=job.get("description", "")[:4000],
                url=job.get("url", "")[:1000], platform=job.get("source", "")[:100],
                match_score=int(job.get("matchScore") or 0), skills=skills[:1000],
                tone=str(agent.get("tone") or "professional")[:40], instructions=str(agent.get("instructions") or "")[:1500])
        except Exception:
            log.warning("fleet draft failed for user %s", self.user["id"], exc_info=True)
            return None
        return {"text": res["proposal"], "proposalId": res["proposalId"], "aiGenerated": res["aiGenerated"]}

    async def conversations(self) -> list[dict] | None:
        from ..routers import inbox
        try:
            return await inbox.conversations(user=self.user)
        except Exception:
            log.warning("fleet inbox read failed for user %s", self.user["id"], exc_info=True)
            return None

    async def reply_draft(self, message_id: str, tone: str) -> dict | None:
        from ..routers import inbox
        try:
            res = await inbox.reply_draft(inbox.ReplyDraftBody(messageId=message_id, tone=tone[:40]), user=self.user)
        except Exception:
            return None
        return {"reply": res["reply"], "aiGenerated": res.get("aiGenerated", False)} if res.get("reply") else None

    async def applications(self) -> list[dict]:
        return await bids.list_for(self.user["id"])

    async def track(self, job: dict, stage: str, proposal: str, proposal_id: str | None) -> None:
        await track_listing(self.user["id"], job, stage, proposal, proposal_id=proposal_id, ai=True)

    async def ghost(self, bid_id: str) -> None:
        try:
            await bids.change(self.user["id"], bid_id, {"stage": "Ghosted"})
        except HTTPException:
            pass

    async def accounts(self) -> list[dict]:
        from ..accounts import service as accounts
        return await accounts.keeper_view(self.user["id"])

    async def inbox_status(self) -> dict | None:
        from ..routers import inbox
        try:
            return await inbox.inbox_sync_status(user=self.user)
        except Exception:
            return None

    async def monetization(self) -> dict:
        return await repo.get_billing(self.user["id"])


def _checked_listing(job: dict) -> dict | None:
    """A fleet job as a bid listing, checked like one the browser sends to POST /bids (https link, sizes)."""
    from pydantic import ValidationError
    from ..routers.bids import ListingIn
    try:
        return ListingIn.model_validate({**job, "budget": engine.budget_number(job.get("budget")),
                                         "postedAt": job.get("postedAt") or ""}).model_dump()
    except ValidationError:
        return None


async def track_listing(user_id: str, job: dict, stage: str, proposal: str, *, proposal_id: str | None = None,
                        ai: bool = False) -> None:
    """Put a fleet listing on the bid pipeline at `stage` with `proposal`, unless its bid has moved on already
    (sent, by the user or AutoGig): an agent never moves a bid backwards or rewrites what was sent.
    A new bid keeps the server's own copy of the listing when it has one, as POST /bids does."""
    from ..routers import radar
    listing_id = str(job.get("id") or "")[:200]
    if not listing_id:
        return
    existing = await bids.for_listing(user_id, listing_id)
    if existing and (existing["stage"] not in bids.UNSENT or existing.get("submitted_via") in bids.AUTOGIG_VIA):
        return
    listing: dict | None = {}
    if existing is None:
        server_row, _, _ = await radar.find_listing(user_id, listing_id)
        listing = server_row or _checked_listing(job)
        if listing is None:
            log.info("fleet skipped a listing without a valid link for user %s", user_id)
            return
    changes = {"stage": stage, "proposal": proposal[:8000]}
    if proposal_id:
        changes.update(proposal_id=proposal_id, ai_drafted=ai)
    kind = listing.get("kind") or job.get("kind")
    try:
        await bids.track(user_id, listing_id, kind if kind in ("job", "gig") else "job", listing, changes)
    except HTTPException as exc:          # a send in progress, or the bid limit: the approval still stands
        log.info("fleet could not track listing for user %s: %s", user_id, exc.detail)


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #
async def _account(user_id: str) -> dict | None:
    """The user a background run acts for, or None when the account can't use the fleet now."""
    return eligible_account(await db.find_user_by_id(user_id))


def eligible_account(doc: dict | None) -> dict | None:
    """The user dict background work (fleet runs, Radar alerts) acts for, from a stored account, or None when the
    account can't use it now: deletion scheduled, Terms not accepted, email unverified where that's enforced, or a
    role without the fleet and Radar (only agencies, freelancers and platform owners have them)."""
    if not doc or not doc.get("id") or doc.get("deletion_scheduled_for") or terms.needs_acceptance(doc):
        return None
    if get_settings().verification_enforced and not db.is_email_verified(doc):
        return None
    user = {"id": doc["id"], "email": doc["email"], "role": doc.get("role", ""),
            "emailVerified": db.is_email_verified(doc)}
    return user if user["role"] in ("admin", "freelancer") or is_owner(user) else None


async def _user_name(user: dict) -> str:
    doc = await db.find_user_by_id(user["id"]) or {}
    return str(doc.get("name") or "")


_chain_budget: contextvars.ContextVar = contextvars.ContextVar("fleet_chain_budget", default=None)


async def start_run(user: dict, agent_id: str, *, trigger: str = "manual", dry_run: bool = False,
                    query: str | None = None) -> dict:
    """Claim the agent, record the run and start it. Raises 404 for an unknown agent and 409 with the reason
    when it can't run now (already running, kill switch, quiet hours, daily cap…)."""
    run_id = model.new_id("run")
    started = model.iso()
    scheduled = trigger in ("schedule", "chain")
    picked: dict = {}

    def claim(state: dict) -> dict:
        agent = next((a for a in state["agents"] if a["id"] == agent_id), None)
        if agent is None:
            raise HTTPException(404, "That agent doesn't exist.")
        if model.is_running(state, agent_id):
            raise HTTPException(409, f"{agent['name']} is already running.")
        reason = (("The kill switch is on." if state["guardrails"].get("killSwitch") else None) if dry_run
                  else model.blocked_reason(state, agent, scheduled=scheduled))
        if reason:
            raise HTTPException(409, reason)
        picked["agent"] = agent
        changes = {"running": {**(state.get("running") or {}), agent_id: {"runId": run_id, "at": started}}}
        if not dry_run:   # stamp the start, so the scheduler doesn't fire the same agent again
            changes["agents"] = [{**a, "lastRunAt": started} if a["id"] == agent_id else a for a in state["agents"]]
        return changes

    await store.mutate(user["id"], claim)
    agent = picked["agent"]
    run = await store.add_run(user["id"], run_id, {
        "agentId": agent_id, "agentName": agent["name"], "kind": agent["kind"],
        "trigger": "dry-run" if dry_run else trigger, "dryRun": dry_run, "startedAt": started,
        "finishedAt": None, "status": "running", "summary": "Dry run…" if dry_run else f"{model.VERB[agent['kind']]}…",
        "steps": [], "metrics": {},
    })
    config = {**agent, "query": query.strip()[:120]} if query and query.strip() else agent
    work = _execute(user, config, run, dry_run, trigger)
    if BACKGROUND:
        task = asyncio.create_task(work)
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)
    else:
        await work
    return run


async def _execute(user: dict, agent: dict, run: dict, dry_run: bool, trigger: str) -> None:
    holder = {"run": run}
    live: list[dict] = []

    async def on_step(entry: dict) -> None:
        current = await store.load(user["id"])
        claim = (current.get("running") or {}).get(agent["id"]) or {}
        if claim.get("runId") == run["id"] and claim.get("stopRequested"):
            raise asyncio.CancelledError()
        live.append(entry)
        holder["run"] = await store.save_run(holder["run"], {"steps": list(live)})

    try:
        state = await store.load(user["id"])
        approvals = await store.list_approvals(user["id"])
        deps = ServerDeps(user, await _user_name(user), state)
        outcome, steps = await engine.execute_run(agent, state, approvals, deps, dry_run=dry_run, on_step=on_step)
    except asyncio.CancelledError:
        outcome, steps = engine.Outcome(status="skipped", summary="Stopped by you."), live
    except Exception:
        log.exception("fleet run %s failed", run["id"])
        outcome, steps = engine.Outcome(status="error", summary="The run stopped unexpectedly.",
                                        error="The run stopped unexpectedly."), live
    try:
        await finish(user, agent, holder["run"], outcome, steps, dry_run, trigger)
    except Exception:
        log.exception("fleet run %s could not be saved", run["id"])


async def finish(user: dict, agent: dict, run: dict, outcome: engine.Outcome, steps: list[dict], dry_run: bool,
                 trigger: str) -> None:
    uid = user["id"]
    finished = model.iso()
    current = await store.load(uid)
    claim = (current.get("running") or {}).get(agent["id"]) or {}
    if claim.get("runId") == run["id"] and claim.get("stopRequested"):
        outcome = engine.Outcome(status="skipped", summary="Stopped by you.")
    await store.save_run(run, {"status": outcome.status, "summary": outcome.summary[:200], "metrics": outcome.metrics,
                               "steps": steps, "finishedAt": finished})
    if outcome.approvals:
        await store.add_approvals(uid, outcome.approvals)
    paused = False
    if not dry_run and outcome.status == "error":
        recent = [r for r in await store.list_runs(uid, agent_id=agent["id"], limit=20) if not r.get("dryRun")]
        recent = recent[:model.FAILS_BEFORE_PAUSE]
        paused = len(recent) == model.FAILS_BEFORE_PAUSE and all(r["status"] == "error" for r in recent)

    def apply(state: dict) -> dict:
        changes = engine.apply_outcome(state, agent["id"], outcome, dry_run=dry_run, finished_at=finished)
        mine = ((state.get("running") or {}).get(agent["id"]) or {}).get("runId") == run["id"]
        if not mine:   # a newer run holds the agent now: leave its claim alone
            changes["running"] = state.get("running") or {}
        if paused:
            reason = (f"Paused after {model.FAILS_BEFORE_PAUSE} failed runs in a row ({outcome.summary[:120]}). "
                      "Resume it once the problem is fixed.")
            # Only an agent still running: one the user paused or stopped meanwhile keeps their choice.
            changes["agents"] = [{**a, "state": "paused", "stoppedReason": reason}
                                 if a["id"] == agent["id"] and a["state"] == "running" else a
                                 for a in changes.get("agents", state["agents"])]
        return changes

    state = await store.mutate(uid, apply)
    if dry_run:
        return
    if outcome.approvals and trigger != "manual":
        await repo.notify(uid, f"{agent['name']}: {outcome.summary[:120]}", "They're waiting in Agent Fleet approvals.",
                          "info")
    if outcome.chain:
        budget = _chain_budget.get()
        if budget is None:
            budget = [workflow.MAX_CHAIN_RUNS]
            _chain_budget.set(budget)
        for target in workflow.targets(state, agent["id"]):
            nxt = next((a for a in state["agents"] if a["id"] == target), None)
            if (nxt and nxt["state"] == "running" and nxt.get("schedule") == "chain"
                    and nxt.get("autonomy") in ("approve", "auto")):
                if budget[0] <= 0:
                    break   # loop guard: one run may only start a few chained runs
                budget[0] -= 1
                try:
                    await start_run(user, nxt["id"], trigger="chain")
                except HTTPException:
                    pass


async def recover_stale(user_id: str) -> int:
    """Close runs a restart or crash left marked running, and release their agents."""
    state = await store.load(user_id)
    stale = {aid: entry for aid, entry in (state.get("running") or {}).items() if not model.is_running(state, aid)}
    for entry in stale.values():
        run = await store.runs.get(entry.get("runId", ""), user_id=user_id)
        if run and run.get("status") == "running":
            await store.save_run(run, {"status": "error", "summary": "Interrupted: the server restarted mid-run",
                                       "finishedAt": model.iso()})
    if stale:
        await store.mutate(user_id, lambda s: {"running": {
            aid: e for aid, e in (s.get("running") or {}).items()
            if not (aid in stale and e.get("runId") == stale[aid].get("runId"))}})
    return len(stale)


# --------------------------------------------------------------------------- #
# Scheduler
# --------------------------------------------------------------------------- #
async def scheduled_pass(at: datetime | None = None, limit: int = 100) -> dict:
    at = at or model.now()
    due = await store.states.find({"next_due_at": {"$lte": at}}, limit=limit, sort="next_due_at", descending=False)
    started = 0
    for doc in due:
        user = await _account(doc["user_id"])
        if user is None:
            await store.states.update(doc["id"], {"next_due_at": None}, expect_version=doc["version"])
            continue
        try:
            await recover_stale(user["id"])
            state = await store.load(user["id"])
            for agent in state["agents"]:
                when = model.due_at(agent)
                if when is None or when > at or model.is_running(state, agent["id"], at):
                    continue
                if model.blocked_reason(state, agent, scheduled=True, at=at):
                    continue
                try:
                    await start_run(user, agent["id"], trigger="schedule")
                    started += 1
                except HTTPException:
                    pass
            # Recompute next_due_at even when nothing started (quiet hours, the daily cap).
            await store.mutate(user["id"], lambda s: {"running": s.get("running") or {}})
        except Exception:
            log.exception("fleet scheduler failed for user %s", doc["user_id"])
    return {"fleets": len(due), "started": started}


async def scheduler_loop(interval_seconds: int = 60) -> None:
    while True:
        try:
            await scheduled_pass()
        except Exception:
            log.exception("fleet scheduler pass failed")
        await asyncio.sleep(interval_seconds)


# --------------------------------------------------------------------------- #
# Approvals
# --------------------------------------------------------------------------- #
def _touch_streak(state: dict) -> dict | None:
    g = state["guardrails"]
    today = model.day_key(g)
    streak = state.get("streak") or {"count": 0, "lastDay": ""}
    if streak.get("lastDay") == today:
        return None
    yesterday = model.day_key(g, model.now() - timedelta(days=1))
    count = int(streak.get("count", 0)) + 1 if streak.get("lastDay") == yesterday else 1
    return {"streak": {"count": count, "lastDay": today}}


async def resolve_approval(user: dict, approval_id: str, status: str, body: str | None) -> dict:
    uid = user["id"]
    row = await store.approvals.get(approval_id[:64], user_id=uid)
    if row is None:
        raise HTTPException(404, "Approval not found")
    if row["status"] != "pending":
        raise HTTPException(409, "This approval was already handled.")
    text = body if body is not None else row.get("body", "")
    fields = {"status": status, "resolvedAt": model.iso(), **({"body": text} if body is not None else {})}
    updated = await store.approvals.update(row["id"], fields, expect_version=row["version"])
    if updated is None:
        raise HTTPException(409, "This approval was already handled.")
    if status == "approved":
        if row["kind"] == "proposal" and isinstance(row.get("job"), dict):
            # Approving means the user is sending it (the page copies it and opens the listing).
            await track_listing(uid, row["job"], "Applied", text)
            if row.get("proposalId") and text != row.get("body"):
                draft = await repo.get("proposals", uid, row["proposalId"])
                if draft and draft.get("status") == "draft":
                    await repo.update("proposals", uid, row["proposalId"], {"body": text[:5000]})
        elif row["kind"] == "reply" and row.get("messageId"):
            message = await repo.get("messages", uid, row["messageId"])
            if message:
                await repo.update("messages", uid, row["messageId"], {
                    "reply_draft": text.strip()[:5000], "unread": False,
                    "reply_draft_updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    await store.mutate(uid, _touch_streak)
    return updated


# --------------------------------------------------------------------------- #
# Agents, guardrails, preferences
# --------------------------------------------------------------------------- #
def _agent_or_404(state: dict, agent_id: str) -> dict:
    agent = next((a for a in state["agents"] if a["id"] == agent_id), None)
    if agent is None:
        raise HTTPException(404, "That agent doesn't exist.")
    return agent


def _with_state(agent: dict, new_state: str, reason: str | None) -> dict:
    if new_state == "running":
        return {**agent, "state": "running", "stoppedReason": None, "lastError": None,
                "lastStatus": None if agent.get("lastStatus") == "error" else agent.get("lastStatus")}
    return {**agent, "state": new_state, "stoppedReason": reason}


async def add_agent(user: dict, data: dict) -> dict:
    created: dict = {}

    def add(state: dict) -> dict:
        if len(state["agents"]) >= model.MAX_AGENTS:
            raise HTTPException(409, f"A fleet can have up to {model.MAX_AGENTS} agents.")
        agent_id = data.get("id") or model.new_id("ag")
        if any(a["id"] == agent_id for a in state["agents"]):
            agent_id = model.new_id("ag")
        agent = {**model.BASE_AGENT, **{k: v for k, v in data.items() if v is not None}, "id": agent_id,
                 "createdAt": model.iso(), "role": data.get("role") or ""}
        created["agent"] = agent
        return {"agents": [*state["agents"], agent]}

    await store.mutate(user["id"], add)
    return created["agent"]


async def patch_agent(user: dict, agent_id: str, patch: dict) -> dict:
    def edit(state: dict) -> dict:
        agent = _agent_or_404(state, agent_id)
        new = {**agent, **{k: v for k, v in patch.items() if k != "state"}}
        if "state" in patch and patch["state"] != agent["state"]:
            new = _with_state(new, patch["state"], patch.get("stoppedReason"))
        return {"agents": [new if a["id"] == agent_id else a for a in state["agents"]]}

    state = await store.mutate(user["id"], edit)
    return _agent_or_404(state, agent_id)


async def set_agent_state(user: dict, ids: list[str] | str, new_state: str, reason: str | None) -> dict:
    def edit(state: dict) -> dict:
        chosen = {a["id"] for a in state["agents"] if ids == "all" or a["id"] in ids}
        changes = {"agents": [_with_state(a, new_state, reason) if a["id"] in chosen else a
                              for a in state["agents"]]}
        if new_state == "stopped":
            changes["running"] = {aid: {**claim, "stopRequested": True} if aid in chosen else claim
                                  for aid, claim in (state.get("running") or {}).items()}
        return changes
    return await store.mutate(user["id"], edit)


async def duplicate_agent(user: dict, agent_id: str) -> dict:
    created: dict = {}

    def dup(state: dict) -> dict:
        src = _agent_or_404(state, agent_id)
        if len(state["agents"]) >= model.MAX_AGENTS:
            raise HTTPException(409, f"A fleet can have up to {model.MAX_AGENTS} agents.")
        copy = {**src, "id": model.new_id("ag"), "name": f"{src['name']} copy"[:80], "state": "paused",
                "createdAt": model.iso()}
        for k in ("lastRunAt", "lastStatus", "lastSummary", "lastError", "stoppedReason"):
            copy.pop(k, None)
        created["agent"] = copy
        return {"agents": [*state["agents"], copy]}

    await store.mutate(user["id"], dup)
    return created["agent"]


async def remove_agent(user: dict, agent_id: str) -> None:
    def drop(state: dict) -> dict:
        _agent_or_404(state, agent_id)
        if model.is_running(state, agent_id):
            raise HTTPException(409, "This agent is running. Try again when the run has finished.")
        changes = {"agents": [a for a in state["agents"] if a["id"] != agent_id]}
        pruned = workflow.prune(state, agent_id)
        if pruned:
            changes["workflow"] = pruned
        return changes

    await store.mutate(user["id"], drop)
    for row in await store.approvals.find({"user_id": user["id"], "agentId": agent_id, "status": "pending"}):
        await store.approvals.delete(row["id"], user_id=user["id"])


async def patch_guardrails(user: dict, patch: dict) -> dict:
    def edit(state: dict) -> dict:
        changes = {"guardrails": {**state["guardrails"], **patch}}
        if patch.get("killSwitch") is True:
            changes["running"] = {aid: {**claim, "stopRequested": True}
                                  for aid, claim in (state.get("running") or {}).items()}
        return changes
    return await store.mutate(user["id"], edit)


async def add_chat(user: dict, sender: str, text: str, run_id: str | None) -> dict:
    entry = {"id": model.new_id("m"), "from": sender, "text": text, "at": model.iso(),
             **({"runId": run_id} if run_id else {})}
    await store.mutate(user["id"], lambda s: {"chat": [*(s.get("chat") or []), entry][-model.MAX_CHAT:]})
    return entry


async def visit(user: dict) -> str:
    """Record a visit to Agent Fleet: returns the previous visit's start (what the digest covers)."""
    previous: dict = {}

    def touch(state: dict) -> dict:
        previous["at"] = state.get("lastVisitAt") or ""
        return {**(_touch_streak(state) or {}), "lastVisitAt": model.iso()}

    await store.mutate(user["id"], touch)
    return previous["at"]


async def clear_runs(user: dict) -> int:
    removed = 0
    for run in await store.list_runs(user["id"], limit=500):
        if run.get("status") != "running":
            removed += await store.runs.delete(run["id"], user_id=user["id"])
    return removed


async def reset(user: dict) -> dict:
    def fresh(state: dict) -> dict:
        if any(model.is_running(state, aid) for aid in state.get("running") or {}):
            raise HTTPException(409, "An agent is running. Try again when its run has finished.")
        base = model.default_state()
        base["guardrails"]["timezone"] = state["guardrails"].get("timezone", "UTC")
        return {**{k: v for k, v in base.items() if k not in ("streak", "lastVisitAt")}, "running": {}}

    state = await store.mutate(user["id"], fresh)
    await clear_runs(user)
    for row in await store.list_approvals(user["id"]):
        await store.approvals.delete(row["id"], user_id=user["id"])
    return state
