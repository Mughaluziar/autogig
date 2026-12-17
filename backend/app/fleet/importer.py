"""One-time move of a fleet from the browser's workspace slice (state.slices.fleet) to the server.

The slice was written by the browser, so nothing in it is trusted: every field is checked, cut to size and capped
the same way the server's own writes are. Anything that doesn't fit is dropped, not refused, so an old or
partly broken slice still moves across. Runs still marked running in the browser were interrupted when the tab
closed; they come across as failed runs.
"""
from fastapi import HTTPException
from pydantic import ValidationError

from . import model, store

_SERVER_AGENT_FIELDS = ("lastRunAt", "lastStatus", "lastSummary", "lastError", "createdAt")
_RUN_STATUS = ("success", "skipped", "error", "running")
_RUN_TRIGGERS = ("manual", "schedule", "chain", "copilot", "dry-run")
_APPROVAL_KINDS = ("proposal", "reply", "follow-up")
_APPROVAL_STATUS = ("pending", "approved", "rejected")


def _text(value, limit: int) -> str:
    return value[:limit] if isinstance(value, str) else ""


def _time(value) -> str | None:
    parsed = model.parse(value) if isinstance(value, str) else None
    return model.iso(parsed) if parsed else None


def _int(value, low: int = 0, high: int = 1_000_000) -> int:
    return max(low, min(high, int(value))) if isinstance(value, (int, float)) and not isinstance(value, bool) else low


