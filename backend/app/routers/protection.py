"""Protection & Benefits Center API. SIMULATED: sandbox partners only; no policy is issued and no money moves.

Gate: PROTECTION_CENTER (off | invited | all; blank follows SIMULATED_MODULES). Off answers 404 on every /protection route
(acceptance test AT-13); invited admits platform owners and accounts granted simulated access.

Member (/api/protection)
GET  /overview  /entitlements  /disclosures  /consents  /profile  /score  /score/history  /alerts  /career  /export
POST /consents {kind, version}          DELETE /consents/{kind}           PUT /profile          POST /alerts/{id}/read
Insurance   GET /insurance/products?category=   POST /insurance/quotes   POST /insurance/enrollments
            GET /insurance/records   POST /insurance/enrollments/{id}/refresh|cancel|premiums   POST /insurance/claims
            POST /insurance/claims/{id}/documents (claims also take `documents` at filing; stored encrypted)
            GET /insurance/documents/{id}        GET /insurance/claim-files/{id}        GET /sponsored          POST /sponsored/{id}/opt-in
Advances    GET /advances   POST /advances/quote   POST /advances   POST /advances/{id}/withdraw|accept|decline
            POST /advances/agreements/{id}/repay|extend
Assistance  GET /assistance   POST /assistance   POST /assistance/{id}/documents   POST /assistance/{id}/withdraw
Savings     GET /savings   POST /savings/link   PUT /savings/rules   POST /savings/transfers
Legal       GET /legal   POST /legal/requests   GET /legal/templates/{id}
Cyber       GET /cyber   POST /cyber/incidents   PATCH /cyber/incidents/{id}   POST|DELETE /cyber/monitoring
Retirement  GET /retirement   POST /retirement/links   DELETE /retirement/links/{id}
Staff (/api/protection/admin, protection.view to read, protection.manage to act; money decisions go through
/api/compliance/approvals with the separation-of-duties rules there)
            GET /dashboard /reconcile /ledger /partner-calls /liquidity /advances/assessments/{id} (audited)
            GET|POST /products   PATCH /products/{id}      GET /enrollments?status&partner&email&kind
            POST /enrollments/{id}/status {status, reason, providerRef?, effectiveDate?, expiresOn?} (manual_admin)
            GET /claims?status&partner&email   GET /claims/{id} (decrypted, audited)   POST /commissions (manual entry)
            POST /statements {partner, period, format: csv|jsonl, content, replace?}   GET /statements  /statements/{id}
Free safety tools (/api/safety-tools, any signed-in account, every plan, independent of the gate)
Journey (/api/journey/verification, /api/journey/credit): what the inline verification and Project Credit components
show inside other pages. Status only, never identity details.
"""
import base64
import binascii

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, ValidationError

from ..auth import current_user, is_owner
from ..capital import store as capital_store
from ..capital.ledger import LedgerRejected
from ..compliance.permissions import actor_of, require
from ..credit import service as credit
from .. import db, modules_gate
from ..modules_gate import protection_state
from ..verification import service as verification
from ..protection import (admin, assistance, career, catalog, consents, cyber, entitlements, funding, insurance, ledger,
                          legal, liquidity, overview, retirement, savings, score, sponsored)
from ..protection.assistance import AssistanceError
from ..protection.consents import ConsentRequired
from ..protection.cyber import CyberError
from ..protection.funding import FundingError
from ..protection.insurance import InsuranceError
from ..protection.legal import LegalError
from ..protection.liquidity import LiquidityError
from ..protection.partners.base import PartnerRefused, PartnerUnavailable
from ..protection.retirement import RetirementError
from ..protection.savings import SavingsError
from ..protection.sponsored import SponsoredError
from ..protection.admin import AdminError
from ..protection.products import ProductError
from ..protection.statements import StatementError
from ..records import Conflict
from .capital import _camel, _iso

ERRORS = (InsuranceError, FundingError, AssistanceError, SavingsError, LegalError, CyberError, RetirementError,
          SponsoredError, LiquidityError, AdminError, ProductError, StatementError, credit.CreditError)
DENIED = "The Protection & Benefits Center isn't open to your account yet."
PRESERVE = {"rules", "pocketsCents", "benefits", "tiers", "kinds", "sources", "funds", "fundCatalog", "perYear",
            "readiness", "limits", "integrity", "counts", "agreements", "excluded", "summary", "limitBasis", "context",
            "totalsCents", "processingCents", "coverageLimits", "byStatus", "answers"}


def gate(request: Request, user: dict = Depends(current_user)) -> dict:
    state = protection_state(getattr(request.state, "account", None), user)
    if state == "off":
        raise HTTPException(404, "Not Found")
    if state == "denied":
        raise HTTPException(403, DENIED)
    if user.get("role") == "insurer":
        raise HTTPException(403, "Insurance partner accounts use the partner portal, not the member Protection Center.")
    return user


router = APIRouter(prefix="/protection", tags=["protection"], dependencies=[Depends(gate)])
admin_router = APIRouter(prefix="/protection/admin", tags=["protection-admin"], dependencies=[Depends(gate)])
tools_router = APIRouter(prefix="/safety-tools", tags=["safety-tools"])
journey_router = APIRouter(prefix="/journey", tags=["journey"])
# Outside the PROTECTION_CENTER gate on purpose: a read-only list of the simulated plans.
catalogue_router = APIRouter(prefix="/insurance", tags=["insurance"])
VIEW, MANAGE = require("protection.view"), require("protection.manage")


