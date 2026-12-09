"""Compliance dashboard API (staff). SIMULATED SETTLEMENT: decisions here move ledger entries only.

Every route needs a staff permission (compliance/permissions.py); platform owners hold all of them. Separation of
duties is enforced in the services: nobody decides their own case or approves their own request, and two-person
approvals need two different people.

GET  /api/compliance/me                                   my permissions and staff roles (any signed-in user)
GET  /api/compliance/overview                             KPIs                                     compliance.view
GET  /api/compliance/approvals?status=&kind=              approval queue                           compliance.view
GET  /api/compliance/approvals/{id}
POST /api/compliance/approvals/{id}/decision              {approve, note}   compliance.approve / finance.configure
GET  /api/compliance/flags?status=&severity=&userId=      risk flags                               compliance.view
POST /api/compliance/flags/{id}                           {action, note}                           compliance.review
GET  /api/compliance/verifications?status=&type=          verification checks                      compliance.view
POST /api/compliance/verifications/{id}/review            {decision, note}                         compliance.review
GET  /api/compliance/disputes?status=                     protection disputes                      compliance.view
GET  /api/compliance/disputes/{id}
POST /api/compliance/disputes/{id}/messages               {text}                                   compliance.review
POST /api/compliance/disputes/{id}/status                 {status}                                 compliance.review
POST /api/compliance/disputes/{id}/resolve                {outcome, note, payoutCents?}            compliance.approve
GET  /api/compliance/advances?status=   GET /advances/{id}                                         compliance.view
GET  /api/compliance/claims?status=                                                                compliance.view
GET  /api/compliance/users/{userId}                       one person's case                        compliance.view
GET  /api/compliance/audit?...          GET /audit/verify   GET /audit/export.csv      view / audit.export
GET  /api/compliance/config             GET /config/history                                        compliance.view
POST /api/compliance/config/proposals   POST /config/proposals/{id}/withdraw                       finance.configure
GET  /api/compliance/staff              POST /api/compliance/staff/{userId}  {roles}     view / staff.manage
GET  /api/compliance/ledger-integrity                                                              compliance.view
GET  /api/compliance/providers          POST /providers/dispatch   POST /providers/operations/{id}/retry
POST /api/compliance/run-jobs                                                                      finance.configure
"""
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from ..auth import current_user
from ..capital import disputes as dispute_service, service as capital_service, store as capital_store
from ..compliance import approvals, audit, dashboard, finance_config, permissions, risk
from ..compliance.permissions import actor_of, require
from ..config import get_settings
from ..providers import outbox, registry, webhooks
from ..verification import service as verification
from .capital import _iso, _out, advance_out

router = APIRouter(prefix="/compliance", tags=["compliance"])

VIEW, REVIEW, APPROVE = require("compliance.view"), require("compliance.review"), require("compliance.approve")
CONFIGURE, EXPORT, STAFF = require("finance.configure"), require("audit.export"), require("staff.manage")
_ERRORS = (approvals.ApprovalError, risk.FlagError, verification.VerificationError, dispute_service.DisputeError,
           finance_config.ConfigError, outbox.OutboxError, capital_service.CapitalError)


def _fail(exc) -> JSONResponse:
    content = {"detail": str(exc)}
    if getattr(exc, "problems", None):
        content["problems"] = exc.problems
    if getattr(exc, "reasons", None):
        content["reasons"] = exc.reasons
    return JSONResponse(status_code=getattr(exc, "status", 422), content=content)


async def _call(coro):
    try:
        return await coro
    except _ERRORS as exc:
        return _fail(exc)


def approval_out(record: dict) -> dict:
    out = _out(record, drop=("version", "live"))
    approvals_given = [d for d in record.get("decisions") or [] if d["decision"] == "approve"]
    out["approvalsGiven"] = len(approvals_given)
    out["awaitingSecond"] = record["status"] == "pending" and len(approvals_given) >= 1
    return out


def check_out(check: dict) -> dict:
    return _out(check, drop=("version", "inflight", "fingerprint")) | {"userId": check["user_id"]}


def flag_out(flag: dict) -> dict:
    return _out(flag, drop=("version", "dedupe_key")) | {"userId": flag.get("user_id")}


def dispute_out(dispute: dict) -> dict:
    return _out(dispute, drop=("version", "subject_key")) | {"userId": dispute["user_id"]}


def operation_out(op: dict) -> dict:
    return _out(op, drop=("version", "lease_until")) | {"userId": op.get("user_id")}


# ------------------------------------------------------------------------------------------------------------ identity
@router.get("/me")
async def me(request: Request, user: dict = Depends(current_user)):
    account = getattr(request.state, "account", None)
    return {"permissions": sorted(permissions.permissions_for(user, account)),
            "staffRoles": permissions.staff_roles_of(account), "owner": "staff.manage" in permissions.permissions_for(
                user, account), "dualControl": approvals.dual_control()}