def agent(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    fields = {k: v for k, v in raw.items() if k in model.AgentIn.model_fields}
    try:
        valid = model.AgentIn.model_validate(fields).model_dump(exclude_none=True)
    except ValidationError:
        return None
    out = {**model.BASE_AGENT, **valid, "id": valid.get("id") or model.new_id("ag"),
           "createdAt": _time(raw.get("createdAt")) or model.iso()}
    if _time(raw.get("lastRunAt")):
        out["lastRunAt"] = _time(raw.get("lastRunAt"))
    if raw.get("lastStatus") in ("success", "skipped", "error"):
        out["lastStatus"] = raw["lastStatus"]
    for key in ("lastSummary", "lastError"):
        if isinstance(raw.get(key), str):
            out[key] = raw[key][:200]
    return out


def agents(raw) -> list[dict]:
    out: list[dict] = []
    for item in raw if isinstance(raw, list) else []:
        a = agent(item)
        if a and all(a["id"] != b["id"] for b in out):
            out.append(a)
        if len(out) >= model.MAX_AGENTS:
            break
    return out or model.default_agents()


def guardrails(raw) -> dict:
    out = dict(model.DEFAULT_GUARDRAILS, quietHours=dict(model.DEFAULT_GUARDRAILS["quietHours"]))
    if not isinstance(raw, dict):
        return out
    for key in model.GuardrailsPatch.model_fields:
        if key not in raw:
            continue
        try:   # one field at a time, so one bad value doesn't lose the rest
            valid = model.GuardrailsPatch.model_validate({key: raw[key]}).model_dump(exclude_none=True)
        except ValidationError:
            continue
        out.update(valid)
    return out


def job(raw) -> dict | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"]:
        return None
    budget = raw.get("budget")
    return {
        "id": raw["id"][:120], "title": _text(raw.get("title"), 300) or "Untitled listing",
        "company": _text(raw.get("company"), 200), "source": _text(raw.get("source"), 100),
        "url": _text(raw.get("url"), 1000),
        "budget": budget if isinstance(budget, (int, float)) and not isinstance(budget, bool) else _text(budget, 80) or None,
        "currency": _text(raw.get("currency"), 10) or None,
        "tags": [t[:60] for t in raw.get("tags") or [] if isinstance(t, str)][:8] if isinstance(raw.get("tags"), list) else [],
        "description": _text(raw.get("description"), model.DESC_CHARS), "postedAt": _time(raw.get("postedAt")),
        "matchScore": _int(raw.get("matchScore"), 0, 100),
        **({"kind": raw["kind"]} if raw.get("kind") in ("job", "gig") else {}),
        "foundAt": _time(raw.get("foundAt")) or model.iso(), "foundBy": _text(raw.get("foundBy"), 80),
        "status": raw.get("status") if raw.get("status") in ("new", "drafted", "skipped") else "new",
    }


def approval(raw) -> dict | None:
    if not isinstance(raw, dict) or raw.get("kind") not in _APPROVAL_KINDS:
        return None
    out = {
        "id": model.new_id("ap"), "kind": raw["kind"], "agentId": _text(raw.get("agentId"), 60),
        "agentName": _text(raw.get("agentName"), 80), "title": _text(raw.get("title"), 300),
        "subtitle": _text(raw.get("subtitle"), 300), "body": _text(raw.get("body"), 8000),
        "createdAt": _time(raw.get("createdAt")) or model.iso(),
        "status": raw.get("status") if raw.get("status") in _APPROVAL_STATUS else "pending",
    }
    for key, limit in (("url", 1000), ("proposalId", 100), ("messageId", 100), ("appJobId", 120)):
        if isinstance(raw.get(key), str) and raw[key]:
            out[key] = raw[key][:limit]
    if (j := job(raw.get("job"))) is not None:
        out["job"] = j
    if isinstance(raw.get("matchScore"), (int, float)):
        out["matchScore"] = _int(raw["matchScore"], 0, 100)
    if isinstance(raw.get("aiGenerated"), bool):
        out["aiGenerated"] = raw["aiGenerated"]
    if out["status"] != "pending":
        out["resolvedAt"] = _time(raw.get("resolvedAt")) or out["createdAt"]
    return out


def run(raw) -> dict | None:
    if not isinstance(raw, dict) or raw.get("kind") not in model.VERB or not _time(raw.get("startedAt")):
        return None
    status = raw.get("status") if raw.get("status") in _RUN_STATUS else "error"
    steps = [{"at": _time(s.get("at")) or model.iso(), "text": _text(s.get("text"), 400),
              "tone": s.get("tone") if s.get("tone") in ("info", "ok", "warn", "error") else "info"}
             for s in (raw.get("steps") if isinstance(raw.get("steps"), list) else []) if isinstance(s, dict)]
    metrics = {k[:40]: _int(v, -1_000_000) for k, v in (raw.get("metrics") or {}).items()
               if isinstance(k, str) and isinstance(v, (int, float))} if isinstance(raw.get("metrics"), dict) else {}
    out = {
        "agentId": _text(raw.get("agentId"), 60), "agentName": _text(raw.get("agentName"), 80), "kind": raw["kind"],
        "trigger": raw.get("trigger") if raw.get("trigger") in _RUN_TRIGGERS else "manual",
        "dryRun": raw.get("dryRun") is True, "startedAt": _time(raw["startedAt"]),
        "finishedAt": _time(raw.get("finishedAt")), "status": status, "summary": _text(raw.get("summary"), 200),
        "steps": steps[:model.MAX_STEPS], "metrics": dict(list(metrics.items())[:20]),
    }
    if status == "running":   # the tab closed mid-run
        out.update(status="error", summary="Interrupted: the browser tab closed mid-run",
                   finishedAt=out["finishedAt"] or out["startedAt"])
    return out


def chat(raw) -> list[dict]:
    out = []
    for m in raw if isinstance(raw, list) else []:
        if isinstance(m, dict) and m.get("from") in ("user", "copilot") and isinstance(m.get("text"), str):
            out.append({"id": model.new_id("m"), "from": m["from"], "text": m["text"][:4000],
                        "at": _time(m.get("at")) or model.iso(),
                        **({"runId": m["runId"][:64]} if isinstance(m.get("runId"), str) else {})})
    return out[-model.MAX_CHAT:]


def state_fields(raw: dict) -> dict:
    usage, streak = raw.get("usage"), raw.get("streak")
    sources = raw.get("sources") if isinstance(raw.get("sources"), dict) else {}
    return {
        "agents": agents(raw.get("agents")), "guardrails": guardrails(raw.get("guardrails")),
        "queue": [q for q in (job(x) for x in (raw.get("queue") if isinstance(raw.get("queue"), list) else []))
                  if q and q["status"] == "new"][:model.MAX_QUEUE],
        "seen": [s[:120] for s in (raw.get("seen") if isinstance(raw.get("seen"), list) else [])
                 if isinstance(s, str)][-model.MAX_SEEN:],
        "usage": {"day": _text(usage.get("day"), 10), "actions": _int(usage.get("actions"), 0, 10_000)}
        if isinstance(usage, dict) else {"day": "", "actions": 0},
        "streak": {"count": _int(streak.get("count"), 0, 10_000), "lastDay": _text(streak.get("lastDay"), 10)}
        if isinstance(streak, dict) else {"count": 0, "lastDay": ""},
        "lastVisitAt": _time(raw.get("lastVisitAt")) or "", "chat": chat(raw.get("chat")),
        "sources": {k[:100]: _int(v) for k, v in list(sources.items())[:50] if isinstance(k, str)},
        "setupDismissed": raw.get("setupDismissed") is True, "running": {}, "imported": model.iso(),
    }


async def import_slice(user_id: str, raw: dict) -> dict:
    """Move the browser's fleet to the server, once. Refused when the server fleet is already in use."""
    if await store.runs.count({"user_id": user_id}) or await store.approvals.count({"user_id": user_id}):
        raise HTTPException(409, "Your fleet is already on the server.")
    fields = state_fields(raw)

    def take(state: dict) -> dict:
        if state.get("imported") or state.get("running"):
            raise HTTPException(409, "Your fleet is already on the server.")
        return fields

    state = await store.mutate(user_id, take)
    raw_approvals = raw.get("approvals") if isinstance(raw.get("approvals"), list) else []
    rows = [a for a in (approval(x) for x in raw_approvals) if a]
    pending = [a for a in rows if a["status"] == "pending"][:model.MAX_APPROVALS]
    resolved = [a for a in rows if a["status"] != "pending"][:max(0, model.MAX_APPROVALS - len(pending))]
    # Oldest first, so the newest come back first when listed by created_at.
    for row in sorted(pending + resolved, key=lambda a: a["createdAt"]):
        await store.approvals.insert({"user_id": user_id, **{k: v for k, v in row.items() if k != "id"}},
                                     record_id=row["id"])
    raw_runs = raw.get("runs") if isinstance(raw.get("runs"), list) else []
    runs = [r for r in (run(x) for x in raw_runs[:model.MAX_RUNS]) if r]
    for r in sorted(runs, key=lambda r: r["startedAt"]):
        await store.runs.insert({"user_id": user_id, **r}, record_id=model.new_id("run"))
    return {"state": state, "agents": len(fields["agents"]), "approvals": len(pending) + len(resolved),
            "runs": len(runs)}