def out(value, *, _keep: bool = False):
    """camelCase keys (except inside id-keyed maps), ISO dates, and never a stored file body."""
    if isinstance(value, dict):
        return {(k if _keep else _camel(k)): out(v, _keep=(k in PRESERVE or _camel(k) in PRESERVE) and isinstance(v, dict))
                for k, v in value.items() if k not in ("data", "version", "baseline_refs")}
    if isinstance(value, list):
        return [out(v) for v in value]
    if isinstance(value, bytes):
        return None
    return _iso(value)


async def call(coro):
    try:
        return out(await coro)
    except ConsentRequired as exc:
        return JSONResponse(status_code=428, content={"detail": str(exc), "consent": exc.kind})
    except ERRORS as exc:
        return JSONResponse(status_code=getattr(exc, "status", 400), content={"detail": str(exc)})
    except PartnerUnavailable as exc:
        return JSONResponse(status_code=503, content={"detail": f"The partner is unavailable: {exc}"})
    except PartnerRefused as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})
    except (Conflict, capital_store.Conflict) as exc:
        return JSONResponse(status_code=409, content={"detail": str(exc)})
    except (LedgerRejected, ledger.LedgerRejected) as exc:
        return JSONResponse(status_code=409, content={"detail": str(exc)})


def _key(value: str) -> str:
    value = (value or "").strip()
    if not 8 <= len(value) <= 80 or not all(c.isalnum() or c in "-_:." for c in value):
        raise HTTPException(422, "Send an idempotency key of 8 to 80 letters, digits or -_:.")
    return value


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


async def _read_file(request: Request, max_bytes: int) -> tuple[str, bytes]:
    limit = max_bytes * 2
    length = request.headers.get("content-length", "")
    if length.isdecimal() and int(length) > limit:
        raise HTTPException(413, "That file is too large.")
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > limit:
            raise HTTPException(413, "That file is too large.")
        payload.extend(chunk)
    try:
        body = DocumentBody.model_validate_json(payload)
        return body.label, base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError, ValidationError):
        raise HTTPException(422, "The file could not be read.") from None


def _download(data: bytes, mime: str, name: str) -> Response:
    return Response(content=data, media_type=mime, headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "private, no-store",
        "Content-Security-Policy": "default-src 'none'; sandbox", "X-Content-Type-Options": "nosniff",
        "Cross-Origin-Resource-Policy": "same-origin", "X-Robots-Tag": "noindex, noarchive"})


# ---------------------------------------------------------------------------------------------------- bodies
class ConsentBody(BaseModel):
    kind: str = Field(max_length=80)
    version: str = Field(max_length=20)


class ProfileBody(BaseModel):
    country: str = Field(default="", max_length=2)
    region: str = Field(default="", max_length=3)
    occupation: str = Field(default="other", max_length=30)
    age_band: str = Field(default="", alias="ageBand", max_length=8)
    work_setting: str = Field(default="remote", alias="workSetting", max_length=10)
    work_vehicle: bool = Field(default=False, alias="workVehicle")
    dependents: int = Field(default=0, ge=0, le=12)
    monthly_expenses_cents: int = Field(default=0, alias="monthlyExpensesCents", ge=0, le=10_000_000)


class QuoteBody(BaseModel):
    product_id: str = Field(alias="productId", max_length=80)
    option: str = Field(max_length=40)
    answers: dict = Field(default_factory=dict)
    idempotency_key: str = Field(alias="idempotencyKey", max_length=80)


class EnrollBody(BaseModel):
    quote_id: str = Field(alias="quoteId", max_length=64)
    idempotency_key: str = Field(alias="idempotencyKey", max_length=80)
    accept_terms: bool = Field(default=False, alias="acceptTerms")


class PeriodBody(BaseModel):
    period: str = Field(max_length=7)


class ClaimBody(BaseModel):
    enrollment_id: str = Field(alias="enrollmentId", max_length=64)
    kind: str = Field(max_length=20)
    incident_date: str = Field(alias="incidentDate", max_length=10)
    description: str = Field(max_length=2000)
    amount_cents: int = Field(alias="amountCents", ge=0, le=100_000_000)
    idempotency_key: str = Field(alias="idempotencyKey", max_length=80)
    documents: list["DocumentBody"] = Field(default_factory=list, max_length=insurance.MAX_CLAIM_DOCS)


class KeyBody(BaseModel):
    idempotency_key: str = Field(alias="idempotencyKey", max_length=80)


class AdvanceQuoteBody(BaseModel):
    amount_cents: int = Field(alias="amountCents", ge=0, le=100_000_000)
    installments: int = Field(ge=1, le=12)
    first_due_days: int = Field(default=30, alias="firstDueDays", ge=0, le=120)


class AdvanceBody(AdvanceQuoteBody):
    reason: str = Field(default="", max_length=500)
    idempotency_key: str = Field(alias="idempotencyKey", max_length=80)


class AcceptBody(BaseModel):
    accept_terms: bool = Field(default=False, alias="acceptTerms")


class RepayBody(BaseModel):
    amount_cents: int = Field(alias="amountCents", ge=1, le=100_000_000)
    idempotency_key: str = Field(alias="idempotencyKey", max_length=80)


