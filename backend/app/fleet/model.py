"""Agent Fleet data: the default fleet, input validation and the time rules (schedules, quiet hours, daily cap).

The shapes mirror lib/fleet.ts (FleetAgent, Guardrails, FleetRun, Approval), field names included, so the browser can
show what the API returns without mapping. Times are ISO strings in the API and in agents; the scheduler keeps its
own `next_due_at` as a datetime.
"""
import re
from datetime import datetime, time as dtime, timedelta, timezone
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

Kind = Literal["scout", "writer", "applier", "closer", "keeper"]
Autonomy = Literal["manual", "assisted", "approve", "auto"]
AgentStateValue = Literal["running", "paused", "stopped"]
Schedule = Literal["manual", "chain", "15m", "30m", "1h", "3h", "6h", "daily"]
ScanKind = Literal["all", "job", "gig"]

SCHEDULE_SECONDS = {"15m": 15 * 60, "30m": 30 * 60, "1h": 3600, "3h": 3 * 3600, "6h": 6 * 3600, "daily": 24 * 3600}
VERB = {"scout": "Scanning job feeds", "writer": "Drafting proposals", "applier": "Checking your pipeline",
        "closer": "Reading your inbox", "keeper": "Checking your accounts"}

MAX_AGENTS = 20
MAX_RUNS = 80
MAX_APPROVALS = 60
MAX_QUEUE = 30
MAX_SEEN = 400
MAX_CHAT = 40
MAX_STEPS = 24
DESC_CHARS = 700
FAILS_BEFORE_PAUSE = 3
RUN_TIMEOUT_SECONDS = 15 * 60   # a run still marked running after this long was interrupted (restart, crash)

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_ID = r"^[A-Za-z0-9_-]{1,60}$"


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None = None) -> str:
    """ISO 8601 in UTC with milliseconds, as JavaScript's toISOString() writes it. A datetime without a time zone
    (MongoDB returns them so) is UTC."""
    at = (parse(value) if value else now()).astimezone(timezone.utc)
    return at.strftime("%Y-%m-%dT%H:%M:%S.") + f"{at.microsecond // 1000:03d}Z"


def parse(value) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


def zone(name: str | None) -> ZoneInfo | timezone:
    try:
        return ZoneInfo(name) if name else timezone.utc
    except (ZoneInfoNotFoundError, ValueError):
        return timezone.utc


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
def _short_list(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v.strip()[:60] for v in values if isinstance(v, str) and v.strip()))


class AgentPatch(BaseModel):
    """What the user may change on an agent. Run results (lastRunAt, lastStatus…) are the server's."""
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=80)
    role: str | None = Field(default=None, max_length=200)
    state: AgentStateValue | None = None
    autonomy: Autonomy | None = None
    schedule: Schedule | None = None
    query: str | None = Field(default=None, max_length=300)
    scanKind: ScanKind | None = None
    sources: list[str] | None = Field(default=None, max_length=30)
    minMatch: int | None = Field(default=None, ge=0, le=100)
    minBudget: float | None = Field(default=None, ge=0, le=10_000_000)
    excludeKeywords: list[str] | None = Field(default=None, max_length=30)
    tone: str | None = Field(default=None, max_length=40)
    instructions: str | None = Field(default=None, max_length=1500)
    perRunLimit: int | None = Field(default=None, ge=1, le=20)
    followUpDays: int | None = Field(default=None, ge=1, le=60)
    templateId: str | None = Field(default=None, max_length=60)
    stoppedReason: str | None = Field(default=None, max_length=300)

    @field_validator("sources", "excludeKeywords")
    @classmethod
    def _lists(cls, v):
        return None if v is None else _short_list(v)


class AgentIn(AgentPatch):
    """A new agent. Unset fields take BASE_AGENT's values."""
    id: str | None = Field(default=None, pattern=_ID)
    kind: Kind
    name: str = Field(min_length=1, max_length=80)


