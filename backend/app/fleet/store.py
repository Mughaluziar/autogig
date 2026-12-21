"""Agent Fleet storage. Three collections, so a run in progress never races the user editing an agent:

  fleet_states     one per user: agents, guardrails, Scout→Writer queue, seen ids, usage, streak, chat, the
                   agents running now, and `next_due_at` for the scheduler
  fleet_runs       one per run, with its live steps (capped per user at model.MAX_RUNS)
  fleet_approvals  drafts waiting for the user (resolved ones capped at model.MAX_APPROVALS)

Every change to a fleet_states document is a compare-and-set on its version (`mutate`), retried on a race, and
recomputes `next_due_at`.
"""
from copy import deepcopy
from typing import Callable

from fastapi import HTTPException

from .. import db, records
from ..account_settings import preferences
from ..records import Unique
from . import model, workflow

states = records.collection(
    "fleet_states",
    uniques=[Unique(("user_id",), "one_fleet_per_user", "This account already has a fleet.")],
    indexes=[[("next_due_at", 1)]],
)
runs = records.collection("fleet_runs", indexes=[[("user_id", 1), ("created_at", -1)]])
approvals = records.collection("fleet_approvals", indexes=[[("user_id", 1), ("created_at", -1)]])

STATE_FIELDS = ("agents", "guardrails", "queue", "seen", "usage", "streak", "lastVisitAt", "chat", "sources",
                "setupDismissed", "running", "imported", "workflow")
RUN_FIELDS = ("agentId", "agentName", "kind", "trigger", "dryRun", "startedAt", "finishedAt", "status", "summary",
              "steps", "metrics")
APPROVAL_FIELDS = ("kind", "agentId", "agentName", "title", "subtitle", "body", "url", "job", "proposalId",
                   "messageId", "appJobId", "matchScore", "aiGenerated", "createdAt", "status", "resolvedAt")


# --------------------------------------------------------------------------- #
# Fleet state
# --------------------------------------------------------------------------- #
async def find(user_id: str) -> dict | None:
    return await states.find_one({"user_id": user_id})


async def load(user_id: str) -> dict:
    """The user's fleet, created with the default agents on first use."""
    doc = await find(user_id)
    if doc is not None:
        return doc
    state = model.default_state()
    try:
        # A new fleet keeps its schedule in the time zone the person chose in Settings.
        state["guardrails"]["timezone"] = preferences.of(await db.find_user_by_id(user_id))["timeZone"]
    except Exception:
        pass
    try:
        return await states.insert({"user_id": user_id, **state, "next_due_at": None})
    except records.Conflict:
        return await find(user_id)


async def mutate(user_id: str, fn: Callable[[dict], dict | None]) -> dict:
    """Apply `fn(state)` → the top-level fields to change (None: nothing to change) as one compare-and-set.
    `fn` gets a copy, may raise HTTPException, and runs again if another change won the race."""
    for _ in range(8):
        doc = await load(user_id)
        changes = fn(deepcopy(doc))
        if not changes:
            return doc
        changes["next_due_at"] = model.next_due({**doc, **changes})
        updated = await states.update(doc["id"], changes, expect_version=doc["version"])
        if updated is not None:
            return updated
    raise HTTPException(409, "Your fleet changed at the same moment. Try again.")


def state_out(doc: dict) -> dict:
    running = [agent_id for agent_id in (doc.get("running") or {}) if model.is_running(doc, agent_id)]
    return {"v": 1, **{k: doc.get(k) for k in STATE_FIELDS if k not in ("running", "imported", "workflow")},
            "workflow": workflow.out(doc),
            "running": running, "nextDueAt": model.iso(doc["next_due_at"]) if doc.get("next_due_at") else None}


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #
def run_out(run: dict) -> dict:
    return {"id": run["id"], **{k: run.get(k) for k in RUN_FIELDS}}


async def add_run(user_id: str, run_id: str, fields: dict) -> dict:
    run = await runs.insert({"user_id": user_id, **fields}, record_id=run_id)
    for old in await runs.find({"user_id": user_id}, limit=200, skip=model.MAX_RUNS):
        if old.get("status") != "running":
            await runs.delete(old["id"], user_id=user_id)
    return run


async def list_runs(user_id: str, *, agent_id: str | None = None, limit: int = model.MAX_RUNS) -> list[dict]:
    query = {"user_id": user_id}
    if agent_id:
        query["agentId"] = agent_id
    return await runs.find(query, limit=limit)


async def save_run(run: dict, fields: dict) -> dict:
    """Update a run this process owns. A lost race (its history was cleared) is not an error."""
    updated = await runs.update(run["id"], fields, expect_version=run["version"])
    return updated or {**run, **fields}


# --------------------------------------------------------------------------- #
# Approvals
# --------------------------------------------------------------------------- #
def approval_out(row: dict) -> dict:
    return {"id": row["id"], **{k: row.get(k) for k in APPROVAL_FIELDS if row.get(k) is not None}}


async def add_approvals(user_id: str, rows: list[dict]) -> None:
    for row in rows:
        await approvals.insert({"user_id": user_id, **{k: v for k, v in row.items() if k != "id"}},
                               record_id=row.get("id") or model.new_id("ap"))
    resolved = await approvals.find({"user_id": user_id, "status": {"$ne": "pending"}}, limit=500)
    keep = max(0, model.MAX_APPROVALS - await approvals.count({"user_id": user_id, "status": "pending"}))
    for old in resolved[keep:]:
        await approvals.delete(old["id"], user_id=user_id)


async def list_approvals(user_id: str) -> list[dict]:
    return await approvals.find({"user_id": user_id}, limit=500)