class ReasonBody(BaseModel):
    reason: str = Field(default="", max_length=200)


class AssistanceBody(BaseModel):
    kind: str = Field(max_length=30)
    amount_cents: int = Field(alias="amountCents", ge=0, le=100_000_000)
    description: str = Field(max_length=1000)
    idempotency_key: str = Field(alias="idempotencyKey", max_length=80)


class DocumentBody(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    content_base64: str = Field(alias="contentBase64", min_length=4, max_length=int(assistance.MAX_DOC_BYTES * 4 / 3) + 16)


ClaimBody.model_rebuild()


def _decode(doc: DocumentBody) -> tuple[str, bytes]:
    try:
        return doc.label, base64.b64decode(doc.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(422, "The file could not be read.") from None


class RulesBody(BaseModel):
    rules: dict[str, int]
    paused: bool | None = None


class TransferBody(BaseModel):
    pocket: str = Field(max_length=20)
    amount_cents: int = Field(alias="amountCents", ge=0, le=100_000_000)
    direction: str = Field(max_length=3)
    idempotency_key: str = Field(alias="idempotencyKey", max_length=80)


class LegalBody(BaseModel):
    service: str = Field(max_length=40)
    summary: str = Field(max_length=600)
    idempotency_key: str = Field(alias="idempotencyKey", max_length=80)


class IncidentBody(BaseModel):
    kind: str = Field(max_length=30)
    description: str = Field(default="", max_length=1000)
    lost_cents: int = Field(default=0, alias="lostCents", ge=0, le=1_000_000_000)


class IncidentUpdate(BaseModel):
    step: int | None = Field(default=None, ge=1, le=20)
    done: bool = True
    resolve: bool = False


class RetirementBody(BaseModel):
    account_type: str = Field(alias="accountType", max_length=30)
    idempotency_key: str = Field(alias="idempotencyKey", max_length=80)


# ---------------------------------------------------------------------------------------------------- overview
@router.get("/overview")
async def get_overview(user: dict = Depends(current_user)):
    return await call(overview.dashboard(user))


@router.get("/entitlements")
async def get_entitlements(user: dict = Depends(current_user)):
    return await call(entitlements.for_user(user["id"]))


@router.get("/disclosures")
async def get_disclosures(user: dict = Depends(current_user)):
    mine = {c["kind"]: c for c in await consents.listing(user["id"]) if c.get("live")}
    return [{"id": k, "kind": f"disclosure:{k}", "version": d["version"], "title": d["title"], "text": d["text"],
             "hash": catalog.disclosure_hash(k),
             "accepted": (mine.get(f"disclosure:{k}") or {}).get("doc_version") == d["version"]}
            for k, d in catalog.DISCLOSURES.items()]


@router.get("/consents")
async def list_consents(user: dict = Depends(current_user)):
    return await call(consents.listing(user["id"]))


@router.post("/consents")
async def grant_consent(body: ConsentBody, request: Request, user: dict = Depends(current_user)):
    try:
        return out(await consents.grant(user, body.kind, version=body.version, ip=_ip(request)))
    except ValueError as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})


@router.delete("/consents/{kind}")
async def revoke_consent(kind: str, user: dict = Depends(current_user)):
    row = await consents.revoke(user, kind[:80])
    return {"revoked": row is not None}


@router.get("/profile")
async def get_profile(user: dict = Depends(current_user)):
    return await call(insurance.get_profile(user["id"]))


@router.put("/profile")
async def put_profile(body: ProfileBody, user: dict = Depends(current_user)):
    return await call(insurance.save_profile(user, body.model_dump()))


@router.get("/score")
async def get_score(user: dict = Depends(current_user)):
    return await call(score.score(user["id"]))


@router.get("/score/history")
async def get_score_history(user: dict = Depends(current_user)):
    return await call(score.history(user["id"]))


@router.get("/alerts")
async def get_alerts(user: dict = Depends(current_user)):
    return await call(score.alerts(user["id"]))


@router.post("/alerts/{alert_id}/read")
async def read_alert(alert_id: str, user: dict = Depends(current_user)):
    row = await score.mark_read(user["id"], alert_id[:64])
    if row is None:
        return JSONResponse(status_code=404, content={"detail": "Alert not found."})
    return out(row)


@router.get("/career")
async def get_career(user: dict = Depends(current_user)):
    return await call(career.plan(user))


@router.get("/export")
async def get_export(user: dict = Depends(current_user)):
    return await call(overview.export(user["id"]))


# ---------------------------------------------------------------------------------------------------- insurance
@router.get("/insurance/products")
async def products(category: str | None = Query(default=None, max_length=40), user: dict = Depends(current_user)):
    return await call(insurance.browse(user["id"], category))


@router.post("/insurance/quotes")
async def quote(body: QuoteBody, user: dict = Depends(current_user)):
    return await call(insurance.request_quote(user, body.product_id, body.option, body.answers, _key(body.idempotency_key)))


@router.post("/insurance/enrollments")
async def enroll(body: EnrollBody, user: dict = Depends(current_user)):
    return await call(insurance.enroll(user, body.quote_id, _key(body.idempotency_key), body.accept_terms))


@router.get("/insurance/records")
async def insurance_records(user: dict = Depends(current_user)):
    return await call(insurance.member_records(user["id"]))