@router.get("/overview")
async def overview(staff: dict = Depends(VIEW)):
    return _iso(await dashboard.overview())


# ----------------------------------------------------------------------------------------------------------- approvals
class DecisionBody(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=500)


@router.get("/approvals")
async def list_approvals(status: str | None = Query(default="open", max_length=20),
                         kind: str | None = Query(default=None, max_length=20), staff: dict = Depends(VIEW)):
    return [approval_out(a) for a in await approvals.listing(status=status, kind=kind)]


@router.get("/approvals/{approval_id}")
async def get_approval(approval_id: str, staff: dict = Depends(VIEW)):
    record = await approvals.get(approval_id)
    if record is None:
        return JSONResponse(status_code=404, content={"detail": "Approval not found."})
    return approval_out(record)


@router.post("/approvals/{approval_id}/decision")
async def decide(approval_id: str, body: DecisionBody, request: Request, staff: dict = Depends(VIEW)):
    result = await _call(approvals.decide(actor_of(staff), staff, getattr(request.state, "account", None), approval_id,
                                          approve=body.approve, note=body.note))
    return result if isinstance(result, JSONResponse) else approval_out(result)


# --------------------------------------------------------------------------------------------------------------- flags
class FlagBody(BaseModel):
    action: str = Field(max_length=20)
    note: str = Field(default="", max_length=500)


@router.get("/flags")
async def list_flags(status: str | None = Query(default="open", max_length=20),
                     severity: str | None = Query(default=None, max_length=10),
                     user_id: str | None = Query(default=None, alias="userId", max_length=64), staff: dict = Depends(VIEW)):
    query: dict = {}
    if status == "open":
        query["live"] = True
    elif status:
        query["status"] = status
    if severity:
        query["severity"] = severity
    if user_id:
        query["user_id"] = user_id
    return [flag_out(f) for f in await risk.flags.find(query, limit=500)]


@router.post("/flags/{flag_id}")
async def triage_flag(flag_id: str, body: FlagBody, staff: dict = Depends(REVIEW)):
    result = await _call(risk.update_flag(actor_of(staff), flag_id, body.action, body.note))
    return result if isinstance(result, JSONResponse) else flag_out(result)


# ------------------------------------------------------------------------------------------------------- verification
class ReviewBody(BaseModel):
    decision: str = Field(max_length=20)
    note: str = Field(default="", max_length=500)


@router.get("/verifications")
async def list_verifications(status: str | None = Query(default="in_review", max_length=20),
                             type: str | None = Query(default=None, max_length=20), staff: dict = Depends(VIEW)):
    query: dict = {}
    if status and status != "all":
        query["status"] = status
    if type:
        query["type"] = type
    rows = [check_out(c) for c in await verification.checks.find(query, limit=500)]
    if status in ("in_review", "all", None) and type in (None, "identity"):
        # Identity submitted through the earlier operator-review form (Capital) waits here too.
        for p in await capital_service.pending_verifications():
            kyc = p.get("kyc") or {}
            rows.append({"id": f"legacy:{p['user_id']}", "userId": p["user_id"], "type": "identity",
                         "status": "in_review", "method": "operator_review", "provider": "autopilot",
                         "input": {"legal_name": kyc.get("legal_name"), "country": kyc.get("country")},
                         "legacy": True, "createdAt": _iso(kyc.get("submitted_at"))})
    return rows


@router.post("/verifications/{check_id}/review")
async def review_verification(check_id: str, body: ReviewBody, staff: dict = Depends(REVIEW)):
    if check_id.startswith("legacy:"):
        user_id = check_id.split(":", 1)[1]
        if user_id == staff["id"]:
            return JSONResponse(status_code=403, content={"detail": "You can't review your own verification."})
        if body.decision not in ("pass", "fail"):
            return JSONResponse(status_code=422, content={"detail": "Decide pass or fail."})
        result = await _call(capital_service.review_verification(staff, user_id, body.decision == "pass", body.note))
        if isinstance(result, JSONResponse):
            return result
        return {"id": check_id, "status": "passed" if body.decision == "pass" else "failed"}
    result = await _call(verification.review(actor_of(staff), check_id, body.decision, body.note))
    return result if isinstance(result, JSONResponse) else check_out(result)


# ------------------------------------------------------------------------------------------------------------ disputes
class MessageBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class StatusBody(BaseModel):
    status: str = Field(max_length=30)


class ResolveBody(BaseModel):
    outcome: str = Field(max_length=20)
    note: str = Field(default="", max_length=1000)
    payout_cents: int | None = Field(default=None, alias="payoutCents", gt=0)


