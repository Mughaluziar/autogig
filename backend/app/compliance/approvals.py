"""Approval workflow (maker-checker) for decisions that move money or change financial terms.

An approval request names a subject (an early payment, a claim payout, a dispute payout, a fee change, a large
crypto-pool withdrawal, an investor payout), how many
distinct people must approve it (1, or 2 above the configured thresholds), and the risk context a reviewer needs.
Each kind registers a handler that carries out the decision; the handler is idempotent, so an execution interrupted
by a crash is finished by `reconcile()` from the scheduled jobs.

Separation of duties, enforced on every decision:
  * nobody decides their own case (the subject's user);
  * a staff member who requested an approval (proposed a fee change, resolved a dispute) can't also approve it;
  * one person counts once: a two-person approval needs two different approvers;
  * the decider must hold the kind's permission (compliance.approve, or finance.configure for fee changes).
A rejection always needs a note; so does approving while the subject has open high or critical risk flags.

FINANCE_DUAL_CONTROL=false (refused in production) drops the two-person rule and the requester rule, so a single
person can run a local demo; each such approval is marked `dual_control: "off"` in the record and the audit log.

Lifecycle: pending -> approved -> executed | failed;  pending -> rejected | expired | cancelled.
`live` is true while pending or approved-not-yet-executed, and one live request per (kind, subject) is allowed.
"""
from dataclasses import dataclass
from datetime import timedelta
from typing import Awaitable, Callable

from .. import records
from ..config import get_settings
from ..records import Unique
from . import audit
from .permissions import has

KINDS = ("advance", "claim_payout", "dispute_payout", "fee_config", "pool_withdrawal", "pool_payout",
         "income_bridge", "assistance_grant", "liquidity_allocation", "sponsored_program")
OPEN = ("pending", "approved")

approvals = records.collection(
    "compliance_approvals",
    uniques=[Unique(("kind", "subject.id"), "one_live_approval_per_subject",
                    "There is already an open approval for this.", partial={"live": True})],
    indexes=[[("status", 1), ("created_at", -1)], [("subject.user_id", 1), ("created_at", -1)],
             [("live", 1), ("expires_at", 1)]],
)


class ApprovalError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


class ExecutionRefused(Exception):
    """A handler can't carry out an approved decision for a business reason (for example the pool no longer has the
    capital). The approval ends as `failed` with this message; the handler has already put its subject in a final
    state."""


@dataclass(frozen=True)
class Handler:
    permission: str
    on_approved: Callable[[dict, dict], Awaitable[None]]
    on_rejected: Callable[[dict, dict], Awaitable[None]] | None = None
    on_expired: Callable[[dict], Awaitable[None]] | None = None


_HANDLERS: dict[str, Handler] = {}


def register(kind: str, handler: Handler) -> None:
    if kind not in KINDS:
        raise ValueError(f"Unknown approval kind {kind}")
    _HANDLERS[kind] = handler


def dual_control() -> bool:
    return bool(get_settings().finance_dual_control)


def _approvals_of(record: dict) -> list[dict]:
    return [d for d in record.get("decisions") or [] if d["decision"] == "approve"]


async def request(kind: str, *, subject_type: str, subject_id: str, subject_user_id: str | None, summary: str,
                  amount_cents: int | None, required: int, requested_by: dict, risk: dict | None = None,
                  context: dict | None = None, ttl_hours: int = 72) -> dict:
    if kind not in KINDS:
        raise ValueError(f"Unknown approval kind {kind}")
    required = max(1, min(2, int(required)))
    effective = required if dual_control() else 1
    now = records.now()
    try:
        record = await approvals.insert({
            "kind": kind, "status": "pending", "live": True,
            "subject": {"type": subject_type, "id": subject_id, "user_id": subject_user_id},
            "summary": summary[:300], "amount_cents": amount_cents, "required": effective, "policy_required": required,
            "dual_control": "on" if dual_control() else "off", "decisions": [],
            "requested_by": {"id": requested_by.get("id"), "email": requested_by.get("email", ""),
                             "kind": requested_by.get("kind", "user")},
            "risk": risk or {}, "context": context or {}, "expires_at": now + timedelta(hours=max(1, ttl_hours)),
        })
    except records.Conflict:
        raise ApprovalError("There is already an open approval for this.", 409)
    await audit.record(requested_by, "approval.requested", "approval", record["id"], user_id=subject_user_id,
                       detail={"kind": kind, "subject": f"{subject_type}:{subject_id}", "amount_cents": amount_cents,
                               "required": effective, "policy_required": required,
                               "risk_grade": (risk or {}).get("grade"),
                               "flags": [f.get("rule") for f in (risk or {}).get("flags") or []]})
    return record


async def get(approval_id: str) -> dict | None:
    return await approvals.get(approval_id)


async def live_for(kind: str, subject_id: str) -> dict | None:
    return await approvals.find_one({"kind": kind, "subject.id": subject_id, "live": True})


async def _save(record: dict, fields: dict) -> dict:
    updated = await approvals.update(record["id"], fields, expect_version=record["version"])
    if updated is None:
        raise ApprovalError("This approval changed while you were deciding. Refresh and try again.", 409)
    return updated


def _high_flags(record: dict) -> list[dict]:
    """`risk.flags` is the list risk.flag_summary() gives: [{id, rule, severity, title}]."""
    return [f for f in (record.get("risk") or {}).get("flags") or [] if f.get("severity") in ("high", "critical")]


