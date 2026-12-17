"""Bids API: the Job Radar and Gigs pipeline, stored on the server (app/bids.py). Contract: docs/radar-bids.md.

GET    /api/bids?kind=job|gig&stage=&limit=   my bids, most recently changed first, and a summary of all of them
GET    /api/bids/{id}
POST   /api/bids                              track a listing, or update the bid already tracking it
                                              {listingId, listing?, stage?, proposal?, bidAmount?, rateType?,
                                               deliveryDays?, milestones?, answers?, notes?}
PATCH  /api/bids/{id}                         the same fields, without listingId and listing
DELETE /api/bids/{id}
POST   /api/bids/import                       {applications: [...]}: the browser workspace's pipeline rows, once

Sending is not here: the user submits on the marketplace and moves the bid to Applied, or AutoGig sends it through
POST /api/automation/jobs (+ /approve) or POST /api/freelancer/bid/place, each given the bidId.
"""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from .. import bids, records, repo
from ..auth import current_user
from . import radar

router = APIRouter(tags=["bids"])

IMPORT_LIMIT = 500
FIELD_MAP = {"stage": "stage", "proposal": "proposal", "bidAmount": "bid_amount", "rateType": "rate_type",
             "deliveryDays": "delivery_days", "milestones": "milestones", "answers": "answers", "notes": "notes"}


class Milestone(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="", max_length=300)
    amount: float = Field(default=0, ge=0, le=10_000_000)


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    q: str = Field(default="", max_length=1000)
    a: str = Field(default="", max_length=4000)


class BidFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: bids.Stage | None = None
    proposal: str | None = Field(default=None, max_length=8000)
    bidAmount: float | None = Field(default=None, ge=0, le=10_000_000)
    rateType: Literal["fixed", "hourly"] | None = None
    deliveryDays: int | None = Field(default=None, ge=0, le=365)
    milestones: list[Milestone] | None = Field(default=None, max_length=40)
    answers: list[Answer] | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=4000)


def _https(value: str) -> str:
    if not value.startswith("https://"):
        raise ValueError("must be an https:// link")
    return value


HttpsUrl = Annotated[str, Field(min_length=1, max_length=1000), AfterValidator(_https)]


class ListingIn(BaseModel):
    """A radar listing as /api/radar/jobs returned it. Used only when the server no longer has its own copy."""
    model_config = ConfigDict(extra="ignore")
    kind: Literal["job", "gig"] = "job"
    title: str = Field(min_length=1, max_length=300)
    company: str = Field(default="", max_length=200)
    source: str = Field(default="", max_length=100)
    url: HttpsUrl
    tags: list[str] = Field(default_factory=list, max_length=20)
    budget: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=3)
    description: str = Field(default="", max_length=4000)
    postedAt: str = Field(default="", max_length=100)
    matchScore: int | None = Field(default=None, ge=0, le=100)
    rateType: Literal["fixed", "hourly"] | None = None
    budgetMin: float | None = Field(default=None, ge=0)
    proposals: int | None = Field(default=None, ge=0)
    clientVerified: bool | None = None
    manualSubmitOnly: bool | None = None


class TrackBody(BidFields):
    listingId: str = Field(min_length=1, max_length=160)
    listing: ListingIn | None = None


def _stored(body: BidFields) -> dict:
    data = body.model_dump(include=set(FIELD_MAP), exclude_unset=True)
    out = {FIELD_MAP[k]: v for k, v in data.items()}
    if out.get("stage") is None:
        out.pop("stage", None)
    for text in ("proposal", "notes"):
        if text in out and out[text] is None:
            out[text] = ""
    return out


@router.get("/bids")
async def list_bids(kind: Literal["job", "gig"] | None = None, stage: bids.Stage | None = None,
                    limit: int = Query(200, ge=1, le=bids.MAX_BIDS), user: dict = Depends(current_user)):
    rows = await bids.list_for(user["id"], kind)
    summary = bids.summarize(rows)
    if stage:
        rows = [b for b in rows if b["stage"] == stage]
    return {"bids": [bids.bid_out(b, user) for b in rows[:limit]], "summary": summary}


@router.get("/bids/{bid_id}")
async def get_bid(bid_id: str, user: dict = Depends(current_user)):
    return bids.bid_out(await bids.get(user["id"], bid_id), user)