async def _own_enrollment(user: dict, enrollment_id: str) -> dict:
    enr = await insurance.enrollments.get(enrollment_id[:64], user_id=user["id"])
    if enr is None:
        raise HTTPException(404, "Plan not found.")
    return enr


@router.post("/insurance/enrollments/{enrollment_id}/refresh")
async def refresh(enrollment_id: str, user: dict = Depends(current_user)):
    return await call(insurance.refresh(await _own_enrollment(user, enrollment_id)))


@router.post("/insurance/enrollments/{enrollment_id}/cancel")
async def cancel(enrollment_id: str, user: dict = Depends(current_user)):
    return await call(insurance.cancel(user, enrollment_id[:64]))


@router.post("/insurance/enrollments/{enrollment_id}/premiums")
async def premium(enrollment_id: str, body: PeriodBody, user: dict = Depends(current_user)):
    return await call(insurance.pay_premium(user, enrollment_id[:64], body.period))


@router.post("/insurance/claims")
async def claim(body: ClaimBody, user: dict = Depends(current_user)):
    return await call(insurance.file_claim(user, body.enrollment_id, kind=body.kind, incident_date=body.incident_date,
                                           description=body.description, amount_cents=body.amount_cents,
                                           idem=_key(body.idempotency_key), documents=[_decode(d) for d in body.documents]))


@router.post("/insurance/claims/{claim_id}/documents", openapi_extra={
    "requestBody": {"required": True, "content": {"application/json": {"schema": DocumentBody.model_json_schema()}}}})
async def claim_document(claim_id: str, request: Request, user: dict = Depends(current_user)):
    label, data = await _read_file(request, assistance.MAX_DOC_BYTES)
    return await call(insurance.add_claim_document(user, claim_id[:64], label, data))


@router.get("/insurance/claim-files/{doc_id}")
async def claim_file(doc_id: str, user: dict = Depends(current_user)):
    try:
        name, mime, data = await insurance.download_claim_file(user["id"], doc_id[:64])
    except InsuranceError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})
    return _download(data, mime, name)


@router.get("/insurance/documents/{doc_id}")
async def document(doc_id: str, user: dict = Depends(current_user)):
    try:
        name, data = await insurance.download(user["id"], doc_id[:64])
    except InsuranceError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})
    return _download(data, "text/plain; charset=utf-8", name)


@router.get("/sponsored")
async def sponsored_list(user: dict = Depends(current_user)):
    return await call(sponsored.for_member(user["id"]))


@router.post("/sponsored/{program_id}/opt-in")
async def sponsored_opt_in(program_id: str, body: KeyBody, user: dict = Depends(current_user)):
    return await call(sponsored.opt_in(user, program_id[:64], _key(body.idempotency_key)))


# ---------------------------------------------------------------------------------------------------- advances
@router.get("/advances")
async def advances(user: dict = Depends(current_user)):
    async def both():
        return {"assessment": await funding.assess(user), **await funding.mine(user["id"])}
    return await call(both())


@router.post("/advances/quote")
async def advance_quote(body: AdvanceQuoteBody, user: dict = Depends(current_user)):
    async def q():
        a = await funding.assess(user)
        return {"eligible": a["eligible"], "limitCents": a["limitCents"],
                "quote": funding.quote(a, body.amount_cents, body.installments, body.first_due_days)}
    return await call(q())


@router.post("/advances")
async def advance_apply(body: AdvanceBody, user: dict = Depends(current_user)):
    return await call(funding.apply(user, amount_cents=body.amount_cents, installments=body.installments,
                                    first_due_days=body.first_due_days, reason=body.reason, idem=_key(body.idempotency_key)))


@router.post("/advances/{app_id}/withdraw")
async def advance_withdraw(app_id: str, user: dict = Depends(current_user)):
    return await call(funding.withdraw(user, app_id[:64]))


@router.post("/advances/{app_id}/accept")
async def advance_accept(app_id: str, body: AcceptBody, user: dict = Depends(current_user)):
    return await call(funding.accept(user, app_id[:64], body.accept_terms))


@router.post("/advances/{app_id}/decline")
async def advance_decline(app_id: str, user: dict = Depends(current_user)):
    return await call(funding.decline_offer(user, app_id[:64]))


@router.post("/advances/agreements/{agreement_id}/repay")
async def advance_repay(agreement_id: str, body: RepayBody, user: dict = Depends(current_user)):
    return await call(funding.repay(user, agreement_id[:64], body.amount_cents, _key(body.idempotency_key)))


@router.post("/advances/agreements/{agreement_id}/extend")
async def advance_extend(agreement_id: str, body: ReasonBody, user: dict = Depends(current_user)):
    return await call(funding.extend(user, agreement_id[:64], body.reason))


# ---------------------------------------------------------------------------------------------------- assistance
@router.get("/assistance")
async def assistance_home(user: dict = Depends(current_user)):
    async def both():
        return {"eligibility": await assistance.eligibility(user), "requests": await assistance.mine(user["id"])}
    return await call(both())


@router.post("/assistance")
async def assistance_apply(body: AssistanceBody, user: dict = Depends(current_user)):
    return await call(assistance.apply(user, kind=body.kind, amount_cents=body.amount_cents, description=body.description,
                                       idem=_key(body.idempotency_key)))