def check_separation(record: dict, actor: dict) -> None:
    subject_user = (record.get("subject") or {}).get("user_id")
    if subject_user and actor["id"] == subject_user:
        raise ApprovalError("You can't decide your own case.", 403)
    requester = record.get("requested_by") or {}
    if dual_control() and requester.get("kind") == "staff" and requester.get("id") == actor["id"]:
        raise ApprovalError("You requested this, so someone else has to decide it.", 403)
    if any(d["by"]["id"] == actor["id"] for d in _approvals_of(record)):
        raise ApprovalError("You've already approved this. A second, different approver is needed.", 409)


async def decide(actor: dict, actor_user: dict, account: dict | None, approval_id: str, *, approve: bool,
                 note: str = "") -> dict:
    """`actor` is the audit identity; `actor_user`/`account` are used for the permission check."""
    record = await approvals.get(approval_id)
    if record is None:
        raise ApprovalError("Approval not found.", 404)
    handler = _HANDLERS.get(record["kind"])
    if handler is None:
        raise ApprovalError("This kind of approval can't be decided here.", 409)
    if not has(actor_user, account, handler.permission):
        raise ApprovalError("Your account can't decide this kind of approval.", 403)
    check_separation(record, actor)
    note = (note or "").strip()[:500]
    if record["status"] == "approved":
        return await _execute(record, actor)  # finish an interrupted execution
    if record["status"] != "pending":
        raise ApprovalError(f"This approval is {record['status']}.", 409)
    if records.aware(record["expires_at"]) <= records.now():
        await expire(record)
        raise ApprovalError("This approval expired.", 409)
    if not approve and not note:
        raise ApprovalError("Give a reason for the rejection; it's shared with the applicant.")
    if approve and _high_flags(record) and not note:
        raise ApprovalError("This case has open high or critical risk flags. Add a note explaining why you approve.")
    decision = {"by": {"id": actor["id"], "email": actor.get("email", "")}, "decision": "approve" if approve else "reject",
                "note": note, "at": records.now()}
    decisions = (record.get("decisions") or []) + [decision]
    if not approve:
        record = await _save(record, {"decisions": decisions, "status": "rejected", "live": False,
                                      "decided_at": records.now()})
        await audit.record(actor, "approval.rejected", "approval", record["id"], user_id=record["subject"]["user_id"],
                           detail={"kind": record["kind"], "subject": record["subject"]["id"], "note": note})
        if handler.on_rejected:
            await handler.on_rejected(record, actor)
        return record
    approved = len([d for d in decisions if d["decision"] == "approve"])
    final = approved >= record["required"]
    record = await _save(record, {"decisions": decisions, "status": "approved" if final else "pending",
                                  **({"decided_at": records.now()} if final else {})})
    await audit.record(actor, "approval.approved" if final else "approval.first_approval", "approval", record["id"],
                       user_id=record["subject"]["user_id"],
                       detail={"kind": record["kind"], "subject": record["subject"]["id"], "note": note,
                               "approvals": approved, "required": record["required"],
                               "dual_control": record.get("dual_control")})
    if final:
        return await _execute(record, actor)
    return record


async def _execute(record: dict, actor: dict) -> dict:
    handler = _HANDLERS[record["kind"]]
    try:
        await handler.on_approved(record, actor)
    except ExecutionRefused as exc:
        record = await _save(record, {"status": "failed", "live": False, "execution_error": str(exc)[:300],
                                      "executed_at": records.now()})
        await audit.record(actor, "approval.execution_failed", "approval", record["id"],
                           user_id=record["subject"]["user_id"], detail={"kind": record["kind"], "error": str(exc)})
        return record
    record = await _save(record, {"status": "executed", "live": False, "executed_at": records.now()})
    await audit.record(actor, "approval.executed", "approval", record["id"], user_id=record["subject"]["user_id"],
                       detail={"kind": record["kind"], "subject": record["subject"]["id"]})
    return record


async def cancel(record: dict, actor: dict, reason: str) -> dict:
    """The subject went away (the applicant withdrew, the order stopped qualifying)."""
    if record["status"] != "pending":
        return record
    record = await _save(record, {"status": "cancelled", "live": False, "cancel_reason": reason[:300]})
    await audit.record(actor, "approval.cancelled", "approval", record["id"], user_id=record["subject"]["user_id"],
                       detail={"kind": record["kind"], "reason": reason})
    return record


async def expire(record: dict) -> dict:
    from .permissions import SYSTEM
    if record["status"] != "pending":
        return record
    record = await _save(record, {"status": "expired", "live": False})
    await audit.record(SYSTEM, "approval.expired", "approval", record["id"], user_id=record["subject"]["user_id"],
                       detail={"kind": record["kind"], "subject": record["subject"]["id"]})
    handler = _HANDLERS.get(record["kind"])
    if handler and handler.on_expired:
        await handler.on_expired(record)
    return record


async def run_jobs() -> dict:
    """Expire overdue requests; finish executions interrupted after the final approval."""
    from .permissions import SYSTEM
    counts = {"approvalsExpired": 0, "approvalsExecuted": 0}
    for record in await approvals.find({"status": "pending", "expires_at": {"$lte": records.now()}}, limit=1000):
        try:
            await expire(record)
            counts["approvalsExpired"] += 1
        except ApprovalError:
            pass  # changed meanwhile; the next pass looks again
    for record in await approvals.find({"status": "approved"}, limit=1000):
        try:
            await _execute(record, SYSTEM)
            counts["approvalsExecuted"] += 1
        except ApprovalError:
            pass
    return counts


async def listing(*, status: str | None = None, kind: str | None = None, user_id: str | None = None,
                  limit: int = 200) -> list[dict]:
    query: dict = {}
    if status == "open":
        query["status"] = {"$in": list(OPEN)}
    elif status:
        query["status"] = status
    if kind:
        query["kind"] = kind
    if user_id:
        query["subject.user_id"] = user_id
    return await approvals.find(query, limit=limit)
