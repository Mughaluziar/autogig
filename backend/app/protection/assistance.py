"""Emergency assistance: one-off grants from a platform-funded program. SIMULATED: no money moves.

A grant is not insurance (nobody pays a premium for it, and no member is promised one) and not an advance (it is never
repaid). It is paid only from the assistance fund in the protection ledger: never from premiums, savings, lending capital
or investments.

  apply      the member picks a kind (medical, hardship, equipment, fraud recovery, bereavement) and an amount up to the
             kind's maximum, after accepting the program disclosure; at most one open request per kind, at most
             MAX_GRANTS_12M paid grants in 12 months
  documents  up to MAX_DOCS PDF/PNG/JPEG files, type from the file's own bytes; a file already used in another member's
             request raises a risk flag (a classic duplicate-receipt fraud)
  approval   compliance approval (two approvers at or above DUAL_FROM_CENTS, or when signals are present)
  reserve    on approval the amount is reserved in the assistance fund; the fund's cash can't go below zero and the
             month's grants can't pass the monthly budget, both checked inside the ledger's serialised section
  payout     through the payout partner adapter; settled at once or later by its signed webhook (payout.settled/failed).
             A failed payout returns the reservation to the fund and can be retried by benefits operations
"""
import hashlib
from datetime import timedelta

from .. import db, records, repo
from ..compliance import approvals, audit, risk
from ..compliance.permissions import SYSTEM
from ..credit.service import CreditError, sniff_document
from ..verification import service as verification
from . import catalog, consents, earnings, fieldcrypt, ledger, store
from .partners import registry
from .partners.base import PartnerRefused, PartnerUnavailable

KIND = "assistance_grant"
DISCLOSURE = "disclosure:assistance_program"
PAYOUT_PARTNER = "sandbox_payouts"
CASH, FUNDING, RESERVED, PAID = "assistance:cash", "assistance:funding", "assistance:reserved", "assistance:grants_paid"
MIN_GRANT = 50_00
DUAL_FROM_CENTS = 750_00
MAX_GRANTS_12M = 2
MIN_ACCOUNT_AGE_DAYS = 30
MAX_DOCS, MAX_DOC_BYTES = 3, 2 * 1024 * 1024
DEFAULT_MONTHLY_BUDGET = 10_000_00
OPEN = ("submitted", "approved", "paying")
STATUSES = ("submitted", "approved", "paying", "paid", "payout_failed", "declined", "withdrawn", "expired")