class QuietHours(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = True
    start: str = "23:00"
    end: str = "07:00"

    @field_validator("start", "end")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        if not _HHMM.match(v):
            raise ValueError("must be HH:MM")
        return v


class GuardrailsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    killSwitch: bool | None = None
    dailyActionCap: int | None = Field(default=None, ge=1, le=500)
    quietHours: QuietHours | None = None
    minMatch: int | None = Field(default=None, ge=0, le=100)
    sources: list[str] | None = Field(default=None, max_length=30)
    blockKeywords: list[str] | None = Field(default=None, max_length=50)
    # IANA name, e.g. "Asia/Dhaka": quiet hours and the daily cap follow the user's own clock.
    timezone: str | None = Field(default=None, max_length=64)

    @field_validator("sources", "blockKeywords")
    @classmethod
    def _lists(cls, v):
        return None if v is None else _short_list(v)

    @field_validator("timezone")
    @classmethod
    def _zone(cls, v):
        if v is None:
            return v
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("must be a time zone name such as Asia/Dhaka")
        return v


# --------------------------------------------------------------------------- #
# Defaults (lib/fleet.ts defaultFleet)
# --------------------------------------------------------------------------- #
BASE_AGENT = {
    "state": "paused", "autonomy": "approve", "schedule": "1h", "query": "", "scanKind": "all", "sources": [],
    "minMatch": 60, "minBudget": 0, "excludeKeywords": [], "tone": "professional", "instructions": "",
    "perRunLimit": 3, "followUpDays": 4,
}

DEFAULT_GUARDRAILS = {
    "killSwitch": False, "dailyActionCap": 30, "quietHours": {"enabled": True, "start": "23:00", "end": "07:00"},
    "minMatch": 40, "sources": [], "blockKeywords": [], "timezone": "UTC",
}

_CREATED = "2026-01-01T00:00:00.000Z"


def _default_agent(agent_id: str, kind: str, name: str, role: str, template: str, **extra) -> dict:
    return {**BASE_AGENT, "id": agent_id, "kind": kind, "name": name, "role": role, "createdAt": _CREATED,
            "templateId": template, **extra}


def default_agents() -> list[dict]:
    return [
        _default_agent("scout", "scout", "Scout", "Finds matching jobs and gigs", "gig-scout",
                       scanKind="all", schedule="1h", minMatch=60),
        _default_agent("writer", "writer", "Writer", "Drafts proposals for strong matches", "writer",
                       schedule="chain", perRunLimit=3, tone="professional"),
        _default_agent("applier", "applier", "Applier", "Keeps your pipeline moving", "applier",
                       schedule="6h", followUpDays=4),
        _default_agent("closer", "closer", "Closer", "Drafts replies to client messages", "closer",
                       schedule="30m", tone="friendly"),
        _default_agent("keeper", "keeper", "Account Keeper", "Watches your accounts and credits", "keeper",
                       schedule="daily"),
    ]


def default_state() -> dict:
    return {
        "agents": default_agents(), "guardrails": dict(DEFAULT_GUARDRAILS, quietHours=dict(DEFAULT_GUARDRAILS["quietHours"])),
        "queue": [], "seen": [], "usage": {"day": "", "actions": 0}, "streak": {"count": 0, "lastDay": ""},
        "lastVisitAt": "", "chat": [], "sources": {}, "setupDismissed": False, "running": {},
    }


# --------------------------------------------------------------------------- #
# Time rules (lib/fleet.ts inQuietHours, actionsLeft, blockedReason, nextRunAt)
# --------------------------------------------------------------------------- #
def _minutes(hhmm: str) -> int:
    h, m = (hhmm.split(":") + ["0"])[:2]
    return int(h or 0) * 60 + int(m or 0)


def day_key(guardrails: dict, at: datetime | None = None) -> str:
    return (at or now()).astimezone(zone(guardrails.get("timezone"))).strftime("%Y-%m-%d")


def in_quiet_hours(guardrails: dict, at: datetime | None = None) -> bool:
    quiet = guardrails.get("quietHours") or {}
    if not quiet.get("enabled"):
        return False
    start, end = _minutes(quiet.get("start", "23:00")), _minutes(quiet.get("end", "07:00"))
    if start == end:
        return False
    local = (at or now()).astimezone(zone(guardrails.get("timezone")))
    cur = local.hour * 60 + local.minute
    return start <= cur < end if start < end else (cur >= start or cur < end)


def quiet_end_after(guardrails: dict, at: datetime) -> datetime:
    """The first moment at or after `at` that is outside quiet hours."""
    tz = zone(guardrails.get("timezone"))
    end = _minutes(guardrails["quietHours"]["end"])
    local = at.astimezone(tz)
    candidate = datetime.combine(local.date(), dtime(end // 60, end % 60), tzinfo=tz)
    if candidate <= local:
        candidate += timedelta(days=1)
    return candidate.astimezone(timezone.utc)


def next_midnight(guardrails: dict, at: datetime) -> datetime:
    tz = zone(guardrails.get("timezone"))
    local = at.astimezone(tz)
    return datetime.combine(local.date() + timedelta(days=1), dtime(0, 0), tzinfo=tz).astimezone(timezone.utc)


def actions_today(state: dict, at: datetime | None = None) -> int:
    usage = state.get("usage") or {}
    return int(usage.get("actions", 0)) if usage.get("day") == day_key(state["guardrails"], at) else 0


def actions_left(state: dict, at: datetime | None = None) -> int:
    return max(0, int(state["guardrails"].get("dailyActionCap", 30)) - actions_today(state, at))


def is_running(state: dict, agent_id: str, at: datetime | None = None) -> bool:
    entry = (state.get("running") or {}).get(agent_id)
    started = parse((entry or {}).get("at"))
    return bool(started and ((at or now()) - started).total_seconds() < RUN_TIMEOUT_SECONDS)


def blocked_reason(state: dict, agent: dict, *, scheduled: bool, at: datetime | None = None) -> str | None:
    g = state["guardrails"]
    if g.get("killSwitch"):
        return "The kill switch is on."
    if agent["state"] == "stopped":
        return agent.get("stoppedReason") or "This agent is stopped."
    if scheduled:
        if agent["state"] != "running":
            return "This agent is paused."
        if agent["autonomy"] == "manual":
            return "Manual agents only run when you press Run."
        if in_quiet_hours(g, at):
            return f"Quiet hours ({g['quietHours']['start']}–{g['quietHours']['end']})."
    if agent["kind"] in ("writer", "closer") and actions_left(state, at) <= 0:
        return f"Daily cap reached ({g['dailyActionCap']} drafts). It resets at midnight."
    return None


def due_at(agent: dict) -> datetime | None:
    """When a timed agent is next due (the past means now), or None when it isn't on a timer."""
    every = SCHEDULE_SECONDS.get(agent.get("schedule", ""))
    if not every or agent.get("state") != "running" or agent.get("autonomy") == "manual":
        return None
    last = parse(agent.get("lastRunAt"))
    return last + timedelta(seconds=every) if last else datetime.min.replace(tzinfo=timezone.utc)


def next_due(state: dict, at: datetime | None = None) -> datetime | None:
    """When the scheduler should next look at this fleet: the earliest due agent, moved past quiet hours and a
    used-up daily cap, or the moment a run that is still marked running counts as interrupted."""
    at = at or now()
    g = state["guardrails"]
    times: list[datetime] = []
    for entry in (state.get("running") or {}).values():
        started = parse(entry.get("at"))
        if started:
            times.append(started + timedelta(seconds=RUN_TIMEOUT_SECONDS))
    if not g.get("killSwitch"):
        for agent in state["agents"]:
            due = due_at(agent)
            if due is None or is_running(state, agent["id"], at):
                continue
            when = max(due, at)
            if in_quiet_hours(g, when):
                when = quiet_end_after(g, when)
            if agent["kind"] in ("writer", "closer") and actions_left(state, when) <= 0:
                when = next_midnight(g, when)
            times.append(when)
    return min(times) if times else None