@router.get("/disputes")
async def list_disputes(status: str | None = Query(default="open", max_length=30), staff: dict = Depends(VIEW)):
    return [dispute_out(d) for d in await dispute_service.listing(status=status)]


@router.get("/disputes/{dispute_id}")
async def get_dispute(dispute_id: str, staff: dict = Depends(VIEW)):
    result = await _call(dispute_service.get_for(None, dispute_id))
    return result if isinstance(result, JSONResponse) else dispute_out(result)


@router.post("/disputes/{dispute_id}/messages")
async def dispute_message(dispute_id: str, body: MessageBody, staff: dict = Depends(REVIEW)):
    result = await _call(dispute_service.add_message(actor_of(staff), dispute_id, body.text, staff=True))
    return result if isinstance(result, JSONResponse) else dispute_out(result)


@router.post("/disputes/{dispute_id}/status")
async def dispute_status(dispute_id: str, body: StatusBody, staff: dict = Depends(REVIEW)):
    result = await _call(dispute_service.set_status(actor_of(staff), dispute_id, body.status))
    return result if isinstance(result, JSONResponse) else dispute_out(result)


@router.post("/disputes/{dispute_id}/resolve")
async def resolve_dispute(dispute_id: str, body: ResolveBody, staff: dict = Depends(APPROVE)):
    result = await _call(dispute_service.resolve(actor_of(staff), dispute_id, outcome=body.outcome, note=body.note,
                                                 payout_cents=body.payout_cents))
    return result if isinstance(result, JSONResponse) else dispute_out(result)


# ------------------------------------------------------------------------------------------------ advances and claims
@router.get("/advances")
async def list_advances(status: str | None = Query(default=None, max_length=20), staff: dict = Depends(VIEW)):
    query = {"status": status} if status else {}
    return [advance_out(a) | {"userId": a["user_id"]} for a in await capital_store.find("capital_advances", query)
            if a["status"] != "expired" or status == "expired"]


@router.get("/advances/{advance_id}")
async def get_advance(advance_id: str, staff: dict = Depends(VIEW)):
    from .capital import advance_detail_out
    result = await _call(capital_service.advance_detail(None, advance_id))
    return result if isinstance(result, JSONResponse) else advance_detail_out(result) | {
        "userId": result["advance"]["user_id"]}


@router.get("/claims")
async def list_claims(status: str | None = Query(default=None, max_length=20), staff: dict = Depends(VIEW)):
    query = {"status": status} if status else {}
    return [_out(c, drop=("version",)) | {"userId": c["user_id"]} for c in await capital_store.find("capital_claims", query)]


# --------------------------------------------------------------------------------------------------------------- users
@router.get("/users/{user_id}")
async def user_case(user_id: str, staff: dict = Depends(VIEW)):
    case = await dashboard.user_case(user_id[:64])
    state = case["verification"]
    return {
        "account": _iso(case["account"]),
        "verification": {"level": state["level"], "identityOk": state["identity_ok"], "bankOk": state["bank_ok"],
                         "incomeOk": state["income_ok"], "backgroundOk": state["background_ok"],
                         "legacyIdentity": state["legacy_identity"],
                         "checks": {t: check_out(c) if c else None for t, c in state["checks"].items()},
                         "bankAccounts": [_out(a, drop=("version", "user_id", "micro_deposits", "routing", "fingerprint"))
                                          for a in state["bank_accounts"]]},
        "flags": [flag_out(f) for f in case["flags"]],
        "approvals": [approval_out(a) for a in case["approvals"]],
        "advances": [advance_out(a) for a in case["advances"]],
        "coverages": [_out(c) for c in case["coverages"]],
        "claims": [_out(c) for c in case["claims"]],
        "disputes": [dispute_out(d) for d in case["disputes"]],
        "operations": [operation_out(o) for o in case["operations"]],
        "audit": case["audit"],
    }


# --------------------------------------------------------------------------------------------------------------- audit
def _audit_filters(action, subject_type, subject_id, user_id, actor_id, since, until) -> dict:
    return {"action": action, "subject_type": subject_type, "subject_id": subject_id, "user_id": user_id,
            "actor_id": actor_id, "since": since, "until": until}


@router.get("/audit")
async def audit_log(action: str | None = Query(default=None, max_length=60),
                    subject_type: str | None = Query(default=None, alias="subjectType", max_length=40),
                    subject_id: str | None = Query(default=None, alias="subjectId", max_length=80),
                    user_id: str | None = Query(default=None, alias="userId", max_length=64),
                    actor_id: str | None = Query(default=None, alias="actorId", max_length=64),
                    since: str | None = Query(default=None, max_length=30), until: str | None = Query(default=None, max_length=30),
                    before: int | None = Query(default=None, ge=1), limit: int = Query(default=100, ge=1, le=500),
                    staff: dict = Depends(VIEW)):
    rows = await audit.query(limit=limit, before=before,
                             **_audit_filters(action, subject_type, subject_id, user_id, actor_id, since, until))
    return {"entries": rows, "nextBefore": rows[-1]["seq"] if len(rows) == limit else None}