@router.post("/assistance/{app_id}/documents", openapi_extra={
    "requestBody": {"required": True, "content": {"application/json": {"schema": DocumentBody.model_json_schema()}}}})
async def assistance_document(app_id: str, request: Request, user: dict = Depends(current_user)):
    label, data = await _read_file(request, assistance.MAX_DOC_BYTES)
    return await call(assistance.add_document(user, app_id[:64], label, data))


@router.post("/assistance/{app_id}/withdraw")
async def assistance_withdraw(app_id: str, user: dict = Depends(current_user)):
    return await call(assistance.withdraw(user, app_id[:64]))


# ---------------------------------------------------------------------------------------------------- savings
@router.get("/savings")
async def savings_home(user: dict = Depends(current_user)):
    return await call(savings.summary(user["id"]))


@router.post("/savings/link")
async def savings_link(body: KeyBody, user: dict = Depends(current_user)):
    return await call(savings.link(user, _key(body.idempotency_key)))


@router.put("/savings/rules")
async def savings_rules(body: RulesBody, user: dict = Depends(current_user)):
    return await call(savings.set_rules(user, body.rules, body.paused))


@router.post("/savings/transfers")
async def savings_transfer(body: TransferBody, user: dict = Depends(current_user)):
    return await call(savings.move(user, body.pocket, body.amount_cents, body.direction, _key(body.idempotency_key)))


# ---------------------------------------------------------------------------------------------------- legal
@router.get("/legal")
async def legal_home(user: dict = Depends(current_user)):
    async def both():
        return {**await legal.services(user["id"]), "requests": await legal.mine(user["id"])}
    return await call(both())


@router.post("/legal/requests")
async def legal_request(body: LegalBody, user: dict = Depends(current_user)):
    return await call(legal.request(user, service=body.service, summary=body.summary, idem=_key(body.idempotency_key)))


@router.get("/legal/templates/{template_id}")
async def legal_template(template_id: str):
    try:
        return legal.template(template_id[:40])
    except LegalError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})


# ---------------------------------------------------------------------------------------------------- cyber
@router.get("/cyber")
async def cyber_home(user: dict = Depends(current_user)):
    async def both():
        return {"incidents": await cyber.incidents(user["id"]), "monitoring": await cyber.monitoring_status(user["id"]),
                "incidentKinds": [{"id": k, "label": v[0]} for k, v in cyber.INCIDENT_KINDS.items()]}
    return await call(both())


@router.post("/cyber/incidents")
async def cyber_report(body: IncidentBody, user: dict = Depends(current_user)):
    return await call(cyber.report_incident(user, body.kind, body.description, body.lost_cents))


@router.patch("/cyber/incidents/{incident_id}")
async def cyber_update(incident_id: str, body: IncidentUpdate, user: dict = Depends(current_user)):
    return await call(cyber.update_incident(user, incident_id[:64], step=body.step, done=body.done, resolve=body.resolve))


@router.post("/cyber/monitoring")
async def cyber_monitor(body: KeyBody, user: dict = Depends(current_user)):
    return await call(cyber.enroll_monitoring(user, _key(body.idempotency_key)))


@router.delete("/cyber/monitoring")
async def cyber_unmonitor(user: dict = Depends(current_user)):
    row = await cyber.stop_monitoring(user)
    return {"stopped": row is not None}


# ---------------------------------------------------------------------------------------------------- retirement
@router.get("/retirement")
async def retirement_home(user: dict = Depends(current_user)):
    return await call(retirement.overview(user["id"]))


@router.post("/retirement/links")
async def retirement_link(body: RetirementBody, user: dict = Depends(current_user)):
    return await call(retirement.link(user, body.account_type, _key(body.idempotency_key)))


@router.delete("/retirement/links/{link_id}")
async def retirement_unlink(link_id: str, user: dict = Depends(current_user)):
    return await call(retirement.unlink(user, link_id[:64]))


# ====================================================================================================== staff
class StatusBody(BaseModel):
    status: str = Field(max_length=20)


class ReadinessBody(BaseModel):
    item: str = Field(max_length=40)
    done: bool
    reference: str = Field(default="", max_length=120)


class FundBody(BaseModel):
    amount_cents: int = Field(alias="amountCents", ge=1, le=100_000_000)
    source: str = Field(default="platform", max_length=20)
    idempotency_key: str = Field(alias="idempotencyKey", max_length=80)


class BudgetBody(BaseModel):
    monthly_budget_cents: int = Field(alias="monthlyBudgetCents", ge=0, le=100_000_000)


class RemitBody(BaseModel):
    partner: str = Field(max_length=40)


class ProgramBody(BaseModel):
    name: str = Field(max_length=80)
    product_id: str = Field(alias="productId", max_length=80)
    option: str = Field(max_length=40)
    min_verified_cents_90d: int = Field(alias="minVerifiedCents90d", ge=0, le=10_000_000)
    monthly_budget_cents: int = Field(alias="monthlyBudgetCents", ge=1, le=100_000_000)
    description: str = Field(default="", max_length=400)


class DrawBody(BaseModel):
    amount_cents: int = Field(alias="amountCents", ge=1, le=100_000_000)
    note: str = Field(default="", max_length=200)


class ReturnBody(BaseModel):
    returned_cents: int = Field(alias="returnedCents", ge=0, le=200_000_000)
    note: str = Field(default="", max_length=200)


