"""Bids: one server-side record for each radar listing a user works on (Job Radar and Gigs).

A bid follows one listing through the pipeline board's stages:

    Saved → Drafted → Applied → Interview → Won | Lost | Ghosted

The Gigs board shows "Applied" as "Bid sent" and "Interview" as "Shortlisted"; the stored value is the same.

Who sends a bid
  - The user, on the marketplace, for any listing ("manual"). AutoGig drafts the proposal and tracks the bid;
    the user moves it to Applied after sending it.
  - AutoGig, only where `submission()` offers a route:
      automation      the browser worker (platform owners only, and only after the user approves the prepared job);
      freelancer_api  Freelancer.com's official API (written permission and a configured token; owners only).
    Never on Upwork, and never on the manual-only marketplaces (docs/platform-matrix.md).

Every AutoGig send goes through `claim_send`, then `mark_sent` or `release_send`. A bid is sent at most once. The
caller checks the user's bid rules (`check_rules`) and daily cap (`reserve_daily_slot`) before it spends a bid
credit. Manual tracking and AI drafts never spend a credit.
"""
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Literal, get_args
from urllib.parse import urlparse

from fastapi import HTTPException

from . import records, repo, seed
from .auth import is_owner
from .config import get_settings
from .records import Unique

Stage = Literal["Saved", "Drafted", "Applied", "Interview", "Won", "Lost", "Ghosted"]
STAGES: tuple[str, ...] = get_args(Stage)
UNSENT = ("Saved", "Drafted")
VIA = ("manual", "automation", "freelancer_api", "imported")
AUTOGIG_VIA = ("automation", "freelancer_api")
# The fields that describe what was sent: frozen once AutoGig has sent the bid, and while it is sending.
SENT_FIELDS = ("proposal", "bid_amount", "rate_type", "delivery_days", "milestones", "answers")

MAX_BIDS = 1000            # per user
SEND_LOCK_SECONDS = 600    # a send that has not finished after this long is presumed dead (as automation's stuck jobs)
HISTORY_CAP = 50
DESCRIPTION_LIMIT = 600
DEFAULT_RULES = {"minimumMatchScore": 0, "minimumBudget": 0, "dailyBidCap": 5}

# Marketplaces where the user always submits: their terms forbid automated submission, or there is no approved API.
MANUAL_ONLY_HOSTS = ("upwork.com", "fiverr.com", "linkedin.com", "contra.com", "toptal.com", "peopleperhour.com")
FREELANCER_HOSTS = ("freelancer.com",)

bids = records.collection(
    "radar_bids",
    uniques=[Unique(("user_id", "listing_id"), "one_bid_per_listing", "You already track a bid for this listing.")],
    indexes=[[("user_id", 1), ("updated_at", -1)]],
)

LISTING_FIELDS = ("title", "company", "source", "url", "tags", "budget", "currency", "description", "postedAt",
                  "matchScore", "rateType", "budgetMin", "proposals", "clientVerified", "manualSubmitOnly")
SIGNALS = ("rateType", "budgetMin", "proposals", "clientVerified", "manualSubmitOnly")


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def iso(value) -> str | None:
    if isinstance(value, datetime):
        return records.aware(value).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return value or None