@router.get("/audit/verify")
async def audit_verify(staff: dict = Depends(EXPORT)):
    result = await audit.verify_chain()
    await audit.record(actor_of(staff), "audit.verified", "audit", "chain",
                       detail={"ok": result["ok"], "checked": result["checked"]})
    return result


@router.get("/audit/export.csv")
async def audit_export(action: str | None = Query(default=None, max_length=60),
                       subject_type: str | None = Query(default=None, alias="subjectType", max_length=40),
                       user_id: str | None = Query(default=None, alias="userId", max_length=64),
                       since: str | None = Query(default=None, max_length=30), until: str | None = Query(default=None, max_length=30),
                       staff: dict = Depends(EXPORT)):
    filters = _audit_filters(action, subject_type, None, user_id, None, since, until)
    body = await audit.export_csv(**filters)
    await audit.record(actor_of(staff), "audit.exported", "audit", "export",
                       detail={k: v for k, v in filters.items() if v})
    return PlainTextResponse(body, media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="compliance-audit.csv"',
                                      "Cache-Control": "no-store"})


# -------------------------------------------------------------------------------------------------------------- config
class ProposalBody(BaseModel):
    config: dict
    reason: str = Field(min_length=1, max_length=500)


@router.get("/config")
async def get_config(staff: dict = Depends(VIEW)):
    active = await finance_config.current()
    proposal = await finance_config.versions.find_one({"status": "proposed"})
    return _iso({"active": active, "proposal": _out(proposal, drop=("version", "slot")) if proposal else None,
                 "bounds": {k: (v if not isinstance(v, tuple) else list(v)) for k, v in finance_config.HARD_BOUNDS.items()},
                 "dualControl": approvals.dual_control(), "provisional": True})


@router.get("/config/history")
async def config_history(staff: dict = Depends(VIEW)):
    return [_out(v, drop=("version", "slot")) for v in await finance_config.history()]


@router.post("/config/proposals")
async def propose_config(body: ProposalBody, staff: dict = Depends(CONFIGURE)):
    result = await _call(finance_config.propose(actor_of(staff), body.config, body.reason))
    return result if isinstance(result, JSONResponse) else _out(result, drop=("version", "slot"))


@router.post("/config/proposals/{proposal_id}/withdraw")
async def withdraw_config(proposal_id: str, staff: dict = Depends(CONFIGURE)):
    result = await _call(finance_config.withdraw(actor_of(staff), proposal_id))
    return result if isinstance(result, JSONResponse) else _out(result, drop=("version", "slot"))


# --------------------------------------------------------------------------------------------------------------- staff
class StaffBody(BaseModel):
    roles: list[str] = Field(max_length=len(permissions.STAFF_ROLES))


@router.get("/staff")
async def staff_list(staff: dict = Depends(VIEW)):
    return {"owners": sorted(get_settings().owner_email_set), "members": await permissions.staff_members(),
            "roles": {k: {"label": v["label"], "permissions": sorted(v["permissions"])}
                      for k, v in permissions.STAFF_ROLES.items()},
            "permissions": permissions.PERMISSIONS}


@router.post("/staff/{user_id}")
async def set_staff(user_id: str, body: StaffBody, owner: dict = Depends(STAFF)):
    if user_id == owner["id"]:
        return JSONResponse(status_code=403, content={"detail": "Owners already hold every permission."})
    return await permissions.set_staff_roles(owner, user_id, body.roles)


# ------------------------------------------------------------------------------------------------ integrity, providers
@router.get("/ledger-integrity")
async def ledger_integrity(staff: dict = Depends(VIEW)):
    return await dashboard.ledger_integrity()


@router.get("/providers")
async def providers(staff: dict = Depends(VIEW)):
    return {"readiness": registry.readiness(), "operations": await outbox.summary(),
            "recent": [operation_out(o) for o in await outbox.operations.find({}, limit=50)],
            "events": [_out(e, drop=("version",)) for e in await webhooks.recent(30)]}


@router.post("/providers/dispatch")
async def dispatch(staff: dict = Depends(CONFIGURE)):
    return await outbox.dispatch_due()


@router.post("/providers/operations/{op_id}/retry")
async def retry_operation(op_id: str, staff: dict = Depends(CONFIGURE)):
    result = await _call(outbox.retry(actor_of(staff), op_id))
    return result if isinstance(result, JSONResponse) else operation_out(result)


@router.post("/run-jobs")
async def run_jobs(staff: dict = Depends(CONFIGURE)):
    return await capital_service.run_jobs()
