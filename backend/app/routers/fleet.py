"""Agent Fleet Copilot — turns a free-form instruction into one fleet action.

POST /api/fleet/copilot {message, context} -> {reply, action, aiGenerated}
POST /api/fleet/draft   {job…, tone, instructions} -> {proposal, proposalId, aiGenerated}

The browser parses common commands itself (lib/fleet-copilot.ts) and only
sends what it couldn't parse. This route asks the configured LLM (llm.py) for
a short reply plus at most one action from a fixed list. Without an LLM it
answers aiGenerated=false and the browser shows its own help.

The action is a suggestion: it's validated here against the agents the
browser sent, and the browser carries it out inside the user's guardrails.
Nothing in this route touches a marketplace, sends a message or spends money.

/fleet/draft is the Writer agent's proposal draft: the same as Job Radar's
/radar/proposal, plus the user's own prompt and rules for that agent. Drafts
are saved to the same "proposals" collection, so Job Radar lists them too.

admin_router (agency and freelancer accounts) is the fleet itself, kept and run on the
server (app/fleet): agents, guardrails, runs, approvals and the scheduler. The
contract for the page is docs/agent-fleet-server.md.
"""
import asyncio
import json
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .. import assistant, llm, ratelimit
from ..auth import current_user
from ..config import get_settings
from ..fleet import drafts, importer, model, service, store, workflow

router = APIRouter(prefix="/fleet", tags=["fleet"])

_AUTONOMY = {"manual", "assisted", "approve", "auto"}
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class AgentContext(BaseModel):
    id: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["scout", "writer", "applier", "closer", "keeper"]
    state: Literal["running", "paused", "stopped"]
    autonomy: Literal["manual", "assisted", "approve", "auto"]
    lastStatus: str = Field(default="", max_length=20)
    lastSummary: str = Field(default="", max_length=200)
    lastError: str = Field(default="", max_length=200)


class FleetContext(BaseModel):
    agents: list[AgentContext] = Field(default_factory=list, max_length=20)
    pendingApprovals: int = Field(default=0, ge=0, le=10_000)
    killSwitch: bool = False
    quietHours: str = Field(default="", max_length=40)
    dailyCap: int = Field(default=0, ge=0, le=10_000)
    actionsToday: int = Field(default=0, ge=0, le=10_000)