def parse_iso(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _host(url: str) -> str:
    return (urlparse(url or "").hostname or "").lower()


def _on(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == d or host.endswith(f".{d}") for d in domains)


def is_upwork(listing: dict) -> bool:
    return (bool(listing.get("manualSubmitOnly")) or "upwork" in str(listing.get("source") or "").lower()
            or _on(_host(listing.get("url", "")), ("upwork.com",)))


def is_freelancer_com(listing_id: str, listing: dict) -> bool:
    return listing_id.startswith("flx-") or _on(_host(listing.get("url", "")), FREELANCER_HOSTS)


_FREELANCER_PROJECT = re.compile(r"(?:flx?-)?(\d{1,12})")


def freelancer_project_number(project_id: str) -> int | None:
    """The numeric Freelancer.com project id in "fl-123" (bidding page), "flx-123" (radar) or "123"."""
    match = _FREELANCER_PROJECT.fullmatch((project_id or "").strip())
    return int(match.group(1)) if match else None


def snapshot(row: dict) -> dict:
    """The part of a radar listing a bid keeps, so the board still works after the scan expires."""
    out = {k: row[k] for k in LISTING_FIELDS if row.get(k) is not None}
    out["description"] = str(row.get("description") or "")[:DESCRIPTION_LIMIT]
    out["tags"] = [str(t)[:60] for t in (row.get("tags") or [])][:6]
    return out


# --------------------------------------------------------------------------- #
# Send routes
# --------------------------------------------------------------------------- #
def automation_live(user: dict) -> bool:
    s = get_settings()
    return bool(s.worker_url and s.worker_key and is_owner(user))


def freelancer_route(user: dict) -> tuple[dict | None, str]:
    """({"via": "freelancer_api", "live": bool}, "") when AutoGig may place this user's Freelancer.com bids,
    else (None, why not)."""
    s = get_settings()
    if not s.freelancer_oauth_token:
        return None, "Submit it yourself on freelancer.com. AutoGig can't place Freelancer.com bids here yet."
    if not s.freelancer_sandbox and not s.freelancer_api_approved:
        return None, "Submit it yourself on freelancer.com until written API permission is confirmed."
    if not is_owner(user):
        return None, "Submit it yourself on freelancer.com. Connecting your own Freelancer.com account is coming soon."
    return {"via": "freelancer_api", "live": not s.freelancer_sandbox}, ""


def submission(bid: dict, user: dict) -> dict:
    """How this bid can be sent: `manual` (the user submits on the marketplace) is always possible until AutoGig
    has sent it; `automatic` names AutoGig's route, or is None."""
    listing = bid.get("listing") or {}
    if bid.get("submitted_via") in AUTOGIG_VIA:
        return {"manual": False, "automatic": None, "note": "AutoGig sent this bid."}
    if bid["stage"] not in UNSENT:
        return {"manual": False, "automatic": None, "note": "This bid is marked as sent."}
    if is_upwork(listing):
        return {"manual": True, "automatic": None,
                "note": "Submit it yourself on upwork.com. AutoGig never submits Upwork proposals."}
    if is_freelancer_com(bid["listing_id"], listing):
        route, why = freelancer_route(user)
        return {"manual": True, "automatic": route, "note": why}
    if _on(_host(listing.get("url", "")), MANUAL_ONLY_HOSTS):
        return {"manual": True, "automatic": None,
                "note": "This marketplace only accepts bids you submit yourself."}
    live = automation_live(user)
    return {"manual": True, "automatic": {"via": "automation", "live": live},
            "note": "" if live else "Automation is a rehearsal here and sends nothing. Submit it yourself, "
                                    "then mark it sent."}


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
def bid_out(bid: dict, user: dict) -> dict:
    listing = bid.get("listing") or {}
    return {
        "id": bid["id"],
        "listingId": bid["listing_id"],
        "kind": bid.get("kind", "job"),
        "title": listing.get("title", ""),
        "company": listing.get("company", ""),
        "source": listing.get("source", ""),
        "url": listing.get("url", ""),
        "tags": listing.get("tags", []),
        "budget": listing.get("budget"),
        "currency": listing.get("currency"),
        "matchScore": listing.get("matchScore"),
        "postedAt": listing.get("postedAt", ""),
        "description": listing.get("description", ""),
        "listing": {k: listing.get(k) for k in SIGNALS},
        "stage": bid["stage"],
        "proposal": bid.get("proposal", ""),
        "proposalId": bid.get("proposal_id"),
        "aiDrafted": bool(bid.get("ai_drafted")),
        "bidAmount": bid.get("bid_amount"),
        "rateType": bid.get("rate_type"),
        "deliveryDays": bid.get("delivery_days"),
        "milestones": bid.get("milestones") or [],
        "answers": bid.get("answers") or [],
        "notes": bid.get("notes", ""),
        "trackedAt": iso(bid.get("tracked_at") or bid.get("created_at")),
        "submittedAt": iso(bid.get("submitted_at")),
        "submittedVia": bid.get("submitted_via"),
        "stageChangedAt": iso(bid.get("stage_changed_at")),
        "automationJobId": bid.get("automation_job_id"),
        "externalBidId": bid.get("external_bid_id"),
        "sending": bool(_lock_held(bid)),
        "submission": submission(bid, user),
        "updatedAt": iso(bid.get("updated_at")),
    }


def brief(bid: dict) -> dict:
    """What a radar listing shows about the user's bid on it."""
    return {"id": bid["id"], "stage": bid["stage"], "bidAmount": bid.get("bid_amount"),
            "submittedAt": iso(bid.get("submitted_at")), "submittedVia": bid.get("submitted_via")}


def summarize(rows: list[dict]) -> dict:
    week_ago = records.now() - timedelta(days=7)
    by_stage = {s: 0 for s in STAGES}
    sent = replied = won = this_week = 0
    for bid in rows:
        by_stage[bid["stage"]] = by_stage.get(bid["stage"], 0) + 1
        if bid["stage"] in UNSENT:
            continue
        sent += 1
        replied += bid["stage"] in ("Interview", "Won")
        won += bid["stage"] == "Won"
        submitted = records.aware(bid.get("submitted_at") or bid.get("tracked_at") or bid.get("created_at"))
        this_week += isinstance(submitted, datetime) and submitted > week_ago
    return {"total": len(rows), "byStage": by_stage, "sent": sent, "sentThisWeek": this_week,
            "replied": replied, "won": won}


# --------------------------------------------------------------------------- #
# Reads
# --------------------------------------------------------------------------- #
async def get(user_id: str, bid_id: str) -> dict:
    bid = await bids.get(bid_id[:64], user_id=user_id)
    if bid is None:
        raise HTTPException(404, "Bid not found")
    return bid


async def for_listing(user_id: str, listing_id: str) -> dict | None:
    return await bids.find_one({"user_id": user_id, "listing_id": listing_id})


async def for_listings(user_id: str, listing_ids: list[str]) -> dict[str, dict]:
    if not listing_ids:
        return {}
    rows = await bids.find({"user_id": user_id, "listing_id": {"$in": list(dict.fromkeys(listing_ids))}},
                           limit=len(listing_ids))
    return {b["listing_id"]: b for b in rows}


async def list_for(user_id: str, kind: str | None = None) -> list[dict]:
    query = {"user_id": user_id}
    if kind:
        query["kind"] = kind
    return await bids.find(query, limit=MAX_BIDS, sort="updated_at")


# --------------------------------------------------------------------------- #
# Writes
# --------------------------------------------------------------------------- #
def _stage_fields(bid: dict | None, stage: str, via: str = "manual") -> dict:
    """The fields a move to `stage` sets, including the first-send time and the history entry."""
    at = records.now()
    current = bid["stage"] if bid else None
    if current == stage:
        return {}
    fields = {"stage": stage, "stage_changed_at": at,
              "history": [*((bid or {}).get("history") or []), {"stage": stage, "at": at, "via": via}][-HISTORY_CAP:]}
    if stage not in UNSENT and not (bid or {}).get("submitted_at"):
        fields["submitted_at"] = at
        if not (bid or {}).get("submitted_via"):
            fields["submitted_via"] = via
    return fields


def _lock_held(bid: dict) -> bool:
    lock = bid.get("sending")
    if not isinstance(lock, dict):
        return False
    # A provider may have accepted a timed-out submission. Reconcile before retrying.
    if lock.get("via") == "freelancer_api":
        return True
    started = records.aware(lock.get("at"))
    return isinstance(started, datetime) and (records.now() - started).total_seconds() < SEND_LOCK_SECONDS


def check_draftable(bid: dict) -> None:
    """Refuse a change to what was sent: AutoGig has sent the bid, or is sending it now."""
    if bid.get("submitted_via") in AUTOGIG_VIA:
        raise HTTPException(409, "AutoGig has sent this bid, so its proposal and price can't change.")
    if _lock_held(bid):
        raise HTTPException(409, "This bid is being sent right now. Try again in a moment.")


def check_editable(bid: dict, changes: dict) -> None:
    if _lock_held(bid) and "stage" in changes and changes["stage"] != bid["stage"]:
        raise HTTPException(409, "Provider confirmation is pending. Check the original bid before updating.")
    if any(k in changes and changes[k] != bid.get(k) for k in SENT_FIELDS):
        check_draftable(bid)
    if bid.get("submitted_via") in AUTOGIG_VIA and changes.get("stage") in UNSENT:
        raise HTTPException(409, "AutoGig has sent this bid, so it can't move back to Saved or Drafted.")


# The status an Upwork alert lead (routers/upwork_leads.py) takes when the bid on it moves. Status only: the user still
# submits on upwork.com themselves; AutoGig never automates Upwork.
LEAD_STATUS = {"Applied": "applied", "Interview": "applied", "Won": "won", "Lost": "closed", "Ghosted": "closed"}
SYNCED_LEAD_STATUSES = frozenset(LEAD_STATUS.values())


async def sync_lead_status(user_id: str, bid: dict) -> None:
    """Mirror a bid's stage onto the Upwork alert lead it came from. A dismissed lead stays dismissed; a bid moved back
    to Saved or Drafted puts a lead this sync had moved back to new."""
    from .routers.upwork_leads import LEAD_ID_PREFIX
    listing_id = str(bid.get("listing_id") or "")
    if not listing_id.startswith(LEAD_ID_PREFIX):
        return
    lead_id = listing_id[len(LEAD_ID_PREFIX):][:64]
    lead = await repo.get("upwork_leads", user_id, lead_id)
    if not lead or lead.get("status") == "dismissed":
        return
    target = LEAD_STATUS.get(bid.get("stage"))
    if target is None:
        target = "new" if lead.get("status") in SYNCED_LEAD_STATUSES else None
    if target and target != lead.get("status"):
        await repo.update("upwork_leads", user_id, lead_id, {"status": target, "bidStage": bid.get("stage")})


async def change(user_id: str, bid_id: str, changes: dict, *, via: str = "manual") -> dict:
    """Apply `changes` (stored field names; `stage` moves the bid) with a compare-and-set, retried on a race."""
    for _ in range(4):
        bid = await get(user_id, bid_id)
        check_editable(bid, changes)
        fields = {k: v for k, v in changes.items() if k != "stage" and v != bid.get(k)}
        if "stage" in changes:
            fields.update(_stage_fields(bid, changes["stage"], via))
        if not fields:
            return bid
        updated = await bids.update(bid_id, fields, expect_version=bid["version"])
        if updated is not None:
            if "stage" in fields:
                await sync_lead_status(user_id, updated)
            return updated
    raise HTTPException(409, "This bid changed while saving. Reload it and try again.")


async def create(user_id: str, listing_id: str, kind: str, listing: dict, changes: dict, *,
                 via: str = "manual", tracked_at: datetime | None = None, log: bool = True) -> dict:
    """A new bid. Raises records.Conflict when one already exists for the listing."""
    if await bids.count({"user_id": user_id}) >= MAX_BIDS:
        raise HTTPException(409, f"You can track up to {MAX_BIDS} bids. Remove some closed ones first.")
    stage = changes.get("stage", "Saved")
    # Explicit values (an import's own send and stage times) win over the ones a new move would set.
    fields = {**_stage_fields(None, stage, via), **{k: v for k, v in changes.items() if k != "stage" and v is not None}}
    fields.update(user_id=user_id, listing_id=listing_id, kind=kind, listing=snapshot(listing),
                  tracked_at=tracked_at or records.now())
    bid = await bids.insert(fields)
    if stage not in UNSENT:
        await sync_lead_status(user_id, bid)
    if log:
        await repo.log_activity(user_id, "Bidding", f"Tracked {'gig bid' if kind == 'gig' else 'application'} — "
                                f"{snapshot(listing).get('title', '')[:120]} → {stage}")
    return bid


async def track(user_id: str, listing_id: str, kind: str, listing: dict, changes: dict) -> tuple[dict, bool]:
    """Create the bid for a listing, or apply `changes` to the one already tracking it: (bid, created)."""
    existing = await for_listing(user_id, listing_id)
    if existing is None:
        try:
            return await create(user_id, listing_id, kind, listing, changes), True
        except records.Conflict:
            existing = await for_listing(user_id, listing_id)   # a parallel request tracked it first
            if existing is None:
                raise HTTPException(409, "This bid changed while saving. Reload it and try again.")
    return await change(user_id, existing["id"], changes), False


async def remove(user_id: str, bid_id: str) -> None:
    bid = await get(user_id, bid_id)
    if _lock_held(bid):
        raise HTTPException(409, "This bid is being sent right now. Try again in a moment.")
    if bid.get("submitted_via") in AUTOGIG_VIA:
        raise HTTPException(409, "AutoGig sent this bid, so it stays on your board. Move it to Lost or No reply instead.")
    await bids.delete(bid_id, user_id=user_id)


async def attach_draft(user_id: str, bid_id: str, text: str, proposal_id: str, ai: bool) -> dict:
    """Store an AI-drafted proposal on the bid; a Saved bid becomes Drafted."""
    bid = await get(user_id, bid_id)
    changes = {"proposal": text[:8000], "proposal_id": proposal_id, "ai_drafted": ai}
    if bid["stage"] == "Saved":
        changes["stage"] = "Drafted"
    return await change(user_id, bid_id, changes)


# --------------------------------------------------------------------------- #
# AutoGig sends: rules, daily cap, one send per bid
# --------------------------------------------------------------------------- #
async def rules_for(user_id: str) -> dict:
    settings = await repo.get_settings_doc(user_id, seed.SETTINGS)
    return {**DEFAULT_RULES, **(settings.get("bidRules") or {})}


async def check_rules(user_id: str, match_score: float | None, amount: float | None) -> None:
    rules = await rules_for(user_id)
    if match_score is not None and match_score < int(rules.get("minimumMatchScore", 0)):
        raise HTTPException(422, "This job is below your minimum match score.")
    if amount is not None and amount < float(rules.get("minimumBudget", 0)):
        raise HTTPException(422, "This bid is below your minimum budget rule.")


def today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


async def reserve_daily_slot(user_id: str) -> str:
    """Claim one of today's AutoGig sends. Returns the day to pass to `release_daily_slot` on failure."""
    day = today()
    cap = int((await rules_for(user_id)).get("dailyBidCap", DEFAULT_RULES["dailyBidCap"]))
    if not await repo.reserve_daily_bid_slot(user_id, day, cap):
        raise HTTPException(429, "Your daily bid cap has been reached.")
    return day


async def release_daily_slot(user_id: str, day: str) -> None:
    await repo.release_daily_bid_slot(user_id, day)


def check_sendable(bid: dict, via: str, user: dict) -> None:
    """Refuse a send that this bid's route doesn't allow, or that already happened."""
    if bid.get("submitted_via") in AUTOGIG_VIA:
        raise HTTPException(409, "AutoGig already sent this bid.")
    if bid["stage"] not in UNSENT:
        raise HTTPException(409, "This bid is marked as sent. Move it back to Drafted if it wasn't.")
    offer = submission(bid, user)
    if not offer["automatic"] or offer["automatic"]["via"] != via:
        raise HTTPException(422, offer["note"] or "AutoGig can't send this bid.")


async def claim_send(user: dict, bid_id: str, via: str) -> dict:
    """Mark the bid as being sent by `via`. Only one claim can hold a bid; a claim older than SEND_LOCK_SECONDS
    has expired."""
    for _ in range(4):
        bid = await get(user["id"], bid_id)
        check_sendable(bid, via, user)
        if _lock_held(bid):
            raise HTTPException(409, "This bid is being sent right now.")
        claimed = await bids.update(bid_id, {"sending": {"via": via, "at": records.now()}},
                                    expect_version=bid["version"])
        if claimed is not None:
            return claimed
    raise HTTPException(409, "This bid is being sent right now.")


async def release_send(user_id: str, bid_id: str) -> None:
    for _ in range(4):
        bid = await bids.get(bid_id, user_id=user_id)
        if bid is None or not bid.get("sending"):
            return
        if await bids.update(bid_id, {"sending": None}, expect_version=bid["version"]) is not None:
            return


async def mark_sent(user_id: str, bid_id: str, via: str, *, external_id: str | None = None) -> dict | None:
    """AutoGig sent the bid: record how and when, and move it to Applied unless the user already moved it on."""
    for _ in range(4):
        bid = await bids.get(bid_id, user_id=user_id)
        if bid is None:
            return None
        fields = {"sending": None, "submitted_via": via, "submitted_at": records.now()}
        if external_id:
            fields["external_bid_id"] = external_id
        if bid["stage"] in UNSENT:
            fields.update({k: v for k, v in _stage_fields(bid, "Applied", via).items()
                           if k not in ("submitted_at", "submitted_via")})
        updated = await bids.update(bid_id, fields, expect_version=bid["version"])
        if updated is not None:
            title = (bid.get("listing") or {}).get("title", "")[:120]
            await repo.log_activity(user_id, "Bidding", f"AutoGig sent the bid — {title} ({via})")
            return updated
    return None