class EventBody(BaseModel):
    partner: str = Field(max_length=40)
    type: str = Field(max_length=60)
    data: dict = Field(default_factory=dict)


@admin_router.get("/dashboard")
async def admin_dashboard(staff: dict = Depends(VIEW)):
    return await call(admin.dashboard())


@admin_router.get("/reconcile")
async def admin_reconcile(staff: dict = Depends(VIEW)):
    return await call(admin.reconcile())


@admin_router.get("/ledger")
async def admin_ledger(fund: str | None = Query(default=None, max_length=20), staff: dict = Depends(VIEW)):
    if fund and fund not in ledger.FUNDS:
        return JSONResponse(status_code=422, content={"detail": "Unknown fund."})
    return out([e async for e in ledger.journal(fund=fund, limit=500)])


@admin_router.get("/partner-calls")
async def admin_calls(partner: str | None = Query(default=None, max_length=40), staff: dict = Depends(VIEW)):
    from ..protection.partners import registry
    return out(await registry.recent_calls(limit=200, partner=partner))


@admin_router.post("/partners/{slug}/status")
async def admin_partner_status(slug: str, body: StatusBody, staff: dict = Depends(MANAGE)):
    return await call(admin.set_partner_status(actor_of(staff), slug[:40], body.status))


@admin_router.post("/partners/{slug}/readiness")
async def admin_partner_readiness(slug: str, body: ReadinessBody, staff: dict = Depends(MANAGE)):
    return await call(admin.set_readiness(actor_of(staff), slug[:40], body.item, body.done, body.reference))


@admin_router.post("/assistance/fund")
async def admin_fund_assistance(body: FundBody, staff: dict = Depends(MANAGE)):
    return await call(assistance.fund(actor_of(staff), body.amount_cents, body.source, _key(body.idempotency_key)))


@admin_router.put("/assistance/budget")
async def admin_assistance_budget(body: BudgetBody, staff: dict = Depends(MANAGE)):
    return await call(assistance.set_monthly_budget(actor_of(staff), body.monthly_budget_cents))


@admin_router.get("/assistance/{app_id}/documents")
async def admin_assistance_documents(app_id: str, staff: dict = Depends(VIEW)):
    return await call(assistance.documents(app_id[:64]))


@admin_router.get("/assistance/documents/{doc_id}")
async def admin_assistance_document(doc_id: str, staff: dict = Depends(VIEW)):
    try:
        doc = await assistance.document(actor_of(staff), doc_id[:64], staff=True)
    except AssistanceError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})
    return _download(doc["data"], doc["mime"], f"assistance-document.{doc['ext']}")


@admin_router.get("/advances/assessments/{assessment_id}")
async def admin_assessment(assessment_id: str, staff: dict = Depends(VIEW)):
    row = await funding.assessment_for_reviewer(assessment_id[:64])
    if row is None:
        return JSONResponse(status_code=404, content={"detail": "Assessment not found."})
    from ..compliance import audit
    await audit.record(actor_of(staff), "advance.assessment_viewed", "funding_assessment", row["id"], user_id=row.get("user_id"))
    return out(row)


@admin_router.post("/operations/fund")
async def admin_fund_operations(body: FundBody, staff: dict = Depends(MANAGE)):
    return await call(sponsored.fund_operations(actor_of(staff), body.amount_cents, _key(body.idempotency_key)))


@admin_router.post("/commissions/remit")
async def admin_remit(body: RemitBody, staff: dict = Depends(MANAGE)):
    return await call(insurance.remit(body.partner[:40], actor_of(staff)))


@admin_router.post("/sponsored")
async def admin_create_program(body: ProgramBody, staff: dict = Depends(MANAGE)):
    return await call(sponsored.create_program(actor_of(staff), name=body.name, product_id=body.product_id, option=body.option,
                                               min_verified_cents_90d=body.min_verified_cents_90d,
                                               monthly_budget_cents=body.monthly_budget_cents, description=body.description))


@admin_router.post("/sponsored/{program_id}/status")
async def admin_program_status(program_id: str, body: StatusBody, staff: dict = Depends(MANAGE)):
    return await call(sponsored.set_status(actor_of(staff), program_id[:64], body.status))


@admin_router.get("/liquidity")
async def admin_liquidity(staff: dict = Depends(VIEW)):
    return await call(liquidity.status())


@admin_router.post("/liquidity/draws")
async def admin_draw(body: DrawBody, staff: dict = Depends(MANAGE)):
    return await call(liquidity.request_draw(actor_of(staff), body.amount_cents, body.note))


@admin_router.post("/liquidity/allocations/{allocation_id}/return")
async def admin_return(allocation_id: str, body: ReturnBody, staff: dict = Depends(MANAGE)):
    return await call(liquidity.return_capital(actor_of(staff), allocation_id[:64], body.returned_cents, body.note))


@admin_router.put("/liquidity/limits")
async def admin_limits(body: dict, staff: dict = Depends(MANAGE)):
    return await call(liquidity.set_limits(actor_of(staff), {k: v for k, v in (body or {}).items()}))


@admin_router.post("/liquidity/status")
async def admin_liquidity_status(body: StatusBody, staff: dict = Depends(MANAGE)):
    return await call(liquidity.set_status(actor_of(staff), body.status))