@router.post("/bids", status_code=201)
async def track(body: TrackBody, response: Response, user: dict = Depends(current_user)):
    """Track a listing (201), or update the bid that already tracks it (200)."""
    uid = user["id"]
    changes = _stored(body)
    existing = await bids.for_listing(uid, body.listingId)
    if existing is None:
        server_row, _, _ = await radar.find_listing(uid, body.listingId)
        row = server_row or (body.listing.model_dump() if body.listing else None)
        if row is None:
            raise HTTPException(422, "This listing isn't in your recent scans any more. Send the listing with the bid.")
        kind = row.get("kind") if row.get("kind") in ("job", "gig") else "job"
        try:
            return bids.bid_out(await bids.create(uid, body.listingId, kind, row, changes), user)
        except records.Conflict:
            existing = await bids.for_listing(uid, body.listingId)   # a parallel request tracked it first
            if existing is None:
                raise HTTPException(409, "This bid changed while saving. Reload it and try again.")
    response.status_code = 200
    return bids.bid_out(await bids.change(uid, existing["id"], changes), user)


@router.patch("/bids/{bid_id}")
async def update_bid(bid_id: str, body: BidFields, user: dict = Depends(current_user)):
    return bids.bid_out(await bids.change(user["id"], bid_id, _stored(body)), user)


@router.delete("/bids/{bid_id}")
async def delete_bid(bid_id: str, user: dict = Depends(current_user)):
    await bids.remove(user["id"], bid_id)
    return {"ok": True}


class ImportRow(BidFields):
    """One row of the workspace pipeline (state.radar.applications, lib/demo-engine.ts radarTrackJob)."""
    model_config = ConfigDict(extra="ignore")
    jobId: str = Field(min_length=1, max_length=160)
    kind: Literal["job", "gig"] = "job"
    title: str = Field(min_length=1, max_length=300)
    company: str = Field(default="", max_length=200)
    source: str = Field(default="", max_length=100)
    url: HttpsUrl
    tags: list[str] = Field(default_factory=list, max_length=20)
    budget: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=3)
    description: str = Field(default="", max_length=4000)
    postedAt: str = Field(default="", max_length=100)
    matchScore: int | None = Field(default=None, ge=0, le=100)
    appliedAt: str = Field(default="", max_length=40)
    submittedAt: str = Field(default="", max_length=40)
    stageChangedAt: str = Field(default="", max_length=40)


class ImportBody(BaseModel):
    applications: list[dict] = Field(max_length=IMPORT_LIMIT)


def _reason(exc: ValidationError) -> str:
    first = exc.errors()[0]
    return f"{'.'.join(str(p) for p in first.get('loc', ())) or 'row'}: {first.get('msg', 'invalid')}"[:200]


@router.post("/bids/import")
async def import_bids(body: ImportBody, user: dict = Depends(current_user)):
    """Copy the pipeline the browser kept into server bids. Safe to repeat: a listing already tracked is skipped."""
    uid = user["id"]
    imported, skipped, errors = 0, 0, []
    for index, raw in enumerate(body.applications):
        try:
            row = ImportRow.model_validate(raw)
        except ValidationError as exc:
            errors.append({"index": index, "reason": _reason(exc)})
            continue
        if await bids.for_listing(uid, row.jobId):
            skipped += 1
            continue
        changes = _stored(row)
        stage = changes.get("stage", "Saved")
        tracked_at = bids.parse_iso(row.appliedAt)
        if stage not in bids.UNSENT:
            changes["submitted_at"] = bids.parse_iso(row.submittedAt) or tracked_at or records.now()
        changes["stage_changed_at"] = bids.parse_iso(row.stageChangedAt)
        listing = row.model_dump(include={"title", "company", "source", "url", "tags", "budget", "currency",
                                          "description", "postedAt", "matchScore"})
        try:
            await bids.create(uid, row.jobId, row.kind, listing, changes, via="imported",
                              tracked_at=tracked_at, log=False)
        except records.Conflict:
            skipped += 1
            continue
        except HTTPException as exc:          # the per-user bid limit
            errors.append({"index": index, "reason": exc.detail})
            break
        imported += 1
    if imported:
        await repo.log_activity(uid, "Bidding", f"Imported {imported} tracked bid{'s' if imported != 1 else ''} "
                                "from this browser")
    return {"imported": imported, "skipped": skipped, "errors": errors[:50]}