class AssistanceError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _usd(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def _month(at=None) -> str:
    return (at or records.now()).strftime("%Y-%m")


# ----------------------------------------------------------------------------------------------------------- budget
async def budget() -> dict:
    """The program's money and this month's use of it. The budget figure itself lives on the program record."""
    program = await _program()
    bal = await ledger.balances()
    month = _month()
    granted = sum(a["amount_cents"] for a in await store.assistance_applications.find({"approved_month": month}, limit=5000)
                  if a["status"] in ("approved", "paying", "paid"))
    return {"cashCents": ledger.balance(bal, CASH), "reservedCents": ledger.balance(bal, RESERVED),
            "paidCents": ledger.balance(bal, PAID), "fundedCents": -ledger.balance(bal, FUNDING),
            "monthlyBudgetCents": program["monthly_budget_cents"], "grantedThisMonthCents": granted,
            "month": month, "settlement": "simulated"}


async def _program() -> dict:
    row = await store.settings.find_one({"key": "assistance_program"})
    if row:
        return row
    try:
        return await store.settings.insert({"key": "assistance_program", "monthly_budget_cents": DEFAULT_MONTHLY_BUDGET})
    except records.Conflict:
        return await store.settings.find_one({"key": "assistance_program"})


async def set_monthly_budget(actor: dict, cents: int) -> dict:
    if not 0 <= cents <= 1_000_000_00:
        raise AssistanceError("Enter a monthly budget between $0 and $1,000,000.", 422)
    program = await _program()
    out = await store.settings.update(program["id"], {"monthly_budget_cents": cents}, expect_version=program["version"])
    if out is None:
        raise AssistanceError("The program changed meanwhile.", 409)
    await audit.record(actor, "assistance.budget_set", "assistance_program", program["id"],
                       detail={"before": program["monthly_budget_cents"], "after": cents})
    return out


async def fund(actor: dict, cents: int, source: str, idem: str) -> dict:
    """Finance puts money into the program (simulated). Only `assistance:*` accounts move: no other fund can top it up."""
    if not 1_00 <= cents <= 1_000_000_00:
        raise AssistanceError("Enter an amount between $1 and $1,000,000.", 422)
    if source not in ("platform", "sponsor", "donation"):
        raise AssistanceError("The source is platform, sponsor or donation.", 422)
    entry = await ledger.post("assistance", "assistance_funded", [ledger.line(CASH, cents), ledger.line(FUNDING, -cents)],
                              memo=f"Assistance program funded {_usd(cents)} ({source})", refs={"source": source},
                              idem=f"assistance:fund:{idem}")
    await audit.record(actor, "assistance.funded", "assistance_program", "assistance", detail={"cents": cents, "source": source})
    return entry


# ------------------------------------------------------------------------------------------------------- eligibility
async def eligibility(user: dict) -> dict:
    reasons = []
    from .. import auth
    if user.get("role") not in ("freelancer", "admin") or auth.is_owner(user):
        reasons.append("Emergency assistance is for freelancer and agency accounts.")
    if await verification.level_for(user["id"]) < 1:
        reasons.append("Verify your identity first (Verification, level 1).")
    account = await db.find_user_by_id(user["id"]) or {}
    created = earnings.when(account.get("created_at"))
    if created and records.now() - created < timedelta(days=MIN_ACCOUNT_AGE_DAYS):
        reasons.append(f"Accounts can ask for assistance after {MIN_ACCOUNT_AGE_DAYS} days.")
    history = await earnings.history(user["id"], months=12)
    if history["summary"]["monthsWithIncome12"] < 1:
        reasons.append("At least one month of verified income in the last 12 months is needed.")
    since = records.now() - timedelta(days=365)
    mine = await store.assistance_applications.find({"user_id": user["id"]}, limit=200)
    paid = [a for a in mine if a["status"] == "paid" and records.aware(a.get("paid_at")) and records.aware(a["paid_at"]) >= since]
    if len(paid) >= MAX_GRANTS_12M:
        reasons.append(f"At most {MAX_GRANTS_12M} grants are paid to a member in 12 months.")
    return {"eligible": not reasons, "reasons": reasons, "kinds": catalog.ASSISTANCE_KINDS,
            "grantsPaid12m": len(paid), "settlement": "simulated"}


# ------------------------------------------------------------------------------------------------------- applications
async def apply(user: dict, *, kind: str, amount_cents: int, description: str, idem: str = "") -> dict:
    await consents.require(user["id"], DISCLOSURE)
    spec = catalog.ASSISTANCE_KINDS.get(kind)
    if spec is None:
        raise AssistanceError("Choose a kind of assistance.", 422)
    if idem:
        prior = await store.assistance_applications.find_one({"user_id": user["id"], "idem": idem})
        if prior:
            return prior
    elig = await eligibility(user)
    if not elig["eligible"]:
        raise AssistanceError(" ".join(elig["reasons"]), 403)
    if not MIN_GRANT <= amount_cents <= spec["max_cents"]:
        raise AssistanceError(f"{spec['label']}: ask for {_usd(MIN_GRANT)} to {_usd(spec['max_cents'])}.", 422)
    text = " ".join((description or "").split())[:1000]
    if len(text) < 20:
        raise AssistanceError("Describe what happened in a sentence or two (at least 20 characters).", 422)
    try:
        app = await store.assistance_applications.insert({
            "user_id": user["id"], "kind": kind, "kind_label": spec["label"], "amount_cents": amount_cents,
            "description": text, "status": "submitted", "open": True, "idem": idem or None, "documents": 0,
            "settlement": "simulated"})
    except records.Conflict:
        raise AssistanceError("You already have an open request of this kind.", 409)
    recent = [a for a in await store.assistance_applications.find({"user_id": user["id"]}, limit=200)
              if records.aware(a["created_at"]) >= records.now() - timedelta(days=365)]
    signals = []
    if len(recent) >= 3:
        signals.append({"id": "assistance.repeat", "rule": "assistance.repeat", "severity": "medium",
                        "title": "Several assistance requests in 12 months"})
        await risk.raise_flag("assistance.repeat", user_id=user["id"], subject_type="assistance_application",
                              subject_id=app["id"], detail={"requests_12m": len(recent)}, dedupe=f"assistance.repeat:{user['id']}")
    flags = risk.flag_summary(await risk.open_flags(user["id"]))
    try:
        approval = await approvals.request(
            KIND, subject_type="assistance_application", subject_id=app["id"], subject_user_id=user["id"],
            summary=f"{spec['label']} grant {_usd(amount_cents)}", amount_cents=amount_cents,
            required=2 if amount_cents >= DUAL_FROM_CENTS or signals or flags else 1,
            requested_by={"id": user["id"], "email": "", "kind": "user"},
            risk={"flags": flags + signals}, context={"kind": kind, "description": text}, ttl_hours=120)
    except approvals.ApprovalError:
        await store.assistance_applications.update(app["id"], {"status": "withdrawn", "open": False}, expect_version=app["version"])
        raise AssistanceError("This request is already waiting for review.", 409)
    app = await store.assistance_applications.update(app["id"], {"approval_id": approval["id"]}, expect_version=app["version"]) or app
    await audit.record(user, "assistance.applied", "assistance_application", app["id"], user_id=user["id"],
                       detail={"kind": kind, "amount_cents": amount_cents})
    await repo.notify(user["id"], "Assistance request received",
                      "A reviewer will look at it; you can add documents while you wait. (Simulated.)", "info")
    return app


def check_file(label: str, data: bytes) -> tuple[str, str, str]:
    """A supporting file's label, MIME type and extension, the type read from the file's own bytes. Shared by assistance
    requests and insurance claims (insurance.add_claim_document)."""
    label = " ".join((label or "").split())[:80]
    if not label:
        raise AssistanceError("Give the document a short label.", 422)
    if not data or len(data) > MAX_DOC_BYTES:
        raise AssistanceError(f"Each file must be between 1 byte and {MAX_DOC_BYTES // (1024 * 1024)} MB.", 422)
    try:
        mime, ext = sniff_document(data)
    except CreditError as exc:
        raise AssistanceError(str(exc), 422)
    return label, mime, ext


async def store_file(user_id: str, label: str, data: bytes, mime: str, ext: str, **link) -> tuple[dict, list[dict]]:
    """Store one supporting file, encrypted (fieldcrypt), in assistance_documents. `link` names what it supports
    (application_id or claim_id). Returns the stored row without its body, and other members' files with the same bytes."""
    digest = hashlib.sha256(data).hexdigest()
    reused = [d for d in await store.assistance_documents.find({"sha256": digest}, limit=20) if d["user_id"] != user_id]
    doc = await store.assistance_documents.insert({
        "user_id": user_id, "application_id": None, **link, "label": label, "mime": mime, "ext": ext, "size": len(data),
        "sha256": digest, "data": fieldcrypt.seal_bytes(data), "encrypted": fieldcrypt.available()})
    return {k: v for k, v in doc.items() if k != "data"}, reused


async def add_document(user: dict, app_id: str, label: str, data: bytes) -> dict:
    app = await store.assistance_applications.get(app_id)
    if not app or app["user_id"] != user["id"] or app["status"] != "submitted":
        raise AssistanceError("Documents can be added while the request is waiting for review.", 404)
    label, mime, ext = check_file(label, data)
    existing = await store.assistance_documents.find({"application_id": app_id}, limit=20)
    if len(existing) >= MAX_DOCS:
        raise AssistanceError(f"At most {MAX_DOCS} documents per request.", 409)
    doc, reused = await store_file(user["id"], label, data, mime, ext, application_id=app_id)
    await store.assistance_applications.update(app_id, {"documents": len(existing) + 1}, expect_version=app["version"])
    if reused:
        await risk.raise_flag("assistance.duplicate_document", user_id=user["id"], subject_type="assistance_application",
                              subject_id=app_id, detail={"other_requests": len(reused)},
                              dedupe=f"assistance.duplicate_document:{app_id}")
    await audit.record(user, "assistance.document_added", "assistance_document", doc["id"], user_id=user["id"],
                       detail={"size": len(data), "mime": mime})
    return doc


async def documents(app_id: str) -> list[dict]:
    rows = await store.assistance_documents.find({"application_id": app_id}, limit=20)
    return [{k: v for k, v in r.items() if k != "data"} for r in rows]


async def document(user: dict, doc_id: str, *, staff: bool) -> dict:
    doc = await store.assistance_documents.get(doc_id)
    if not doc or (not staff and doc["user_id"] != user["id"]):
        raise AssistanceError("Document not found.", 404)
    if staff and doc["user_id"] != user["id"]:
        await audit.record(user, "assistance.document_viewed", "assistance_document", doc_id, user_id=doc["user_id"])
    return {**doc, "data": fieldcrypt.open_bytes(doc.get("data"))}


async def withdraw(user: dict, app_id: str) -> dict:
    app = await store.assistance_applications.get(app_id)
    if not app or app["user_id"] != user["id"] or app["status"] != "submitted":
        raise AssistanceError("There is no waiting request to withdraw.", 404)
    pending = await approvals.live_for(KIND, app_id)
    if pending and pending["status"] == "approved":
        raise AssistanceError("It was just approved and is being paid.", 409)
    out = await _move(app, {"status": "withdrawn", "open": False}, ("submitted",))
    if pending:
        await approvals.cancel(pending, {"id": user["id"], "kind": "user"}, "Withdrawn by the member")
    return out or app


async def _move(app: dict, fields: dict, expect: tuple[str, ...]) -> dict | None:
    current = await store.assistance_applications.get(app["id"])
    if not current or current["status"] not in expect:
        return None
    return await store.assistance_applications.update(app["id"], fields, expect_version=current["version"])


# ---------------------------------------------------------------------------------------------------- approval hooks
async def _approve(approval: dict, actor: dict) -> None:
    app = await store.assistance_applications.get(approval["subject"]["id"])
    if app is None:
        raise approvals.ExecutionRefused("The request no longer exists.")
    if app["status"] in ("paying", "paid"):
        return
    if app["status"] == "submitted":
        program = await _program()
        month = _month()
        amount = app["amount_cents"]
        used = f"assistance:month:{month}"     # this month's approved grants, so the budget is checked with the money

        def within_budget(after: dict) -> None:
            if ledger.balance(after, CASH) < 0:
                raise ledger.LedgerRejected("The assistance fund doesn't have enough money right now.")
            if ledger.balance(after, used) > program["monthly_budget_cents"]:
                raise ledger.LedgerRejected("This month's assistance budget is used up.")

        try:
            # The month lines are written by the same serialised ledger entry as the reservation: approvals arriving
            # together can't each see an unused budget.
            await ledger.post("assistance", "assistance_reserved",
                              [ledger.line(RESERVED, amount), ledger.line(CASH, -amount),
                               ledger.line(used, amount), ledger.line("assistance:month_offset", -amount)],
                              memo=f"{app['kind_label']} grant approved", refs={"application_id": app["id"], "user_id": app["user_id"]},
                              idem=f"assistance:reserve:{app['id']}", check=within_budget)
        except ledger.LedgerRejected as exc:
            await _move(app, {"status": "declined", "open": False, "decision_note": str(exc)}, ("submitted",))
            await repo.notify(app["user_id"], "Assistance request couldn't be paid",
                              f"It was approved, but {str(exc)[0].lower()}{str(exc)[1:]} You can ask again next month. (Simulated.)",
                              "warning")
            raise approvals.ExecutionRefused(str(exc))
        app = await _move(app, {"status": "approved", "approved_month": month, "approved_at": records.now()}, ("submitted",)) \
            or await store.assistance_applications.get(app["id"])
    await pay(app, actor)


async def pay(app: dict, actor: dict) -> dict:
    """Send an approved grant through the payout partner. Settled at once, or later by the partner's signed webhook."""
    if app["status"] not in ("approved", "payout_failed"):
        return app
    if app["status"] == "payout_failed":            # re-reserve what the failure released
        await ledger.post("assistance", "assistance_reserved", [ledger.line(RESERVED, app["amount_cents"]),
                                                                ledger.line(CASH, -app["amount_cents"])],
                          memo="Assistance grant payout retried", refs={"application_id": app["id"]},
                          idem=f"assistance:reserve:{app['id']}:{app.get('payout_attempts', 0)}",
                          check=ledger.require_non_negative(CASH))
    attempt = (app.get("payout_attempts") or 0) + 1
    partner, adapter = await registry.for_capability(PAYOUT_PARTNER, "payout")
    try:
        result = await registry.call(partner, "pay", lambda: adapter.pay({"user_id": app["user_id"]}, app["amount_cents"],
                                                                          app["kind_label"], f"{app['id']}:{attempt}"),
                                     idem=f"{app['id']}:{attempt}", user_id=app["user_id"])
    except (PartnerRefused, PartnerUnavailable) as exc:
        await _payout_failed(app, str(exc), attempt)
        return await store.assistance_applications.get(app["id"])
    app = await _move(app, {"status": "paying", "payout_reference": result["reference"], "payout_partner": partner["slug"],
                            "payout_attempts": attempt}, ("approved", "payout_failed")) or await store.assistance_applications.get(app["id"])
    await audit.record(actor, "assistance.payout_sent", "assistance_application", app["id"], user_id=app["user_id"],
                       detail={"reference": result["reference"]})
    if result.get("status") == "settled":
        return await _settled(app)
    return app


async def _settled(app: dict) -> dict:
    await ledger.post("assistance", "assistance_paid", [ledger.line(PAID, app["amount_cents"]), ledger.line(RESERVED, -app["amount_cents"])],
                      memo=f"{app['kind_label']} grant paid", refs={"application_id": app["id"], "user_id": app["user_id"]},
                      idem=f"assistance:paid:{app['id']}", check=ledger.require_non_negative(RESERVED))
    done = await _move(app, {"status": "paid", "open": False, "paid_at": records.now()}, ("paying",))
    if done:
        await repo.notify(app["user_id"], "Assistance grant paid",
                          f"{_usd(app['amount_cents'])} was sent. It is a grant: you don't repay it. (Simulated.)", "success")
    return done or await store.assistance_applications.get(app["id"])


async def _payout_failed(app: dict, reason: str, attempt: int) -> None:
    current = await store.assistance_applications.get(app["id"])
    if not current or current["status"] not in ("approved", "paying"):
        return
    await ledger.post("assistance", "assistance_released", [ledger.line(CASH, app["amount_cents"]),
                                                            ledger.line(RESERVED, -app["amount_cents"])],
                      memo="Assistance payout failed; reservation returned", refs={"application_id": app["id"]},
                      idem=f"assistance:release:{app['id']}:{attempt}", check=ledger.require_non_negative(RESERVED))
    await store.assistance_applications.update(app["id"], {"status": "payout_failed", "payout_error": reason[:300], "payout_attempts": attempt},
                                  expect_version=current["version"])
    await audit.record(SYSTEM, "assistance.payout_failed", "assistance_application", app["id"], user_id=app["user_id"],
                       detail={"reason": reason[:200]})


async def payout_event(provider: str, reference: str, *, settled: bool) -> dict:
    """From the payout partner's signed webhook. Scoped to that partner's own payouts."""
    app = await store.assistance_applications.find_one({"payout_reference": reference, "payout_partner": provider})
    if app is None:
        return {"ignored": "unknown payout"}
    if app["status"] != "paying":
        return {"ignored": f"payout is {app['status']}"}
    if settled:
        await _settled(app)
        return {"applied": "settled"}
    await _payout_failed(app, "The payout partner reported a failure.", app.get("payout_attempts") or 1)
    return {"applied": "failed"}


async def _reject(approval: dict, actor: dict) -> None:
    app = await store.assistance_applications.get(approval["subject"]["id"])
    if app:
        note = next((d["note"] for d in reversed(approval.get("decisions") or []) if d["decision"] == "reject"), "")
        if await _move(app, {"status": "declined", "open": False, "decision_note": note}, ("submitted",)):
            await repo.notify(app["user_id"], "Assistance request not approved",
                              "Your request wasn't approved." + (f" Reviewer's note: {note}" if note else "") + " (Simulated.)",
                              "warning")


async def _expire(approval: dict) -> None:
    app = await store.assistance_applications.get(approval["subject"]["id"])
    if app:
        await _move(app, {"status": "expired", "open": False}, ("submitted",))


approvals.register(KIND, approvals.Handler(permission="compliance.approve", on_approved=_approve,
                                           on_rejected=_reject, on_expired=_expire))


async def mine(user_id: str) -> list[dict]:
    return await store.assistance_applications.find({"user_id": user_id}, limit=100)


async def run_jobs() -> dict:
    """Finish grants approved but not sent (a crash between reservation and payout)."""
    counts = {"assistanceRepaired": 0}
    for app in await store.assistance_applications.find({"status": "approved"}, limit=500):
        try:
            await pay(app, SYSTEM)
            counts["assistanceRepaired"] += 1
        except Exception:  # pragma: no cover - the next pass retries
            pass
    return counts