class CopilotBody(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    context: FleetContext = Field(default_factory=FleetContext)


_SYSTEM = """You are Copilot inside AutoGig's Agent Fleet, a control panel for a freelancer's agents:
Scout (scans job feeds), Writer (drafts proposals), Applier (follow-ups on the pipeline),
Closer (drafts inbox replies), Account Keeper (checks accounts and credits).
Agents never send anything to clients or marketplaces; drafts wait for the user's approval.

Answer the user in at most 3 short sentences, using only facts in the fleet context.
If the user asks for a change, also return ONE action. Reply with JSON only:
{"reply": "...", "action": null | {"type": ..., ...}}

Allowed actions (ids must be agent ids from the context):
{"type":"pause","ids":["<id>",...] or "all"}
{"type":"resume","ids":["<id>",...] or "all"}
{"type":"stop","ids":["<id>",...]}
{"type":"kill","on":true|false}
{"type":"run","id":"<id>","query":"<optional search keywords for a scout>","dryRun":false}
{"type":"explain","id":"<id>"}
{"type":"autonomy","id":"<id>","level":"manual"|"assisted"|"approve"|"auto"}
{"type":"cap","value":<1-500>}
{"type":"quiet","start":"HH:MM","end":"HH:MM"}
{"type":"quiet-off"}
{"type":"status"} {"type":"approvals"} {"type":"digest"} {"type":"help"}
Never invent agents, numbers or results."""


def _extract_json(text: str) -> dict | None:
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _valid_action(raw: object, agent_ids: set[str]) -> dict | None:
    """Only well-formed actions on agents the user actually has survive."""
    if not isinstance(raw, dict):
        return None
    kind = raw.get("type")

    def ids_ok(value: object, allow_all: bool) -> list[str] | str | None:
        if allow_all and value == "all":
            return "all"
        if isinstance(value, list):
            ids = [i for i in value if isinstance(i, str) and i in agent_ids]
            return ids or None
        return None

    if kind in ("pause", "resume"):
        ids = ids_ok(raw.get("ids"), allow_all=True)
        return {"type": kind, "ids": ids} if ids else None
    if kind == "stop":
        ids = ids_ok(raw.get("ids"), allow_all=False)
        return {"type": "stop", "ids": ids} if ids else None
    if kind == "kill" and isinstance(raw.get("on"), bool):
        return {"type": "kill", "on": raw["on"]}
    if kind in ("run", "explain", "autonomy"):
        agent_id = raw.get("id")
        if not isinstance(agent_id, str) or agent_id not in agent_ids:
            return None
        if kind == "explain":
            return {"type": "explain", "id": agent_id}
        if kind == "autonomy":
            level = raw.get("level")
            return {"type": "autonomy", "id": agent_id, "level": level} if level in _AUTONOMY else None
        action: dict = {"type": "run", "id": agent_id, "dryRun": raw.get("dryRun") is True}
        query = raw.get("query")
        if isinstance(query, str) and query.strip():
            action["query"] = query.strip()[:120]
        return action
    if kind == "cap":
        value = raw.get("value")
        if isinstance(value, (int, float)) and not isinstance(value, bool) and 1 <= value <= 500:
            return {"type": "cap", "value": int(value)}
        return None
    if kind == "quiet":
        start, end = raw.get("start"), raw.get("end")
        if isinstance(start, str) and isinstance(end, str) and _HHMM.match(start) and _HHMM.match(end):
            return {"type": "quiet", "start": start, "end": end}
        return None
    if kind in ("quiet-off", "status", "approvals", "digest", "help"):
        return {"type": kind}
    return None


@router.post("/copilot")
async def copilot(body: CopilotBody, user: dict = Depends(current_user)):
    if not llm.enabled():
        return {"reply": None, "action": None, "aiGenerated": False}
    context = body.context.model_dump()
    for agent in context["agents"]:
        for key in ("lastSummary", "lastError"):
            agent[key] = assistant.redact_for_draft(agent[key])
    generated = await llm.achat(
        [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": f"Fleet context: {json.dumps(context)}\n\nUser: {assistant.redact_for_draft(body.message)}"},
        ],
        max_tokens=300,
        temperature=0.2,
    )
    data = _extract_json(generated or "")
    if not data:
        return {"reply": None, "action": None, "aiGenerated": False}
    reply = data.get("reply")
    reply = reply.strip()[:600] if isinstance(reply, str) and reply.strip() else None
    action = _valid_action(data.get("action"), {a.id for a in body.context.agents})
    return {"reply": reply, "action": action, "aiGenerated": bool(reply or action)}


class DraftBody(BaseModel):
    jobId: str = Field(default="", max_length=160)
    jobTitle: str = Field(min_length=1, max_length=300)
    jobDescription: str = Field(default="", max_length=4000)
    jobUrl: str = Field(default="", max_length=1000)
    platform: str = Field(default="", max_length=100)
    matchScore: int = Field(default=0, ge=0, le=100)
    skills: str = Field(default="", max_length=1000)
    userName: str = Field(default="", max_length=160)
    tone: str = Field(default="professional", max_length=40)
    instructions: str = Field(default="", max_length=1500)


@router.post("/draft")
async def draft(body: DraftBody, user: dict = Depends(current_user)):
    res = await drafts.write_proposal(
        user, job_id=body.jobId, title=body.jobTitle, description=body.jobDescription, url=body.jobUrl,
        platform=body.platform, match_score=body.matchScore, skills=body.skills,
        tone=body.tone, instructions=body.instructions)
    return {"ok": True, **res}


# --------------------------------------------------------------------------- #
# The fleet on the server (agency and freelancer accounts)
# --------------------------------------------------------------------------- #
admin_router = APIRouter(prefix="/fleet", tags=["fleet"])

RUNS_PER_MINUTE = 20


class FleetPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    setupDismissed: bool | None = None


class RunBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dryRun: bool = False
    trigger: Literal["manual", "copilot"] = "manual"
    query: str | None = Field(default=None, max_length=120)


class AgentStateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str] | Literal["all"] = Field(max_length=model.MAX_AGENTS)
    state: model.AgentStateValue
    reason: str | None = Field(default=None, max_length=300)


class ApprovalBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["approved", "rejected"]
    body: str | None = Field(default=None, max_length=8000)


class ChatBody(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    sender: Literal["user", "copilot"] = Field(alias="from")
    text: str = Field(min_length=1, max_length=4000)
    runId: str | None = Field(default=None, max_length=64)


class ImportBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fleet: dict


async def _fleet(user: dict) -> dict:
    """The fleet as the page shows it: state, approvals (newest first) and runs (newest first)."""
    state = await store.load(user["id"])
    if any(not model.is_running(state, aid) for aid in state.get("running") or {}):
        await service.recover_stale(user["id"])
        state = await store.load(user["id"])
    approvals, runs = await asyncio.gather(store.list_approvals(user["id"]), store.list_runs(user["id"]))
    return {"fleet": store.state_out(state),
            "approvals": [store.approval_out(a) for a in approvals],
            "runs": [store.run_out(r) for r in runs]}


@admin_router.get("")
async def get_fleet(user: dict = Depends(current_user)):
    return await _fleet(user)


@admin_router.patch("")
async def patch_fleet(body: FleetPatch, user: dict = Depends(current_user)):
    changes = body.model_dump(exclude_none=True)
    state = await store.mutate(user["id"], lambda s: changes or None)
    return {"fleet": store.state_out(state)}


@admin_router.post("/visit")
async def visit(user: dict = Depends(current_user)):
    previous = await service.visit(user)
    return {"prevVisitAt": previous, "fleet": store.state_out(await store.load(user["id"]))}


@admin_router.post("/reset")
async def reset(user: dict = Depends(current_user)):
    await service.reset(user)
    return await _fleet(user)


@admin_router.post("/import")
async def import_fleet(body: ImportBody, response: Response, user: dict = Depends(current_user)):
    res = await importer.import_slice(user["id"], body.fleet)
    response.status_code = 201
    return {"imported": {k: res[k] for k in ("agents", "approvals", "runs")}, **await _fleet(user)}


@admin_router.patch("/guardrails")
async def patch_guardrails(body: model.GuardrailsPatch, user: dict = Depends(current_user)):
    changes = body.model_dump(exclude_none=True)
    state = await service.patch_guardrails(user, changes) if changes else await store.load(user["id"])
    return {"fleet": store.state_out(state)}


@admin_router.post("/agents", status_code=201)
async def add_agent(body: model.AgentIn, user: dict = Depends(current_user)):
    agent = await service.add_agent(user, body.model_dump(exclude_none=True))
    return {"agent": agent}


@admin_router.patch("/agents/{agent_id}")
async def patch_agent(agent_id: str, body: model.AgentPatch, user: dict = Depends(current_user)):
    return {"agent": await service.patch_agent(user, agent_id[:60], body.model_dump(exclude_unset=True))}


@admin_router.delete("/agents/{agent_id}")
async def remove_agent(agent_id: str, user: dict = Depends(current_user)):
    await service.remove_agent(user, agent_id[:60])
    return {"ok": True}


@admin_router.post("/agents/{agent_id}/duplicate", status_code=201)
async def duplicate_agent(agent_id: str, user: dict = Depends(current_user)):
    return {"agent": await service.duplicate_agent(user, agent_id[:60])}


@admin_router.post("/agents/state")
async def set_agent_state(body: AgentStateBody, user: dict = Depends(current_user)):
    state = await service.set_agent_state(user, body.ids, body.state, body.reason)
    return {"fleet": store.state_out(state)}


@admin_router.post("/agents/{agent_id}/run", status_code=202)
async def run_agent(agent_id: str, body: RunBody | None = None, user: dict = Depends(current_user)):
    body = body or RunBody()
    ok, wait = await ratelimit.allow("general", f"fleet-runs:{user['id']}", RUNS_PER_MINUTE)
    if not ok:
        raise HTTPException(429, "You're starting runs too quickly. Wait a moment and try again.",
                            headers={"Retry-After": str(wait)})
    run = await service.start_run(user, agent_id[:60], trigger=body.trigger, dry_run=body.dryRun, query=body.query)
    latest = await store.runs.get(run["id"], user_id=user["id"]) or run
    return {"run": store.run_out(latest), "fleet": store.state_out(await store.load(user["id"]))}


@admin_router.get("/runs")
async def list_runs(agentId: str | None = Query(default=None, max_length=60),
                    limit: int = Query(default=model.MAX_RUNS, ge=1, le=model.MAX_RUNS),
                    user: dict = Depends(current_user)):
    return {"runs": [store.run_out(r) for r in await store.list_runs(user["id"], agent_id=agentId, limit=limit)]}


@admin_router.get("/runs/{run_id}")
async def get_run(run_id: str, user: dict = Depends(current_user)):
    run = await store.runs.get(run_id[:64], user_id=user["id"])
    if run is None:
        raise HTTPException(404, "Run not found")
    return {"run": store.run_out(run)}


@admin_router.delete("/runs")
async def clear_runs(user: dict = Depends(current_user)):
    return {"removed": await service.clear_runs(user)}


@admin_router.get("/approvals")
async def list_approvals(status: Literal["pending", "approved", "rejected"] | None = None,
                         user: dict = Depends(current_user)):
    rows = await store.list_approvals(user["id"])
    return {"approvals": [store.approval_out(a) for a in rows if status is None or a["status"] == status]}


@admin_router.post("/approvals/{approval_id}")
async def resolve_approval(approval_id: str, body: ApprovalBody, user: dict = Depends(current_user)):
    row = await service.resolve_approval(user, approval_id, body.status, body.body)
    return {"approval": store.approval_out(row)}


@admin_router.post("/chat", status_code=201)
async def add_chat(body: ChatBody, user: dict = Depends(current_user)):
    return {"message": await service.add_chat(user, body.sender, body.text, body.runId)}


class WorkflowBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expectVersion: int = Field(ge=1)
    layout: dict
    edges: list
    note: str | None = Field(default=None, max_length=120)


class RestoreBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


class TemplateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    templateId: str = Field(max_length=60)


SMALL_BODY_BYTES = 2048   # restore / template bodies carry one number or one short id


def _limited_body(model_cls, limit):
    """Read the request body in chunks, count the bytes actually received (Content-Length can be missing or wrong),
    stop with 413 once over the limit, and only then parse and validate. `limit` is a number or a callable."""
    async def read(request: Request):
        cap = limit() if callable(limit) else limit
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > cap:
                raise HTTPException(413, f"That request is too large (limit {cap // 1024 or 1} KB). "
                                         "Remove some items and try again.")
        try:
            data = json.loads(bytes(raw) or b"null")
        except ValueError:
            raise HTTPException(422, "The request body must be valid JSON.")
        try:
            return model_cls.model_validate(data)
        except ValidationError as exc:
            raise RequestValidationError(exc.errors())
    return read


def _workflow_out(state: dict) -> dict:
    return {**workflow.out(state), "templates": workflow.TEMPLATES}


@admin_router.get("/workflow")
async def get_workflow(user: dict = Depends(current_user)):
    return _workflow_out(await store.load(user["id"]))


@admin_router.put("/workflow")
async def put_workflow(body: WorkflowBody = Depends(_limited_body(WorkflowBody, lambda: get_settings().fleet_workflow_max_body_bytes)),
                       user: dict = Depends(current_user)):
    state = await store.mutate(user["id"], lambda s: workflow.save(s, body.expectVersion, body.layout, body.edges,
                                                                   body.note or ""))
    return _workflow_out(state)


@admin_router.post("/workflow/restore")
async def restore_workflow(body: RestoreBody = Depends(_limited_body(RestoreBody, SMALL_BODY_BYTES)),
                           user: dict = Depends(current_user)):
    return _workflow_out(await store.mutate(user["id"], lambda s: workflow.restore(s, body.version)))


@admin_router.post("/workflow/template")
async def template_workflow(body: TemplateBody = Depends(_limited_body(TemplateBody, SMALL_BODY_BYTES)),
                            user: dict = Depends(current_user)):
    return _workflow_out(await store.mutate(user["id"], lambda s: workflow.apply_template(s, body.templateId)))