@admin_router.post("/events")
async def admin_event(body: EventBody, staff: dict = Depends(MANAGE)):
    return await call(admin.simulate_event(actor_of(staff), body.partner[:40], body.type, body.data))


# ---------------------------------------------------------------------------------------- staff console (spec §4.2)
class ProductBody(BaseModel):
    partner: str = Field(max_length=40)
    code: str = Field(max_length=40)
    category: str = Field(max_length=40)
    name: str = Field(max_length=120)
    options: list[dict] = Field(max_length=6)
    description: str = Field(default="", max_length=600)
    exclusions: str = Field(default="", max_length=600)
    waiting_days: int = Field(default=0, alias="waitingDays", ge=0, le=365)
    manual: bool = False
    jurisdictions: list[str] | None = Field(default=None, max_length=80)


class ProductPatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=600)
    exclusions: str | None = Field(default=None, max_length=600)
    waiting_days: int | None = Field(default=None, alias="waitingDays", ge=0, le=365)
    manual: bool | None = None
    jurisdictions: list[str] | None = Field(default=None, max_length=80)
    status: str | None = Field(default=None, max_length=10)
    options: list[dict] | None = Field(default=None, max_length=6)


def _option_in(o: dict) -> dict:
    """Options arrive camelCase from the console; the records keep snake_case."""
    names = {"limitCents": "limit_cents", "basePremiumCents": "base_premium_cents", "deductibleCents": "deductible_cents"}
    return {names.get(k, k): v for k, v in (o or {}).items()}


class StatementBody(BaseModel):
    partner: str = Field(max_length=40)
    period: str = Field(max_length=7)
    format: str = Field(max_length=5)
    content: str = Field(min_length=1, max_length=2 * 1024 * 1024)
    replace: bool = False


class OverrideBody(BaseModel):
    status: str = Field(max_length=20)
    reason: str = Field(max_length=500)
    provider_ref: str = Field(default="", alias="providerRef", max_length=80)
    effective_date: str = Field(default="", alias="effectiveDate", max_length=10)
    expires_on: str = Field(default="", alias="expiresOn", max_length=10)


class CommissionBody(BaseModel):
    partner: str = Field(max_length=40)
    reference: str = Field(max_length=120)
    amount_cents: int = Field(alias="amountCents", ge=1, le=1_000_000_000)
    note: str = Field(max_length=300)


@admin_router.get("/products")
async def admin_products(staff: dict = Depends(VIEW)):
    from ..protection import products
    return await call(products.listing())


@admin_router.post("/products")
async def admin_product_create(body: ProductBody, staff: dict = Depends(MANAGE)):
    from ..protection import products
    fields = body.model_dump(by_alias=False)
    fields["options"] = [_option_in(o) for o in body.options]
    return await call(products.create(actor_of(staff), fields))


@admin_router.patch("/products/{product_id}")
async def admin_product_update(product_id: str, body: ProductPatch, staff: dict = Depends(MANAGE)):
    from ..protection import products
    fields = body.model_dump(by_alias=False, exclude_unset=True)
    if "options" in fields:
        fields["options"] = [_option_in(o) for o in fields["options"] or []]
    return await call(products.update(actor_of(staff), product_id[:120], fields))


@admin_router.get("/enrollments")
async def admin_enrollments(status: str | None = Query(default=None, max_length=20),
                            partner: str | None = Query(default=None, max_length=40),
                            email: str | None = Query(default=None, max_length=254),
                            kind: str | None = Query(default=None, max_length=20),
                            limit: int = Query(default=100, ge=1, le=500), staff: dict = Depends(VIEW)):
    return await call(admin.search_enrollments(status=status, partner=partner, email=email, kind=kind, limit=limit))


@admin_router.post("/enrollments/{enrollment_id}/status")
async def admin_enrollment_override(enrollment_id: str, body: OverrideBody, staff: dict = Depends(MANAGE)):
    return await call(admin.override_enrollment(actor_of(staff), enrollment_id[:64], status=body.status, reason=body.reason,
                                                provider_ref=body.provider_ref, effective_date=body.effective_date,
                                                expires_on=body.expires_on))


@admin_router.get("/claims")
async def admin_claims(status: str | None = Query(default=None, max_length=20),
                       partner: str | None = Query(default=None, max_length=40),
                       email: str | None = Query(default=None, max_length=254),
                       limit: int = Query(default=100, ge=1, le=500), staff: dict = Depends(VIEW)):
    return await call(admin.search_claims(status=status, partner=partner, email=email, limit=limit))


@admin_router.get("/claims/{claim_id}")
async def admin_claim(claim_id: str, staff: dict = Depends(VIEW)):
    return await call(admin.claim_detail(actor_of(staff), claim_id[:64]))


@admin_router.post("/commissions")
async def admin_commission(body: CommissionBody, staff: dict = Depends(MANAGE)):
    return await call(admin.record_commission(actor_of(staff), partner=body.partner[:40], reference=body.reference,
                                              amount_cents=body.amount_cents, note=body.note))


@admin_router.post("/statements")
async def admin_statement_import(body: StatementBody, staff: dict = Depends(MANAGE)):
    from ..protection import statements
    return await call(statements.import_statement(actor_of(staff), partner=body.partner[:40], period=body.period,
                                                  fmt=body.format, content=body.content, replace=body.replace))


@admin_router.get("/statements")
async def admin_statements(partner: str | None = Query(default=None, max_length=40), staff: dict = Depends(VIEW)):
    from ..protection import statements
    return await call(statements.listing(partner))


@admin_router.get("/statements/{statement_id}")
async def admin_statement(statement_id: str, staff: dict = Depends(VIEW)):
    from ..protection import statements
    row = await statements.detail(statement_id[:64])
    if row is None:
        return JSONResponse(status_code=404, content={"detail": "Statement not found."})
    return out(row)


@admin_router.post("/run-jobs")
async def admin_jobs(staff: dict = Depends(MANAGE)):
    from ..protection import jobs
    return out(await jobs.run())


# ====================================================================================================== safety tools
class MessageBody(BaseModel):
    text: str = Field(max_length=cyber.MAX_TEXT)


class LinkBody(BaseModel):
    url: str = Field(max_length=2000)


class ClientBody(BaseModel):
    email: str = Field(default="", max_length=200)
    company: str = Field(default="", max_length=120)
    website: str = Field(default="", max_length=500)
    message: str = Field(default="", max_length=cyber.MAX_TEXT)
    pays_outside_platform: bool = Field(default=False, alias="paysOutsidePlatform")
    paid_test_task: bool = Field(default=False, alias="paidTestTask")


@catalogue_router.get("/catalogue")
async def insurance_catalogue(user: dict = Depends(current_user)):
    return out(await insurance.catalogue())


@tools_router.post("/check-message")
async def tool_message(body: MessageBody, user: dict = Depends(current_user)):
    return out(cyber.check_message(body.text))


@tools_router.post("/check-link")
async def tool_link(body: LinkBody, user: dict = Depends(current_user)):
    return out(cyber.check_link(body.url))


@tools_router.post("/check-client")
async def tool_client(body: ClientBody, user: dict = Depends(current_user)):
    return out(cyber.check_client(email=body.email, company=body.company, website=body.website, message=body.message,
                                  pays_outside_platform=body.pays_outside_platform, paid_test_task=body.paid_test_task))


@tools_router.get("/recovery")
async def tool_recovery(user: dict = Depends(current_user)):
    return [{"id": k, "label": v[0], "steps": v[1]} for k, v in cyber.INCIDENT_KINDS.items()]


@tools_router.get("/templates")
async def tool_templates(user: dict = Depends(current_user)):
    return {"templates": list(legal.TEMPLATES), "notice": legal.NOTICE}


# ====================================================================================================== journey
@journey_router.get("/verification")
async def journey_verification(request: Request, user: dict = Depends(current_user)):
    """The verification step a page should show inline. Levels and labels only: no names, documents or numbers.
    Starting a check still happens in the verification module, behind its own access rules and consent."""
    account = getattr(request.state, "account", None) or {}
    st = await verification.state(user["id"], with_bank_checks=False)
    level = st["level"]
    nxt = None if level >= 3 else {
        0: {"step": "identity", "label": "Verify your identity"},
        1: {"step": "bank", "label": "Verify a payout bank account"},
        2: {"step": "enhanced", "label": "Add income and background checks"},
    }[level]
    return {"emailVerified": db.is_email_verified(account) if account else True, "level": level,
            "label": verification.LEVELS[level]["label"], "next": nxt,
            "unlocks": verification.LEVELS[min(level + 1, 3)]["unlocks"] if level < 3 else [],
            "identity": st["identity_ok"], "bank": st["bank_ok"], "income": st["income_ok"], "background": st["background_ok"],
            "moduleAvailable": modules_gate.allowed(account, user),
            "href": "/freelancer/verification" if user.get("role") == "freelancer" else "/dashboard/verification"}


@journey_router.get("/credit")
async def journey_credit(request: Request, user: dict = Depends(current_user)):
    """What an inline Project Credit prompt should say on a contract, earnings or billing page: real limits and status,
    never a promise. Hidden (available false) when the module isn't open to this account."""
    account = getattr(request.state, "account", None) or {}
    if not modules_gate.allowed(account, user) or user.get("role") not in ("freelancer", "admin") or is_owner(user):
        return {"available": False}
    reasons = await credit.eligibility(user)
    found = await credit.open_funding(user["id"])
    app, agr = found["application"], found["agreement"]
    nxt = next((i for i in (agr or {}).get("schedule", []) if credit.installment_open(i) > 0), None) if agr else None
    return out({
        "available": True, "eligible": not reasons and not app and not agr, "reasons": reasons,
        "minCents": credit.MIN_REQUEST, "maxCents": credit.MAX_REQUEST, "maxInstallments": credit.MAX_INSTALLMENTS,
        "application": {"id": app["id"], "status": app["status"], "product": credit.product_of(app),
                        "requestedCents": app["requested_cents"]} if app else None,
        "agreement": {"id": agr["id"], "status": agr["status"], "product": credit.product_of(agr),
                      "openCents": credit.total_open(agr["schedule"]),
                      "nextDueAt": nxt["due_at"] if nxt else None,
                      "nextDueCents": credit.installment_open(nxt) if nxt else 0} if agr else None,
        "href": "/freelancer/credit" if user.get("role") == "freelancer" else "/dashboard/credit",
        "settlement": "simulated", "notice": credit.SIM})
