"""Capital program: identity checks, investor pool, early payment, protection.

SIMULATED SETTLEMENT. The ledger records every movement a licensed partner
would execute; no money moves. Product rules:

  * Early payment: an identity-verified freelancer can draw up to the policy
    share of a fixed-price, USD order that the platform's API has verified
    and recently confirmed. It is repaid by the freelancer after the
    platform pays them (marketplaces pay the freelancer's own account).
  * Protection fund (not insurance): covers losses the PLATFORM reports,
    such as a client cancellation or refund after cover starts. Each advance
    is covered automatically; cover can also be bought for an order. Claims
    are reviewed by an operator and paid only up to the fund's balance.
  * Investors: identity-verified, accredited attestation, risk disclosure
    acknowledged, allowed jurisdiction. They hold NAV-priced pool shares, so
    fee yield and write-offs are shared pro rata.

Money-moving steps follow intent -> idempotent ledger post -> mark done, so
`reconcile()` can finish any step interrupted between the two writes.
"""
import logging
import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from .. import db, repo
from ..compliance import approvals, audit, risk
from ..compliance.permissions import SYSTEM
from ..config import get_settings
from ..orders import store as order_store
from ..providers import outbox
from . import ledger, store, underwriting
from .ledger import LedgerRejected, line
from .policy import (
    ADVANCEABLE_STATUSES, LOSS_STATUSES, PENDING_LOSS_STATUSES, POOL_CURRENCY, TRUSTED_STATUS_SOURCES,
    bps_of, investor_jurisdictions, policy, split_fee,
)

log = logging.getLogger("autopilot.capital")

KYC_STATUSES = ("none", "pending", "verified", "rejected", "expired")
INVESTOR_BASES = ("income", "net_worth", "professional")
OPEN_ADVANCE = ("disbursing", "active", "overdue", "defaulted")
# Accepted, waiting for a reviewer: holds the order's one-open-advance slot and counts toward the freelancer's
# exposure, but no money has moved.
PENDING_APPROVAL = "pending_approval"
REPAY_SOURCES = ("external", "wallet")
ADVANCE_REPAYMENTS = "clearing:advance_repayments"  # carries the other side of repayments paid from a member wallet
VELOCITY_WINDOW_DAYS, VELOCITY_LIMIT = 7, 3
EARLY_CLAIM_DAYS = 7
REPEAT_CLAIMS_WINDOW_DAYS, REPEAT_CLAIMS_LIMIT = 90, 2
CLAIM_APPROVAL_TTL_HOURS = 336
MIN_DEPOSIT_CENTS = 10_00
MAX_DEPOSIT_CENTS = 1_000_000_00
# One displayed pool share = this many share units ($1.00 at launch).
DISPLAY_SHARE_UNITS = ledger.SHARE_SCALE * 100


class CapitalError(Exception):
    def __init__(self, message: str, status: int = 422, reasons: list[str] | None = None, extra: dict | None = None):
        super().__init__(message)
        self.status = status
        self.reasons = reasons or []
        self.extra = extra or {}   # machine-readable additions, e.g. verification.gates.detail()


async def require_verified(user_id: str, action: str, reasons: list[str] | None = None) -> None:
    """Refuse with the structured verification requirements (verification/gates.py) when `action` isn't allowed yet."""
    from ..verification import gates
    answer = await gates.check(user_id, action)
    if not answer["ok"]:
        raise CapitalError(answer["message"], 403, reasons, extra=gates.detail(answer))


def to_cents(amount) -> int | None:
    if amount is None:
        return None
    try:
        return int((Decimal(str(amount)) * 100).quantize(Decimal(1)))
    except (InvalidOperation, ValueError):
        return None


def _iso(value) -> str | None:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ") if value else None


async def _update(coll: str, record: dict, fields: dict) -> dict:
    """CAS update that reloads and retries on a concurrent change, failing
    only if the record left the state the caller expected."""
    updated = await store.update(coll, record["id"], {**fields, "updated_at": store.now()},
                                 expect_version=record["version"])
    if updated is None:
        raise CapitalError("This record changed while you were working on it. Refresh and try again.", 409)
    return updated


async def _notify_operators(title: str, body: str) -> None:
    for email in get_settings().owner_email_set:
        account = await db.find_user(email)
        if account and account.get("id"):
            await repo.notify(account["id"], title, body, "info")


# --------------------------------------------------------------------------- #
# Profiles and identity verification
# --------------------------------------------------------------------------- #
def _blank_profile(user_id: str) -> dict:
    return {
        "user_id": user_id, "roles": [],
        "kyc": {"status": "none", "legal_name": "", "country": "", "method": None,
                "submitted_at": None, "reviewed_at": None, "reviewed_by": None, "note": ""},
        "investor": {"accredited": False, "basis": None, "attested_at": None, "risk_ack_at": None},
    }


async def get_profile(user_id: str) -> dict:
    """The member's capital profile. A KYC "verified" that rests on a provider identity check past its validity is
    expired here (and stored so), so every gate that reads the profile honours verification expiry."""
    profile = await store.profile(user_id)
    if profile and (profile.get("kyc") or {}).get("status") == "verified":
        from ..verification import service as verification
        if await verification.expire_identity(user_id):
            profile = await store.profile(user_id)
    return profile or {**_blank_profile(user_id), "id": None, "version": 0}


def investor_check(profile: dict) -> list[str]:
    """Reasons the user can't invest yet; empty when they can."""
    reasons = []
    kyc = profile.get("kyc") or {}
    inv = profile.get("investor") or {}
    if kyc.get("status") != "verified":
        reasons.append("Identity verification isn't complete.")
    if not inv.get("accredited"):
        reasons.append("Accredited or professional investor status hasn't been attested.")
    if not inv.get("risk_ack_at"):
        reasons.append("The risk disclosure hasn't been acknowledged.")
    allowed = investor_jurisdictions()
    if allowed and (kyc.get("country") or "").upper() not in allowed:
        reasons.append("Investing isn't available in your country.")
    return reasons


async def submit_verification(user_id: str, *, legal_name: str, country: str, roles: list[str],
                              investor_basis: str | None, accredited: bool, risk_ack: bool) -> dict:
    legal_name = re.sub(r"\s+", " ", legal_name).strip()
    country = country.strip().upper()
    if len(legal_name) < 3:
        raise CapitalError("Enter your full legal name.")
    if not re.fullmatch(r"[A-Z]{2}", country):
        raise CapitalError("Use a two-letter country code, such as US or GB.")
    roles = sorted({r for r in roles if r in ("freelancer", "investor")})
    if not roles:
        raise CapitalError("Choose at least one role: freelancer or investor.")
    if "investor" in roles:
        if not accredited or investor_basis not in INVESTOR_BASES:
            raise CapitalError("Investors must attest accredited or professional status and give the basis.")
        if not risk_ack:
            raise CapitalError("Read and acknowledge the risk disclosure to invest.")
    current = await store.profile(user_id)
    now = store.now()
    kyc_fields = {"legal_name": legal_name, "country": country, "submitted_at": now,
                  "method": "operator_review", "note": ""}
    investor = {"accredited": bool(accredited) if "investor" in roles else False,
                "basis": investor_basis if "investor" in roles else None,
                "attested_at": now if "investor" in roles else None,
                "risk_ack_at": now if "investor" in roles and risk_ack else None}
    if current is None:
        profile = _blank_profile(user_id)
        profile.update(roles=roles, investor=investor)
        profile["kyc"].update(status="pending", **kyc_fields)
        try:
            saved = await store.insert("capital_profiles", user_id, profile)
        except store.Conflict:
            raise CapitalError("Your verification was just submitted. Refresh.", 409)
    else:
        kyc = dict(current["kyc"])
        if kyc.get("status") == "verified" and (kyc.get("legal_name"), kyc.get("country")) != (legal_name, country):
            raise CapitalError("Your identity is already verified. Contact support to change your name or country.", 409)
        if kyc.get("status") != "verified":
            kyc.update(status="pending", **kyc_fields)
        saved = await _update("capital_profiles", current, {"roles": sorted(set(current.get("roles", [])) | set(roles)),
                                                            "kyc": kyc, "investor": investor})
    await repo.log_activity(user_id, "Capital", f"Submitted verification ({', '.join(roles)})")
    if saved["kyc"]["status"] == "pending":
        await _notify_operators("Verification to review", f"{legal_name} ({country}) applied as {', '.join(roles)}.")
    return saved


async def review_verification(reviewer: dict, user_id: str, approve: bool, note: str) -> dict:
    if reviewer["id"] == user_id:
        raise CapitalError("You can't review your own verification.", 403)
    current = await store.profile(user_id)
    if current is None or current["kyc"].get("status") != "pending":
        raise CapitalError("There is no pending verification for this user.", 404)
    kyc = {**current["kyc"], "status": "verified" if approve else "rejected", "reviewed_at": store.now(),
           "reviewed_by": reviewer.get("email"), "note": note.strip()[:300]}
    saved = await _update("capital_profiles", current, {"kyc": kyc})
    await repo.notify(user_id, "Identity verified" if approve else "Verification not approved",
                      "You can now use early payment and insurance." if approve else (note or "Contact support for details."),
                      "success" if approve else "warning")
    await repo.log_activity(reviewer["id"], "Capital", f"{'Approved' if approve else 'Rejected'} verification for {user_id}")
    await audit.record({"id": reviewer["id"], "email": reviewer.get("email", ""), "kind": "staff"},
                       f"verification.identity.{'passed' if approve else 'failed'}", "capital_profile", user_id,
                       user_id=user_id, detail={"method": "operator_review", "note": note.strip()[:300]})
    return saved


async def pending_verifications() -> list[dict]:
    return await store.find("capital_profiles", {"kyc.status": "pending"}, limit=200)


# --------------------------------------------------------------------------- #
# Investor pool
# --------------------------------------------------------------------------- #
def _reserve_cents(bal: dict) -> int:
    return bps_of(max(0, ledger.nav_cents(bal)), policy().liquidity_reserve_bps)


def _advance_liquidity(bal: dict) -> int:
    return max(0, ledger.usd(bal, "pool:cash") - _reserve_cents(bal))


async def pool_summary() -> dict:
    bal = await ledger.balances()
    total = ledger.total_shares(bal)
    nav = ledger.nav_cents(bal)
    advances = await store.find("capital_advances", {"status": {"$in": list(OPEN_ADVANCE) + [
        "repaid", "covered", PENDING_APPROVAL]}}, limit=5000)
    from ..compliance import finance_config
    active = await finance_config.current()
    tiers = active["config"]["protection"]["tiers"]
    full = tiers["full"]
    by_status: dict[str, int] = {}
    for a in advances:
        by_status[a["status"]] = by_status.get(a["status"], 0) + 1
    settled = sum(by_status.get(s, 0) for s in ("repaid", "covered", "defaulted"))
    return {
        "settlement": ledger.SETTLEMENT,
        "currency": POOL_CURRENCY,
        "navCents": nav,
        "cashCents": ledger.usd(bal, "pool:cash"),
        "outstandingCents": ledger.usd(bal, "pool:advances"),
        "reserveCents": _reserve_cents(bal),
        "availableForAdvancesCents": _advance_liquidity(bal),
        "realisedYieldCents": -ledger.usd(bal, "pool:income"),
        "writtenOffCents": ledger.usd(bal, "pool:losses"),
        "sharePriceCents": nav * DISPLAY_SHARE_UNITS // total if total else 100,
        "totalShares": total / DISPLAY_SHARE_UNITS,
        "protectionFundCents": ledger.usd(bal, "protection:cash"),
        "protectionPaidCents": ledger.usd(bal, "protection:payouts"),
        "advances": by_status,
        "defaultRate": round(by_status.get("defaulted", 0) / settled, 4) if settled else 0.0,
        "policy": {
            "advanceRateBps": policy().advance_rate_bps, "feeBps": policy().fee_bps,
            "termDays": policy().term_days, "graceDays": policy().grace_days,
            "investorShareBps": policy().investor_share_bps, "protectionShareBps": policy().protection_share_bps,
            "platformShareBps": policy().platform_share_bps, "liquidityReserveBps": policy().liquidity_reserve_bps,
            # Single-rate fields kept for older clients: they describe the Full tier at the top of its band.
            "protectionMaxCoverBps": full["max_cover_bps"], "protectionMaxCoverCents": full["max_cover_cents"],
            "protectionPremiumBps": full["max_bps"], "protectionTermDays": full["term_days"],
            "protectionTiers": [{"tier": name, "label": t["label"], "minBps": t["min_bps"], "maxBps": t["max_bps"],
                                 "maxCoverBps": t["max_cover_bps"], "maxCoverCents": t["max_cover_cents"],
                                 "termDays": t["term_days"], "waitingDays": t["waiting_days"], "perils": t["perils"]}
                                for name, t in tiers.items()],
            # Early-payment terms by risk grade (E is never eligible); advanceRateBps/feeBps above are the base terms.
            "advanceGrades": {g: {"advanceRateBps": t["advance_rate_bps"], "feeBps": t["fee_bps"]}
                              for g, t in active["config"]["advance"]["grades"].items()},
            "configVersion": active["number"],
        },
    }


async def investor_position(user_id: str) -> dict:
    bal = await ledger.balances()
    units = ledger.shares(bal, f"shares:{user_id}")
    deposited = withdrawn = 0
    for entry in await ledger.entries(user_id=user_id, limit=5000):
        cash = sum(l["amount"] for l in entry["lines"] if l["account"] == "pool:cash")
        if entry["kind"] == "investor_deposit":
            deposited += cash
        elif entry["kind"] == "investor_withdrawal":
            withdrawn += -cash
    value = ledger.value_of_shares(bal, units)
    return {"shares": units / DISPLAY_SHARE_UNITS, "valueCents": value, "depositedCents": deposited,
            "withdrawnCents": withdrawn, "gainCents": value + withdrawn - deposited,
            "settlement": ledger.SETTLEMENT}


# Pool money that came from, or went back to, a member's AutoGig balance. The pool's own accounts stay
# self-balancing; this clearing account carries the other side, like clearing:advance_payouts.
POOL_FUNDING = "clearing:pool_funding"
FUNDING_SOURCES = ("external", "wallet")


def _wallet(user_id: str) -> str:
    return f"wallet:{user_id}"  # same account as market.wallet (market imports this module, so not imported here)


async def deposit(user_id: str, amount_cents: int, idem: str, source: str = "external") -> dict:
    """Buy pool shares. `source="wallet"` pays from the AutoGig USD balance (checked inside the ledger's
    serialised write, so it can't overdraw); "external" is a deposit from outside, as before."""
    reasons = investor_check(await get_profile(user_id))
    await require_verified(user_id, "invest", reasons)
    if reasons:
        raise CapitalError("You can't invest yet.", 403, reasons)
    if source not in FUNDING_SOURCES:
        raise CapitalError("Pay from your AutoGig balance or from outside.")
    if not MIN_DEPOSIT_CENTS <= amount_cents <= MAX_DEPOSIT_CENTS:
        raise CapitalError(f"Deposits must be between ${MIN_DEPOSIT_CENTS / 100:,.0f} and ${MAX_DEPOSIT_CENTS / 100:,.0f}.")

    def lines(bal: dict) -> list[dict]:
        minted = ledger.shares_for_deposit(bal, amount_cents)
        if minted <= 0:
            raise LedgerRejected("The deposit is too small to buy a share at the current price.")
        out = [line("pool:cash", amount_cents), line("pool:capital", -amount_cents),
               line(f"shares:{user_id}", minted, "SHARE"), line("shares:issued", -minted, "SHARE")]
        if source == "wallet":
            out += [line(_wallet(user_id), -amount_cents), line(POOL_FUNDING, amount_cents)]
        return out

    def check(after: dict) -> None:
        if source == "wallet" and ledger.usd(after, _wallet(user_id)) < 0:
            raise LedgerRejected("Not enough in your AutoGig balance. Add money in Banking first.")

    try:
        entry = await ledger.post("investor_deposit", lines, memo=f"Investor deposit {amount_cents / 100:,.2f} USD"
                                  + (" from your AutoGig balance" if source == "wallet" else ""),
                                  refs={"user_id": user_id}, idem=f"deposit:{user_id}:{idem}", check=check)
    except LedgerRejected as exc:
        raise CapitalError(str(exc), 409)
    await repo.log_activity(user_id, "Capital", f"Deposited ${amount_cents / 100:,.2f} into the pool (simulated)")
    return entry


async def withdraw(user_id: str, amount_cents: int | None, idem: str, destination: str = "external") -> dict:
    """Redeem pool shares. `destination="wallet"` pays into the AutoGig USD balance."""
    await require_verified(user_id, "investor_withdraw")
    if destination not in FUNDING_SOURCES:
        raise CapitalError("Withdraw to your AutoGig balance or to outside.")

    def lines(bal: dict) -> list[dict]:
        held = ledger.shares(bal, f"shares:{user_id}")
        amount = ledger.value_of_shares(bal, held) if amount_cents is None else amount_cents
        if amount <= 0:
            raise LedgerRejected("You have nothing to withdraw.")
        burn = min(ledger.shares_to_burn(bal, amount), held) if amount_cents is None else ledger.shares_to_burn(bal, amount)
        if burn > held:
            raise LedgerRejected("That's more than your position is worth.")
        out = [line("pool:cash", -amount), line("pool:capital", amount),
               line(f"shares:{user_id}", -burn, "SHARE"), line("shares:issued", burn, "SHARE")]
        if destination == "wallet":
            out += [line(_wallet(user_id), amount), line(POOL_FUNDING, -amount)]
        return out

    def check(after: dict) -> None:
        if ledger.usd(after, "pool:cash") < 0:
            raise LedgerRejected("Not enough uncommitted cash in the pool right now; most capital is out in early "
                                 "payments. Try a smaller amount or wait for repayments.")
        if ledger.shares(after, f"shares:{user_id}") < 0:
            raise LedgerRejected("That's more than your position is worth.")

    entry = await ledger.post("investor_withdrawal", lines,
                              memo="Investor withdrawal" + (" to your AutoGig balance" if destination == "wallet" else ""),
                              refs={"user_id": user_id}, idem=f"withdraw:{user_id}:{idem}", check=check)
    paid = sum(l["amount"] for l in entry["lines"] if l["account"] == "pool:capital")
    await repo.log_activity(user_id, "Capital", f"Withdrew ${paid / 100:,.2f} from the pool (simulated)")
    return entry


# --------------------------------------------------------------------------- #
# Early payment
# --------------------------------------------------------------------------- #
def _principal_due(adv: dict) -> int:
    return adv["principal_cents"] - adv.get("principal_repaid_cents", 0) - adv.get("principal_covered_cents", 0)


def _fee_due(adv: dict) -> int:
    return adv["fee_cents"] - adv.get("fee_repaid_cents", 0) - adv.get("fee_waived_cents", 0)


async def _freelancer_exposure(user_id: str, *, exclude: str | None = None) -> tuple[int, bool]:
    """Principal still out (or awaiting approval) across the freelancer's open early payments, and whether any is in
    default. `exclude` leaves one advance out (the one being approved, which is open while it waits)."""
    open_advances = [a for a in await store.find("capital_advances", {"user_id": user_id, "open": True})
                     if a["id"] != exclude]
    outstanding = sum(_principal_due(a) for a in open_advances)
    return outstanding, any(a["status"] == "defaulted" for a in open_advances)


def underwrite(order: dict, profile: dict, outstanding: int, in_default: bool, bal: dict,
               assessment: dict | None = None) -> dict:
    """Whether `order` can back an early payment, and up to how much. `assessment` (underwriting.assess_advance)
    supplies the risk grade's advance rate and fee; without it the base policy terms apply."""
    p = policy()
    reasons: list[str] = []
    rate_bps, fee_bps = p.advance_rate_bps, p.fee_bps
    if assessment is not None:
        if assessment["gate"]["blocked"]:
            reasons += assessment["gate"]["reasons"]
        if assessment["terms"] is None:
            reasons.append(f"Risk grade {assessment['grade']} (score {assessment['score']}) doesn't qualify right now.")
        else:
            rate_bps, fee_bps = assessment["terms"]["advance_rate_bps"], assessment["terms"]["fee_bps"]
        if get_settings().finance_providers_approved and assessment["level"] < 2:
            reasons.append("Verify a payout bank account first; early payments are sent there.")
    if profile["kyc"].get("status") != "verified":
        reasons.append("Complete identity verification first.")
    if in_default:
        reasons.append("You have an early payment in default.")
    if order.get("verification_status") != "verified":
        reasons.append("Only orders verified by the platform's API qualify.")
    if order.get("pricing") != "fixed":
        reasons.append("Only fixed-price orders qualify; an hourly rate isn't a contract value.")
    if order.get("status") not in ADVANCEABLE_STATUSES:
        reasons.append(f"The order is {order.get('status')}; only active or delivered orders qualify.")
    if (order.get("currency") or "").upper() != POOL_CURRENCY:
        reasons.append("Only USD orders qualify for now.")
    if order.get("data_expired"):
        reasons.append("Order details have expired; sync the account first.")
    synced = store.aware(order.get("last_synced_at"))
    if synced is None or store.now() - synced > timedelta(hours=p.order_freshness_hours):
        reasons.append(f"The platform hasn't confirmed this order in the last {p.order_freshness_hours} hours; sync the account.")
    order_cents = to_cents(order.get("amount")) or 0
    if order_cents <= 0:
        reasons.append("The order has no amount.")
    by_order = bps_of(order_cents, rate_bps)
    headroom = p.max_outstanding_per_freelancer_cents - outstanding
    liquidity = _advance_liquidity(bal)
    limit = max(0, min(by_order, p.max_advance_cents, headroom, liquidity))
    if not reasons and limit < p.min_advance_cents:
        if liquidity < p.min_advance_cents:
            reasons.append("The pool doesn't have enough available capital right now.")
        elif headroom < p.min_advance_cents:
            reasons.append("You've reached your early-payment limit; repay an advance first.")
        else:
            reasons.append("The order is too small for an early payment.")
    out = {"eligible": not reasons, "reasons": reasons, "orderCents": order_cents,
           "maxPrincipalCents": limit if not reasons else 0, "feeBps": fee_bps, "advanceRateBps": rate_bps}
    if assessment is not None:
        out["risk"] = {"score": assessment["score"], "grade": assessment["grade"], "factors": assessment["factors"],
                       "level": assessment["level"], "configVersion": assessment["config_version"]}
    return out


def _order_evidence(order: dict) -> dict:
    """What the platform's API said about the order when the early payment was quoted: the reviewer's evidence."""
    return {"verification_status": order.get("verification_status"), "status": order.get("status"),
            "status_source": order.get("status_source"), "last_synced_at": order.get("last_synced_at"),
            "platform": order.get("platform"), "external_order_id": order.get("external_order_id"),
            "amount": order.get("amount"), "currency": order.get("currency"), "pricing": order.get("pricing"),
            "client": order.get("client_name") or order.get("client_id")}


async def eligible_orders(user_id: str) -> list[dict]:
    profile = await get_profile(user_id)
    outstanding, in_default = await _freelancer_exposure(user_id)
    bal = await ledger.balances()
    ctx = await underwriting.advance_context(user_id)
    open_orders = {a["order_id"] for a in await store.find("capital_advances", {"user_id": user_id, "open": True})}
    covered = {c["order_id"] for c in await store.find("capital_coverages", {"user_id": user_id, "status": "active"})}
    rows = []
    for order in await order_store.list_orders(user_id, {"verification_status": "verified"}, limit=300):
        assessment = await underwriting.assess_advance(user_id, order, ctx)
        result = underwrite(order, profile, outstanding, in_default, bal, assessment)
        if order["id"] in open_orders:
            result = {**result, "eligible": False, "maxPrincipalCents": 0,
                      "reasons": ["This order already has an early payment."]}
        rows.append({"order": order, "underwriting": result, "covered": order["id"] in covered})
    return rows


async def quote(user_id: str, order_id: str, principal_cents: int | None) -> dict:
    p = policy()
    order = await order_store.get_order(user_id, order_id)
    if order is None:
        raise CapitalError("Order not found.", 404)
    from ..verification import gates
    gate = await gates.check(user_id, "early_pay")
    outstanding, in_default = await _freelancer_exposure(user_id)
    assessment = await underwriting.assess_advance(user_id, order)
    uw = underwrite(order, await get_profile(user_id), outstanding, in_default, await ledger.balances(), assessment)
    if await store.find("capital_advances", {"user_id": user_id, "order_id": order_id, "open": True}, limit=1):
        uw = {**uw, "eligible": False, "reasons": ["This order already has an early payment."]}
    if not gate["ok"]:
        uw = {**uw, "eligible": False, "reasons": [r for r in uw["reasons"] if "identity" not in r] + [gate["message"]]}
    if not uw["eligible"]:
        raise CapitalError("This order doesn't qualify for early payment.", 422, uw["reasons"],
                           extra=None if gate["ok"] else gates.detail(gate))
    principal = uw["maxPrincipalCents"] if principal_cents is None else principal_cents
    if not p.min_advance_cents <= principal <= uw["maxPrincipalCents"]:
        raise CapitalError(f"Choose between ${p.min_advance_cents / 100:,.2f} and "
                           f"${uw['maxPrincipalCents'] / 100:,.2f}.")
    fee = max(1, bps_of(principal, uw["feeBps"]))
    route = underwriting.approval_route(assessment, principal, assessment["config"])
    now = store.now()
    return await store.insert("capital_advances", user_id, {
        "order_id": order_id, "platform": order["platform"], "order_external_id": order.get("external_order_id"),
        "order_title": order.get("title"), "order_cents": uw["orderCents"], "currency": POOL_CURRENCY,
        "principal_cents": principal, "fee_cents": fee, "fee_split": split_fee(fee, p),
        "fee_bps": uw["feeBps"], "advance_rate_bps": uw["advanceRateBps"],
        "risk": {"score": assessment["score"], "grade": assessment["grade"], "factors": assessment["factors"],
                 "level": assessment["level"], "flags": assessment["flags"]},
        "terms_version": assessment["config_version"], "approval_route": route,
        "order_evidence": _order_evidence(order),
        "status": "quoted", "open": False, "quote_expires_at": now + timedelta(minutes=p.quote_ttl_minutes),
        "term_days": p.term_days, "grace_days": p.grace_days,
        "principal_repaid_cents": 0, "fee_repaid_cents": 0, "principal_covered_cents": 0,
        "fee_waived_cents": 0, "written_off_cents": 0, "repayments": [], "coverage_id": None,
        "settlement": ledger.SETTLEMENT,
    })


async def _disburse(adv: dict) -> dict:
    """Post the disbursement for an advance in `disbursing` and activate it."""
    p = policy()
    principal = adv["principal_cents"]

    def check(after: dict) -> None:
        if ledger.usd(after, "pool:cash") < bps_of(max(0, ledger.nav_cents(after)), p.liquidity_reserve_bps):
            raise LedgerRejected("The pool no longer has enough available capital.")

    try:
        entry = await ledger.post("advance_disbursed", [line("pool:advances", principal), line("pool:cash", -principal)],
                                  memo=f"Early payment on {adv['platform']} order {adv.get('order_external_id')}",
                                  refs={"user_id": adv["user_id"], "advance_id": adv["id"]},
                                  idem=f"advance:{adv['id']}:disburse", check=check)
    except LedgerRejected as exc:
        await _update("capital_advances", adv, {"status": "cancelled", "open": False, "cancel_reason": str(exc)})
        raise CapitalError(str(exc), 409)
    now = store.now()
    cover = await store.insert("capital_coverages", adv["user_id"], {
        "order_id": adv["order_id"], "kind": "advance", "advance_id": adv["id"], "platform": adv["platform"],
        "order_title": adv.get("order_title"), "covered_cents": principal, "premium_cents": 0,
        "status": "active", "starts_at": now, "ends_at": None,
    })
    adv = await _update("capital_advances", adv, {
        "status": "active", "accepted_at": adv.get("accepted_at") or now,
        "due_at": now + timedelta(days=adv["term_days"]), "disbursed_seq": entry["seq"], "coverage_id": cover["id"],
    })
    await outbox.enqueue("payout", amount_cents=principal, subject_type="advance", subject_id=adv["id"],
                         user_id=adv["user_id"], destination=await _bank_destination(adv["user_id"]),
                         idem_key=f"advance:{adv['id']}:payout", ledger_seq=entry["seq"],
                         memo=f"Early payment on {adv['platform']} order")
    await audit.record(SYSTEM, "advance.disbursed", "advance", adv["id"], user_id=adv["user_id"],
                       detail={"principal_cents": principal, "ledger_seq": entry["seq"]})
    return adv


async def _bank_destination(user_id: str) -> dict:
    """Where a payout goes (or a collection comes from): the newest verified bank account. Until one exists the
    operation records that, and a live partner adapter refuses it (early payments then require a verified account)."""
    from ..verification import service as verification
    account = await verification.primary_bank_account(user_id)
    if account is None:
        return {"type": "none", "note": "No verified bank account on file."}
    # provider_ref is the partner's handle for the verified account (set when bank verification passed); a live rail
    # pays to it, never to a stored account number.
    return {"type": "bank_account", "bank_account_id": account["id"], "last4": account["last4"],
            "provider_ref": account.get("provider_ref")}


async def accept(user_id: str, advance_id: str, accept_terms: bool) -> dict:
    """Accept a quote. Low-risk early payments (the approval route says auto) disburse at once; the rest wait for a
    reviewer in the compliance approval queue (one or two approvers, compliance/approvals.py)."""
    if not accept_terms:
        raise CapitalError("Accept the repayment terms to receive the early payment.")
    adv = await store.get("capital_advances", advance_id, user_id=user_id)
    if adv is None:
        raise CapitalError("Quote not found.", 404)
    if adv["status"] == "disbursing":
        return await _disburse(adv)  # finish an interrupted acceptance
    if adv["status"] == PENDING_APPROVAL:
        return adv
    if adv["status"] != "quoted":
        raise CapitalError(f"This quote is {adv['status']}.", 409)
    if store.aware(adv["quote_expires_at"]) < store.now():
        await _update("capital_advances", adv, {"status": "expired"})
        raise CapitalError("This quote expired. Request a new one.", 409)
    order = await order_store.get_order(user_id, adv["order_id"])
    outstanding, in_default = await _freelancer_exposure(user_id)
    assessment = await underwriting.assess_advance(user_id, order) if order else None
    uw = underwrite(order or {}, await get_profile(user_id), outstanding, in_default, await ledger.balances(), assessment)
    if not uw["eligible"] or adv["principal_cents"] > uw["maxPrincipalCents"] or uw["feeBps"] > adv.get(
            "fee_bps", uw["feeBps"]):
        await _update("capital_advances", adv, {"status": "expired"})
        raise CapitalError("The order no longer qualifies for these terms. Request a new quote.", 409, uw["reasons"])
    route = underwriting.approval_route(assessment, adv["principal_cents"], assessment["config"])
    await _velocity_check(user_id, adv)
    if route["route"] == "manual":
        return await _submit_for_approval(user_id, adv, assessment, route)
    try:
        adv = await _update("capital_advances", adv, {"status": "disbursing", "open": True, "approval_route": route,
                                                       "accepted_at": store.now()})
    except store.Conflict:
        raise CapitalError("This order already has an early payment.", 409)
    await audit.record({"id": user_id, "kind": "user"}, "advance.auto_approved", "advance", adv["id"], user_id=user_id,
                       detail={"principal_cents": adv["principal_cents"], "grade": (adv.get("risk") or {}).get("grade"),
                               "score": (adv.get("risk") or {}).get("score")})
    adv = await _disburse(adv)
    await _tell_disbursed(adv)
    await repo.log_activity(user_id, "Capital", f"Accepted early payment {adv['id']} (simulated)")
    return adv


async def _tell_disbursed(adv: dict) -> None:
    await repo.notify(adv["user_id"], "Early payment sent (simulated)",
                      f"${adv['principal_cents'] / 100:,.2f} on {adv.get('order_title') or adv['platform']} order. "
                      f"Repay ${(adv['principal_cents'] + adv['fee_cents']) / 100:,.2f} by "
                      f"{store.aware(adv['due_at']):%b %d}.", "success")


async def _velocity_check(user_id: str, adv: dict) -> None:
    since = store.now() - timedelta(days=VELOCITY_WINDOW_DAYS)
    recent = [a for a in await store.find("capital_advances", {"user_id": user_id}, limit=200)
              if a.get("accepted_at") and store.aware(a["accepted_at"]) >= since and a["id"] != adv["id"]]
    if len(recent) + 1 >= VELOCITY_LIMIT:
        await risk.raise_flag("advance.velocity", user_id=user_id, subject_type="user", subject_id=user_id,
                              detail={"accepted_in_window": len(recent) + 1, "window_days": VELOCITY_WINDOW_DAYS})


async def _submit_for_approval(user_id: str, adv: dict, assessment: dict, route: dict) -> dict:
    try:
        adv = await _update("capital_advances", adv, {"status": PENDING_APPROVAL, "open": True, "approval_route": route,
                                                       "accepted_at": store.now()})
    except store.Conflict:
        raise CapitalError("This order already has an early payment.", 409)
    try:
        approval = await approvals.request(
            "advance", subject_type="advance", subject_id=adv["id"], subject_user_id=user_id,
            summary=f"Early payment ${adv['principal_cents'] / 100:,.2f} on {adv['platform']} order "
                    f"{adv.get('order_title') or adv.get('order_external_id') or ''}".strip(),
            amount_cents=adv["principal_cents"], required=route["required"],
            requested_by={"id": user_id, "email": "", "kind": "user"},
            risk={"score": assessment["score"], "grade": assessment["grade"], "factors": assessment["factors"],
                  "flags": assessment["flags"], "level": assessment["level"]},
            context={"reasons": route["reasons"], "order_evidence": adv.get("order_evidence"),
                     "fee_cents": adv["fee_cents"], "term_days": adv["term_days"]},
            ttl_hours=assessment["config"]["approvals"]["ttl_hours"])
    except approvals.ApprovalError:
        adv = await _update("capital_advances", adv, {"status": "cancelled", "open": False,
                                                       "cancel_reason": "Couldn't open the approval."})
        raise CapitalError("This early payment is already waiting for approval.", 409)
    adv = await _update("capital_advances", adv, {"approval_id": approval["id"]})
    await repo.notify(user_id, "Early payment sent for review",
                      "A reviewer will look at it shortly; you'll be notified of the decision. " + " ".join(route["reasons"]),
                      "info")
    await _notify_operators("Early payment to approve",
                            f"${adv['principal_cents'] / 100:,.2f}, grade {assessment['grade']}"
                            f"{' (two approvers)' if approval['required'] == 2 else ''}.")
    return adv


async def _approve_advance(approval: dict, actor: dict) -> None:
    adv = await store.get("capital_advances", approval["subject"]["id"])
    if adv is None:
        raise approvals.ExecutionRefused("The early payment no longer exists.")
    if adv["status"] in ("active", "overdue", "repaid", "covered", "defaulted"):
        return  # already disbursed: finishing an interrupted execution
    if adv["status"] == "disbursing":
        adv = await _disburse(adv)
        await _tell_disbursed(adv)
        return
    if adv["status"] != PENDING_APPROVAL:
        raise approvals.ExecutionRefused(f"The early payment is {adv['status']}.")
    order = await order_store.get_order(adv["user_id"], adv["order_id"])
    outstanding, in_default = await _freelancer_exposure(adv["user_id"], exclude=adv["id"])
    assessment = await underwriting.assess_advance(adv["user_id"], order) if order else None
    if assessment is not None and assessment["terms"] is not None:
        # A person approved these terms. Safety still gets re-checked below (identity, default, blocking flags, the
        # order, liquidity, the exposure limit), but a grade that drifted since the request doesn't re-cap them;
        # only falling to grade E (no terms at all) does.
        assessment = {**assessment, "terms": {"advance_rate_bps": adv.get("advance_rate_bps") or assessment["terms"][
            "advance_rate_bps"], "fee_bps": adv.get("fee_bps") or assessment["terms"]["fee_bps"]}}
    uw = underwrite(order or {}, await get_profile(adv["user_id"]), outstanding, in_default, await ledger.balances(),
                    assessment)
    if not uw["eligible"] or adv["principal_cents"] > uw["maxPrincipalCents"]:
        await _update("capital_advances", adv, {"status": "cancelled", "open": False,
                                                "cancel_reason": "; ".join(uw["reasons"]) or "No longer qualifies."})
        await repo.notify(adv["user_id"], "Early payment couldn't be sent",
                          "It was approved, but the order no longer qualifies: " + "; ".join(uw["reasons"]), "warning")
        raise approvals.ExecutionRefused("The order no longer qualifies: " + "; ".join(uw["reasons"]))
    adv = await _update("capital_advances", adv, {"status": "disbursing", "approved_by": [
        d["by"]["email"] for d in approval.get("decisions") or [] if d["decision"] == "approve"]})
    try:
        adv = await _disburse(adv)
    except CapitalError as exc:
        raise approvals.ExecutionRefused(str(exc))
    await _tell_disbursed(adv)
    await repo.log_activity(adv["user_id"], "Capital", f"Early payment {adv['id']} approved and sent (simulated)")


async def _reject_advance(approval: dict, actor: dict) -> None:
    adv = await store.get("capital_advances", approval["subject"]["id"])
    if adv is None or adv["status"] != PENDING_APPROVAL:
        return
    note = next((d["note"] for d in reversed(approval.get("decisions") or []) if d["decision"] == "reject"), "")
    await _update("capital_advances", adv, {"status": "declined", "open": False, "decline_note": note})
    await repo.notify(adv["user_id"], "Early payment declined", note or "Contact support for details.", "warning")


async def _expire_advance(approval: dict) -> None:
    adv = await store.get("capital_advances", approval["subject"]["id"])
    if adv is None or adv["status"] != PENDING_APPROVAL:
        return
    await _update("capital_advances", adv, {"status": "expired", "open": False})
    await repo.notify(adv["user_id"], "Early payment request expired",
                      "It wasn't reviewed in time. Request a new quote if you still need it.", "warning")


async def withdraw_request(user_id: str, advance_id: str) -> dict:
    """The freelancer withdraws an early payment that's still waiting for approval."""
    adv = await store.get("capital_advances", advance_id, user_id=user_id)
    if adv is None:
        raise CapitalError("Early payment not found.", 404)
    if adv["status"] != PENDING_APPROVAL:
        raise CapitalError(f"This early payment is {adv['status']}; only a request waiting for review can be withdrawn.", 409)
    pending = await approvals.live_for("advance", advance_id)
    if pending and pending["status"] == "approved":
        raise CapitalError("It was just approved and is being sent.", 409)
    adv = await _update("capital_advances", adv, {"status": "withdrawn", "open": False})
    if pending:
        await approvals.cancel(pending, {"id": user_id, "kind": "user"}, "Withdrawn by the applicant")
    return adv


approvals.register("advance", approvals.Handler(permission="compliance.approve", on_approved=_approve_advance,
                                                on_rejected=_reject_advance, on_expired=_expire_advance))


async def _post_repayment(adv: dict, rep: dict) -> None:
    """Raises LedgerRejected only for a repayment from the member's wallet that the balance no longer covers."""
    p_part, f_part = rep["principal_cents"], rep["fee_cents"]
    split = split_fee(f_part, policy())
    principal_account = "pool:losses" if rep.get("recovery") else "pool:advances"
    lines = []
    if p_part:
        lines += [line("pool:cash", p_part), line(principal_account, -p_part)]
    if f_part:
        lines += [line("pool:cash", split["investors"]), line("pool:income", -split["investors"]),
                  line("protection:cash", split["protection"]), line("protection:income", -split["protection"]),
                  line("platform:cash", split["platform"]), line("platform:income", -split["platform"])]
    check = None
    if rep.get("source") == "wallet":
        lines += [line(_wallet(adv["user_id"]), -rep["amount_cents"]), line(ADVANCE_REPAYMENTS, rep["amount_cents"])]
        check = ledger.require_non_negative(_wallet(adv["user_id"]))
    lines = [item for item in lines if item["amount"] != 0]
    await ledger.post("advance_repayment", lines, memo=f"Repayment on early payment {adv['id']}"
                      + (" from your AutoGig balance" if rep.get("source") == "wallet" else ""),
                      refs={"user_id": adv["user_id"], "advance_id": adv["id"], "repayment_id": rep["id"]},
                      idem=f"advance:{adv['id']}:repay:{rep['id']}", check=check)


async def repay(user_id: str, advance_id: str, amount_cents: int, source: str = "external") -> dict:
    """Record a repayment: intent on the advance (the CAS serialises concurrent repayments, so nobody can repay more
    than is due), then the idempotent ledger post, then mark it posted. A wallet repayment the balance can't cover is
    reverted and refused."""
    if source not in REPAY_SOURCES:
        raise CapitalError("Repay from your AutoGig balance or from outside.")
    adv = await store.get("capital_advances", advance_id, user_id=user_id)
    if adv is None:
        raise CapitalError("Early payment not found.", 404)
    if adv["status"] not in ("active", "overdue", "defaulted"):
        raise CapitalError(f"This early payment is {adv['status']}.", 409)
    principal_due, fee_due = _principal_due(adv), _fee_due(adv)
    if amount_cents <= 0 or amount_cents > principal_due + fee_due:
        raise CapitalError(f"Enter an amount up to ${(principal_due + fee_due) / 100:,.2f}.")
    if source == "wallet" and ledger.usd(await ledger.balances(), _wallet(user_id)) < amount_cents:
        raise CapitalError("Not enough in your AutoGig balance. Add money in Banking first.", 409)
    p_part = min(amount_cents, principal_due)
    f_part = amount_cents - p_part
    rep = {"id": f"r{len(adv.get('repayments', [])) + 1}-{store.now():%Y%m%d%H%M%S%f}",
           "amount_cents": amount_cents, "principal_cents": p_part, "fee_cents": f_part, "source": source,
           "recovery": adv["status"] == "defaulted", "prior_status": adv["status"], "at": store.now(), "posted": False}
    settled = principal_due - p_part == 0 and fee_due - f_part == 0
    fields = {"repayments": adv.get("repayments", []) + [rep],
              "principal_repaid_cents": adv.get("principal_repaid_cents", 0) + p_part,
              "fee_repaid_cents": adv.get("fee_repaid_cents", 0) + f_part}
    if rep["recovery"]:
        fields["written_off_cents"] = adv.get("written_off_cents", 0) - p_part
    if settled:
        fields.update(status="repaid", open=False, closed_at=store.now())
    adv = await _update("capital_advances", adv, fields)  # intent first
    try:
        await _post_repayment(adv, rep)                     # idempotent
    except LedgerRejected as exc:
        await _revert_repayment(adv, rep["id"])
        raise CapitalError(str(exc), 409)
    adv = await _mark_repayment_posted(adv, rep["id"])
    if settled:
        await _repaid(adv)
    await audit.record({"id": user_id, "kind": "user"}, "advance.repayment", "advance", advance_id, user_id=user_id,
                       detail={"amount_cents": amount_cents, "principal_cents": p_part, "fee_cents": f_part,
                               "source": source, "settled": settled})
    await repo.log_activity(user_id, "Capital", f"Repaid ${amount_cents / 100:,.2f} on early payment {advance_id} (simulated)")
    return adv


async def _repaid(adv: dict) -> None:
    if adv.get("coverage_id"):
        cover = await store.get("capital_coverages", adv["coverage_id"])
        if cover and cover["status"] == "active":
            await _update("capital_coverages", cover, {"status": "expired", "ends_at": store.now()})


async def _revert_repayment(adv: dict, rep_id: str) -> dict | None:
    """Undo a recorded repayment whose ledger post was refused (nothing moved). Runs as compare-and-set retries."""
    for _ in range(6):
        adv = await store.get("capital_advances", adv["id"])
        rep = next((r for r in adv.get("repayments", []) if r["id"] == rep_id), None)
        if rep is None or rep.get("posted"):
            return adv
        fields = {"repayments": [r for r in adv["repayments"] if r["id"] != rep_id],
                  "principal_repaid_cents": adv.get("principal_repaid_cents", 0) - rep["principal_cents"],
                  "fee_repaid_cents": adv.get("fee_repaid_cents", 0) - rep["fee_cents"],
                  "updated_at": store.now()}
        if rep.get("recovery"):
            fields["written_off_cents"] = adv.get("written_off_cents", 0) + rep["principal_cents"]
        if adv["status"] == "repaid":
            fields.update(status=rep.get("prior_status") or "active", open=True, closed_at=None)
        try:
            updated = await store.update("capital_advances", adv["id"], fields, expect_version=adv["version"])
        except store.Conflict:
            fields.pop("open")  # another advance took the order's open slot meanwhile; keep this one closed
            updated = await store.update("capital_advances", adv["id"], fields, expect_version=adv["version"])
        if updated:
            return updated
    return None


async def advance_detail(user_id: str | None, advance_id: str) -> dict:
    """Repayment tracking for one early payment: where it stands against its due date and grace period, every
    repayment, its ledger entries, its approval and its audit trail. `user_id` None is a staff read."""
    adv = await store.get("capital_advances", advance_id, user_id=user_id)
    if adv is None:
        raise CapitalError("Early payment not found.", 404)
    now = store.now()
    due = store.aware(adv.get("due_at"))
    grace_ends = due + timedelta(days=adv["grace_days"]) if due else None
    if adv["status"] in ("repaid", "covered"):
        stage = "settled"
    elif adv["status"] == "defaulted":
        stage = "defaulted"
    elif due is None:
        stage = adv["status"]
    elif now < due - timedelta(days=3):
        stage = "upcoming"
    elif now < due:
        stage = "due_soon"
    elif now < grace_ends:
        stage = "grace"
    else:
        stage = "overdue"
    entries = [e for e in await ledger.entries(user_id=adv["user_id"], limit=2000)
               if (e.get("refs") or {}).get("advance_id") == advance_id]
    approval = await approvals.live_for("advance", advance_id) or (
        await approvals.get(adv["approval_id"]) if adv.get("approval_id") else None)
    return {
        "advance": adv, "stage": stage, "due_at": due, "grace_ends_at": grace_ends,
        "days_to_due": (due - now).days if due and now < due else 0,
        "days_overdue": (now - due).days if due and now >= due and stage not in ("settled",) else 0,
        "principal_due_cents": _principal_due(adv), "fee_due_cents": _fee_due(adv),
        "repaid_cents": adv.get("principal_repaid_cents", 0) + adv.get("fee_repaid_cents", 0),
        "total_cents": adv["principal_cents"] + adv["fee_cents"],
        "ledger": entries, "approval": approval,
        "timeline": await audit.query(subject_type="advance", subject_id=advance_id, limit=100),
    }


async def _mark_repayment_posted(adv: dict, rep_id: str) -> dict:
    for _ in range(4):
        reps = [{**r, "posted": True} if r["id"] == rep_id else r for r in adv.get("repayments", [])]
        updated = await store.update("capital_advances", adv["id"], {"repayments": reps}, expect_version=adv["version"])
        if updated:
            return updated
        adv = await store.get("capital_advances", adv["id"])
    return adv


# --------------------------------------------------------------------------- #
# Protection fund
# --------------------------------------------------------------------------- #
def cover_window_closes(order: dict):
    """When standalone cover stops being on offer for this order: a fixed
    window after it arrived. None when it never arrived (an offer not yet
    accepted, or an order imported when its account was connected)."""
    arrived = store.aware(order.get("arrived_at"))
    return arrived + timedelta(hours=policy().protection_offer_window_hours) if arrived else None



def _cover_reasons(order: dict) -> list[str]:
    """Why this order can't get standalone cover right now (empty = it can)."""
    reasons = []
    hours = policy().protection_offer_window_hours
    if order.get("verification_status") != "verified":
        reasons.append("Only orders verified by the platform's API can be covered."
                       + (f" {order['platform']} has no order API, so its orders can't be verified."
                          if order.get("verification_status") == "unverifiable" else ""))
    if order.get("pricing") != "fixed" or (order.get("currency") or "").upper() != POOL_CURRENCY:
        reasons.append("Only fixed-price USD orders can be covered.")
    if order.get("status") not in ADVANCEABLE_STATUSES:
        reasons.append(f"The order is {order.get('status')}; only active or delivered orders can be covered.")
    closes = cover_window_closes(order)
    if closes is None:
        reasons.append(f"Cover is offered only in the first {hours} hours after a new order arrives; "
                       "this order was imported when its account was connected, or hasn't started yet.")
    elif store.now() > closes:
        reasons.append(f"The {hours}-hour window to protect this order closed at "
                       f"{closes.strftime('%Y-%m-%d %H:%M UTC')}.")
    return reasons


async def protection_quote(user_id: str, order_id: str) -> dict:
    """The three tiers for one order: which are offered, the premium rate inside each tier's fee band (set by the
    order's risk score), the maximum cover and what each covers. Plus why the order can't be covered, if it can't."""
    order = await order_store.get_order(user_id, order_id)
    if order is None:
        raise CapitalError("Order not found.", 404)
    assessment = await underwriting.assess_protection(user_id, order)
    reasons = _cover_reasons(order)
    if (await get_profile(user_id))["kyc"].get("status") != "verified":
        reasons.insert(0, "Complete identity verification first.")
    reasons += assessment["gate"]["reasons"]
    if await store.find("capital_coverages", {"user_id": user_id, "order_id": order_id,
                                              "status": {"$in": ["active", "pending_premium", "payment_returned"]}}, limit=1):
        reasons.append("This order is already covered.")
    return {"order": order, "eligible": not reasons, "reasons": reasons, "score": assessment["score"],
            "factors": assessment["factors"], "high_risk": assessment["high_risk"], "tiers": assessment["tiers"],
            "config_version": assessment["config_version"], "closes_at": cover_window_closes(order)}


async def buy_cover(user_id: str, order_id: str, covered_cents: int | None, accept_terms: bool,
                    tier: str = "full") -> dict:
    if not accept_terms:
        raise CapitalError("Accept the protection terms first.")
    if (await get_profile(user_id))["kyc"].get("status") != "verified":
        raise CapitalError("Complete identity verification first.", 403)
    order = await order_store.get_order(user_id, order_id)
    if order is None:
        raise CapitalError("Order not found.", 404)
    assessment = await underwriting.assess_protection(user_id, order)
    reasons = _cover_reasons(order) + assessment["gate"]["reasons"]
    if await store.find("capital_coverages", {"user_id": user_id, "order_id": order_id,
                                              "status": {"$in": ["active", "pending_premium", "payment_returned"]}}, limit=1):
        reasons.append("This order is already covered.")
    offer = next((t for t in assessment["tiers"] if t["tier"] == tier), None)
    if offer is None:
        reasons.append("Choose the Basic, Full or High-risk tier.")
    elif not offer["available"]:
        reasons.append(offer["reason"])
    if reasons:
        raise CapitalError("This order can't be covered.", 422, reasons)
    limit = offer["max_cover_cents"]
    covered = limit if covered_cents is None else covered_cents
    if not 1_00 <= covered <= limit:
        raise CapitalError(f"Cover between $1.00 and ${limit / 100:,.2f} on the {offer['label']} tier.")
    premium = max(1, bps_of(covered, offer["premium_bps"]))
    now = store.now()
    try:
        cover = await store.insert("capital_coverages", user_id, {
            "order_id": order_id, "kind": "standalone", "advance_id": None, "platform": order["platform"],
            "order_title": order.get("title"), "covered_cents": covered, "premium_cents": premium,
            "tier": tier, "tier_label": offer["label"], "premium_bps": offer["premium_bps"], "perils": offer["perils"],
            "waiting_days": offer["waiting_days"], "config_version": assessment["config_version"],
            "risk": {"score": assessment["score"], "factors": assessment["factors"], "high_risk": assessment["high_risk"]},
            "status": "pending_premium", "starts_at": now, "ends_at": now + timedelta(days=offer["term_days"]),
        })
    except store.Conflict as exc:
        raise CapitalError("This order already has protection.", 409) from exc
    await outbox.enqueue("collection", amount_cents=premium, subject_type="coverage", subject_id=cover["id"],
                         user_id=user_id, destination=await _bank_destination(user_id),
                         idem_key=f"cover:{cover['id']}:premium",
                         memo=f"Protection premium ({offer['label']})")
    # The simulated rail settles at once. A real asynchronous rail leaves cover pending until its signed
    # settlement webhook arrives; neither cover nor the fund is credited merely for requesting collection.
    await outbox.dispatch_due()
    cover = await store.get("capital_coverages", cover["id"])
    await audit.record({"id": user_id, "kind": "user"}, "protection.cover_bought", "coverage", cover["id"],
                       user_id=user_id, detail={"tier": tier, "covered_cents": covered, "premium_cents": premium,
                                                "premium_bps": offer["premium_bps"], "score": assessment["score"],
                                                "config_version": assessment["config_version"]})
    await repo.log_activity(user_id, "Capital", f"Bought {offer['label']} protection on {order['platform']} order (simulated)")
    return cover


async def activate_settled_cover(coverage_id: str) -> None:
    """Reconcile a settled premium idempotently, including after a worker crash."""
    cover = await store.get("capital_coverages", coverage_id)
    if not cover or cover.get("kind") != "standalone" or cover["status"] != "pending_premium":
        return
    op = await outbox.operations.find_one({"idem_key": f"cover:{coverage_id}:premium"})
    if not op or op["status"] != "settled":
        return
    premium = cover["premium_cents"]
    starts = store.aware(op.get("settled_at") or store.now())
    term = store.aware(cover["ends_at"]) - store.aware(cover["starts_at"])
    entry = await ledger.post("protection_premium", [line("protection:cash", premium), line("protection:income", -premium)],
                              memo=f"Settled protection premium for cover {coverage_id}",
                              refs={"user_id": cover["user_id"], "coverage_id": coverage_id},
                              idem=f"cover:{coverage_id}:premium")
    await _update("capital_coverages", cover, {"status": "active", "premium_seq": entry["seq"],
                                             "starts_at": starts, "ends_at": starts + term})


async def suspend_returned_cover(coverage_id: str) -> None:
    """Stop new claims after a collection return; accounting reversal needs an approved policy."""
    cover = await store.get("capital_coverages", coverage_id)
    if not cover or cover.get("payment_returned_at"):
        return
    op = await outbox.operations.find_one({"idem_key": f"cover:{coverage_id}:premium"})
    if not op or op["status"] != "returned":
        return
    fields = {"payment_returned_at": op.get("returned_at") or store.now()}
    if cover["status"] in ("active", "pending_premium"):
        fields["status"] = "payment_returned"
    try:
        await _update("capital_coverages", cover, fields)
    except CapitalError:
        return  # the scheduled reconciliation will retry a lost compare-and-set race
    await audit.record(SYSTEM, "protection.premium_returned", "coverage", coverage_id,
                       user_id=cover["user_id"], detail={"provider_operation": op["id"]})


async def cover_offers(user_id: str) -> list[dict]:
    """New orders still inside their protection window that the freelancer
    hasn't covered or dismissed, most urgent first. Orders that can't be
    covered are included with the reasons, so the prompt can explain them;
    orders still awaiting API verification wait until the check finishes."""
    p = policy()
    since = store.now() - timedelta(hours=p.protection_offer_window_hours)
    orders = [o for o in await order_store.orders_arrived_since(user_id, since)
              if o.get("status") in ADVANCEABLE_STATUSES and o.get("verification_status") != "pending"
              and not o.get("dismissed")]
    if not orders:
        return []
    ids = [o["id"] for o in orders]
    covered = {c["order_id"] for c in await store.find(
        "capital_coverages", {"user_id": user_id, "order_id": {"$in": ids}, "status": "active"})}
    dismissed = {d["order_id"] for d in await store.find(
        "capital_cover_offers", {"user_id": user_id, "order_id": {"$in": ids}})}
    kyc = (await get_profile(user_id))["kyc"].get("status")
    ctx = await underwriting.protection_context(user_id)
    rows = []
    for order in orders:
        if order["id"] in covered or order["id"] in dismissed:
            continue
        reasons = _cover_reasons(order)
        assessment = await underwriting.assess_protection(user_id, order, ctx)
        # The prompt leads with the fullest tier on offer for this order (Full, or High-risk for a high-risk order).
        best = next(t for t in assessment["tiers"] if t["tier"] == ("high_risk" if assessment["high_risk"] else "full"))
        max_cover = best["max_cover_cents"] if not reasons else 0
        rows.append({
            "order": order, "closes_at": cover_window_closes(order), "eligible": not reasons,
            # Identity is the freelancer's to fix, not the order's, so it is
            # reported separately and the prompt can link to verification.
            "identity_verified": kyc == "verified", "reasons": reasons,
            "max_cover_cents": max_cover, "premium_cents": bps_of(max_cover, best["premium_bps"]) if max_cover else 0,
            "premium_bps": best["premium_bps"], "term_days": best["term_days"], "tier": best["tier"],
            "tier_label": best["label"], "tiers": assessment["tiers"] if not reasons else [],
        })
    rows.sort(key=lambda r: r["closes_at"])
    return rows


async def dismiss_cover_offer(user_id: str, order_id: str) -> None:
    """Stop prompting about this order. Cover can still be bought from the
    capital page until the window closes."""
    if await order_store.get_order(user_id, order_id) is None:
        raise CapitalError("Order not found.", 404)
    if not await store.find("capital_cover_offers", {"user_id": user_id, "order_id": order_id}, limit=1):
        try:
            await store.insert("capital_cover_offers", user_id, {"order_id": order_id, "dismissed_at": store.now()})
        except store.Conflict:
            pass  # dismissed twice at once (two tabs)


async def _loss_event(cover: dict) -> tuple[str, dict | None]:
    """('eligible', event) | ('waiting', None) | ('none', None), from what the
    platform API reported after cover started."""
    events = await order_store.list_events(cover["user_id"], order_id=cover["order_id"], event_type="status_changed",
                                           limit=500)
    # A tier covers only its perils (Basic: cancellation; Full and High-risk: cancellation or refund), and only losses
    # after its waiting period. Cover sold before tiers existed covers every loss status from the start.
    perils = set(cover.get("perils") or LOSS_STATUSES)
    starts = store.aware(cover["starts_at"]) + timedelta(days=cover.get("waiting_days") or 0)
    for event in sorted(events, key=lambda e: e["created_at"]):
        data = event.get("data") or {}
        if (data.get("to") in perils and data.get("source") in TRUSTED_STATUS_SOURCES
                and store.aware(event["created_at"]) >= starts):
            return "eligible", event
    order = await order_store.get_order(cover["user_id"], cover["order_id"])
    if order and order.get("status") in PENDING_LOSS_STATUSES and order.get("status_source") in TRUSTED_STATUS_SOURCES:
        return "waiting", None
    return "none", None


async def _claim_amount(cover: dict) -> int:
    if cover["kind"] == "advance":
        adv = await store.get("capital_advances", cover["advance_id"])
        return _principal_due(adv) if adv else 0
    return cover["covered_cents"]


async def open_claim(user_id: str, coverage_id: str, *, by_system: bool = False) -> dict:
    cover = await store.get("capital_coverages", coverage_id, user_id=user_id)
    if cover is None:
        raise CapitalError("Cover not found.", 404)
    if cover["status"] != "active":
        raise CapitalError(f"This cover is {cover['status']}.", 409)
    outcome, event = await _loss_event(cover)
    order = await order_store.get_order(user_id, cover["order_id"])
    if order is None or order.get("verification_status") != "verified":
        outcome = "none"
    amount = await _claim_amount(cover) if outcome == "eligible" else 0
    if outcome == "eligible" and amount <= 0:
        outcome, reason = "none", "Nothing is outstanding on the covered early payment."
    else:
        covered_losses = " or ".join(sorted({"cancelled": "a cancellation", "refunded": "a refund"}[p]
                                            for p in (cover.get("perils") or LOSS_STATUSES)))
        waiting = cover.get("waiting_days") or 0
        reason = {
            "eligible": f"{cover['platform']} reports the order as {(event or {}).get('data', {}).get('to')}.",
            "waiting": f"{cover['platform']} reports a dispute; the claim waits for its outcome.",
            "none": f"The platform hasn't reported {covered_losses} on this order since cover started"
                    + (f" (after the {waiting}-day waiting period)" if waiting else "") + ".",
        }[outcome]
    status = {"eligible": "eligible", "waiting": "waiting", "none": "ineligible"}[outcome]
    try:
        claim = await store.insert("capital_claims", user_id, {
            "coverage_id": coverage_id, "order_id": cover["order_id"], "platform": cover["platform"],
            "order_title": cover.get("order_title"), "kind": cover["kind"], "status": status,
            "live": status in ("eligible", "waiting"), "reason": reason, "amount_cents": amount, "paid_cents": 0,
            "loss_event": {"to": event["data"].get("to"), "at": event["created_at"], "source": event["data"].get("source")}
            if event else None,
            "opened_by": "system" if by_system else "user",
        })
    except store.Conflict:
        raise CapitalError("This cover already has an open claim.", 409)
    await audit.record(SYSTEM if by_system else {"id": user_id, "kind": "user"}, "protection.claim_opened", "claim",
                       claim["id"], user_id=user_id, detail={"status": status, "amount_cents": amount,
                                                             "tier": cover.get("tier"), "reason": reason})
    if status == "eligible":
        claim = await _request_claim_approval(claim, cover)
        await _notify_operators("Protection claim to review",
                                f"{cover['platform']} order {cover.get('order_title') or ''}: ${amount / 100:,.2f}")
        await repo.notify(user_id, "Protection claim opened",
                          f"{reason} A reviewer will look at it; payouts depend on the fund's balance.", "info")
    return claim


async def _claim_flags(claim: dict, cover: dict) -> None:
    started = store.aware(cover["starts_at"])
    if store.now() - started < timedelta(days=EARLY_CLAIM_DAYS):
        await risk.raise_flag("protection.early_claim", user_id=claim["user_id"], subject_type="claim",
                              subject_id=claim["id"], detail={"days_after_cover": (store.now() - started).days})
    since = store.now() - timedelta(days=REPEAT_CLAIMS_WINDOW_DAYS)
    recent = [c for c in await store.find("capital_claims", {"user_id": claim["user_id"]}, limit=200)
              if c["status"] not in ("ineligible", "denied") and store.aware(c["created_at"]) >= since]
    if len(recent) >= REPEAT_CLAIMS_LIMIT:
        await risk.raise_flag("protection.repeat_claims", user_id=claim["user_id"], subject_type="user",
                              subject_id=claim["user_id"], detail={"claims_in_window": len(recent)})


async def _request_claim_approval(claim: dict, cover: dict) -> dict:
    """Every payable claim goes to the approval queue: one approver, or two over the configured threshold or when
    the claimant has a critical flag."""
    from ..compliance import finance_config
    existing = await approvals.live_for("claim_payout", claim["id"])
    if existing:
        return claim
    await _claim_flags(claim, cover)
    flags = await risk.open_flags(claim["user_id"])
    limits = (await finance_config.current())["config"]["approvals"]
    critical = any(f["severity"] == "critical" for f in flags)
    required = 2 if claim["amount_cents"] > limits["claim_dual_over_cents"] or critical else 1
    try:
        approval = await approvals.request(
            "claim_payout", subject_type="claim", subject_id=claim["id"], subject_user_id=claim["user_id"],
            summary=f"Protection claim ${claim['amount_cents'] / 100:,.2f} on {claim['platform']} order "
                    f"{claim.get('order_title') or ''}".strip(),
            amount_cents=claim["amount_cents"], required=required, requested_by=SYSTEM,
            risk={"flags": risk.flag_summary(flags), "tier": cover.get("tier"), "kind": cover["kind"]},
            context={"reason": claim["reason"], "loss_event": claim.get("loss_event"), "covered_cents":
                     cover["covered_cents"], "premium_cents": cover.get("premium_cents"),
                     "cover_started": cover["starts_at"]},
            ttl_hours=CLAIM_APPROVAL_TTL_HOURS)
    except approvals.ApprovalError:
        return claim
    return await _update("capital_claims", claim, {"approval_id": approval["id"]})


async def _approve_claim(approval: dict, actor: dict) -> None:
    if await outbox.has_returned_premium():
        raise approvals.ExecutionRefused("Protection payouts are paused while a returned premium awaits accounting review.")
    claim = await store.get("capital_claims", approval["subject"]["id"])
    if claim is None:
        raise approvals.ExecutionRefused("The claim no longer exists.")
    if claim["status"] == "paid":
        return
    if claim["status"] == "paying":
        await _pay_claim(claim)
        return
    if claim["status"] != "eligible":
        raise approvals.ExecutionRefused(f"The claim is {claim['status']}.")
    cover = await store.get("capital_coverages", claim["coverage_id"])
    if cover["status"] != "active":
        raise approvals.ExecutionRefused(f"The cover is {cover['status']}.")
    outcome, _ = await _loss_event(cover)
    if outcome != "eligible":
        await _update("capital_claims", claim, {"status": "ineligible", "live": False,
                                                "reason": "The platform no longer reports an eligible loss."})
        raise approvals.ExecutionRefused("The platform no longer reports an eligible loss on this order.")
    fund = ledger.usd(await ledger.balances(), "protection:cash")
    amount = min(claim["amount_cents"], await _claim_amount(cover))
    payout = max(0, min(amount, fund))
    approvers = [d["by"]["email"] for d in approval.get("decisions") or [] if d["decision"] == "approve"]
    note = " ".join(d["note"] for d in approval.get("decisions") or [] if d["note"])[:300]
    claim = await _update("capital_claims", claim, {
        "status": "paying", "payout_cents": payout, "shortfall_cents": amount - payout, "review_note": note,
        "reviewed_by": ", ".join(approvers), "reviewed_at": store.now()})
    claim = await _pay_claim(claim)
    message = (f"${payout / 100:,.2f} paid" + (f"; ${(amount - payout) / 100:,.2f} couldn't be paid because the fund "
                                               "balance was too low" if amount > payout else "") + " (simulated).")
    await repo.notify(claim["user_id"], "Protection claim paid", message, "success")
    await repo.log_activity(actor["id"], "Capital", f"Approved claim {claim['id']}: {message}")


async def _reject_claim(approval: dict, actor: dict) -> None:
    claim = await store.get("capital_claims", approval["subject"]["id"])
    if claim is None or claim["status"] not in ("eligible", "waiting"):
        return
    note = next((d["note"] for d in reversed(approval.get("decisions") or []) if d["decision"] == "reject"), "")
    await _update("capital_claims", claim, {"status": "denied", "live": False, "review_note": note,
                                            "reviewed_by": actor.get("email"), "reviewed_at": store.now()})
    await repo.notify(claim["user_id"], "Protection claim not approved",
                      (note or "Contact support for details.") + " You can appeal from Protection within 30 days.",
                      "warning")


async def _renew_claim_approval(approval: dict) -> None:
    """A claim's approval ran out unreviewed: put it back in the queue rather than let the claim stall."""
    claim = await store.get("capital_claims", approval["subject"]["id"])
    if claim and claim["status"] == "eligible":
        cover = await store.get("capital_coverages", claim["coverage_id"])
        await _request_claim_approval(claim, cover)


approvals.register("claim_payout", approvals.Handler(permission="compliance.approve", on_approved=_approve_claim,
                                                     on_rejected=_reject_claim, on_expired=_renew_claim_approval))


async def _pay_claim(claim: dict) -> dict:
    """Post the payout recorded on a claim in `paying` and finish it."""
    if await outbox.has_returned_premium():
        raise approvals.ExecutionRefused("Protection payouts are paused while a returned premium awaits accounting review.")
    cover = await store.get("capital_coverages", claim["coverage_id"])
    pay = claim["payout_cents"]
    lines = [line("protection:payouts", pay), line("protection:cash", -pay)]
    adv = await store.get("capital_advances", cover["advance_id"]) if cover["kind"] == "advance" else None
    if adv is not None:
        # The fund repays the pool on the freelancer's behalf.
        recovered = min(pay, adv.get("written_off_cents", 0))
        lines += [line("pool:cash", pay)]
        if pay - recovered:
            lines += [line("pool:advances", -(pay - recovered))]
        if recovered:
            lines += [line("pool:losses", -recovered)]
    if pay:
        entry = await ledger.post("protection_payout", lines, memo=f"Protection payout on claim {claim['id']}",
                                  refs={"user_id": claim["user_id"], "claim_id": claim["id"]},
                                  idem=f"claim:{claim['id']}:payout", check=ledger.require_non_negative("protection:cash"))
        if adv is None:
            # Standalone cover pays the freelancer; cover on an early payment repays the pool (no money leaves).
            await outbox.enqueue("payout", amount_cents=pay, subject_type="claim", subject_id=claim["id"],
                                 user_id=claim["user_id"], destination=await _bank_destination(claim["user_id"]),
                                 idem_key=f"claim:{claim['id']}:payout", ledger_seq=entry["seq"],
                                 memo="Protection claim payout")
        await audit.record(SYSTEM, "protection.claim_paid", "claim", claim["id"], user_id=claim["user_id"],
                           detail={"payout_cents": pay, "ledger_seq": entry["seq"], "to": "pool" if adv else "member"})
    if adv is not None and adv.get("covered_by_claim") != claim["id"]:
        covered = adv.get("principal_covered_cents", 0) + pay
        recovered = min(pay, adv.get("written_off_cents", 0))
        fields = {"principal_covered_cents": covered, "covered_by_claim": claim["id"],
                  "written_off_cents": adv.get("written_off_cents", 0) - recovered}
        if adv["principal_cents"] - adv.get("principal_repaid_cents", 0) - covered <= 0:
            fields.update(status="covered", open=False, closed_at=store.now(), fee_waived_cents=_fee_due(adv))
        await _update("capital_advances", adv, fields)
    await _update("capital_coverages", cover, {"status": "paid" if pay >= claim["amount_cents"] else "claimed"})
    return await _update("capital_claims", claim, {"status": "paid", "live": False, "paid_cents": pay,
                                                   "paid_at": store.now()})


async def review_claim(reviewer: dict, claim_id: str, approve: bool, note: str, *, account: dict | None = None) -> dict:
    """Decide a claim. Payable claims are decided through their approval (separation of duties, two approvers over
    the threshold); a claim still waiting on a platform dispute can only be denied here."""
    from ..compliance.permissions import actor_of
    claim = await store.get("capital_claims", claim_id)
    if claim is None:
        raise CapitalError("Claim not found.", 404)
    if claim["user_id"] == reviewer["id"]:
        raise CapitalError("You can't decide your own claim.", 403)
    if claim["status"] == "paying":
        return await _pay_claim(claim)
    if claim["status"] not in ("eligible", "waiting"):
        raise CapitalError(f"This claim is {claim['status']}.", 409)
    note = note.strip()[:300]
    actor = actor_of({**reviewer, "permissions": ["compliance.approve"]})
    if claim["status"] == "waiting":
        if approve:
            cover = await store.get("capital_coverages", claim["coverage_id"])
            outcome, _ = await _loss_event(cover)
            if outcome != "eligible":
                raise CapitalError("The platform no longer reports an eligible loss on this order.", 409)
            claim = await _update("capital_claims", claim, {"status": "eligible"})
            claim = await _request_claim_approval(claim, cover)
        else:
            note = note or "Not approved by the reviewer."
            claim = await _update("capital_claims", claim, {"status": "denied", "live": False, "review_note": note,
                                                            "reviewed_by": reviewer.get("email"),
                                                            "reviewed_at": store.now()})
            await audit.record(actor, "protection.claim_denied", "claim", claim_id, user_id=claim["user_id"],
                               detail={"note": note})
            await repo.notify(claim["user_id"], "Protection claim not approved",
                              note + " You can appeal from Protection within 30 days.", "warning")
            return claim
    pending = await approvals.live_for("claim_payout", claim_id)
    if pending is None:
        pending = await approvals.get((await _request_claim_approval(
            claim, await store.get("capital_coverages", claim["coverage_id"]))).get("approval_id") or "")
    if pending is None:
        raise CapitalError("This claim has no open approval.", 409)
    if not approve and not note:
        note = "Not approved by the reviewer."
    try:
        await approvals.decide(actor, reviewer, account, pending["id"], approve=approve, note=note)
    except approvals.ApprovalError as exc:
        raise CapitalError(str(exc), exc.status)
    return await store.get("capital_claims", claim_id)


# --------------------------------------------------------------------------- #
# Scheduled jobs and reconciliation
# --------------------------------------------------------------------------- #
async def reconcile() -> dict:
    """Finish money-moving steps interrupted between their two writes."""
    fixed = 0
    for adv in await store.find("capital_advances", {"status": "disbursing"}):
        try:
            await _disburse(adv)
            fixed += 1
        except CapitalError:
            fixed += 1  # cancelled with a reason
    for adv in await store.find("capital_advances", {"open": True}) + await store.find(
            "capital_advances", {"status": {"$in": ["repaid"]}}):
        for rep in adv.get("repayments", []):
            if not rep.get("posted"):
                try:
                    await _post_repayment(adv, rep)
                except LedgerRejected:
                    adv = await _revert_repayment(adv, rep["id"]) or adv  # the wallet no longer covers it
                    fixed += 1
                    continue
                adv = await _mark_repayment_posted(adv, rep["id"])
                if adv["status"] == "repaid":
                    await _repaid(adv)
                fixed += 1
    for claim in await store.find("capital_claims", {"status": "paying"}):
        if await outbox.has_returned_premium():
            break
        await _pay_claim(claim)
        fixed += 1
    return {"reconciled": fixed}


async def run_jobs() -> dict:
    """Expire quotes, age advances (overdue, default), open claims on
    platform-reported losses, expire cover. Safe to run any time."""
    now = store.now()
    counts = {"quotesExpired": 0, "overdue": 0, "defaulted": 0, "claimsOpened": 0, "coversExpired": 0}
    counts.update(await reconcile())
    from .banking import resume_pending_transfers          # banking imports this module
    counts["bankTransfersResumed"] = await resume_pending_transfers()
    for adv in await store.find("capital_advances", {"status": "quoted", "quote_expires_at": {"$lte": now}}):
        await _update("capital_advances", adv, {"status": "expired"})
        counts["quotesExpired"] += 1

    # Open claims wherever the platform reported a loss on covered work.
    for cover in await store.find("capital_coverages", {"status": "active"}, limit=5000):
        outcome, _ = await _loss_event(cover)
        if outcome == "eligible" and not await store.find("capital_claims", {"coverage_id": cover["id"], "live": True}, limit=1):
            try:
                await open_claim(cover["user_id"], cover["id"], by_system=True)
                counts["claimsOpened"] += 1
            except CapitalError:
                pass
        elif cover["kind"] == "standalone" and cover.get("ends_at") and store.aware(cover["ends_at"]) <= now:
            await _update("capital_coverages", cover, {"status": "expired"})
            counts["coversExpired"] += 1

    for adv in await store.find("capital_advances", {"status": {"$in": ["active", "overdue"]}}, limit=5000):
        due = store.aware(adv.get("due_at"))
        if due is None or due > now:
            continue
        if adv["status"] == "active":
            adv = await _update("capital_advances", adv, {"status": "overdue"})
            counts["overdue"] += 1
            await repo.notify(adv["user_id"], "Early payment overdue",
                              f"Repay ${(_principal_due(adv) + _fee_due(adv)) / 100:,.2f} within "
                              f"{adv['grace_days']} days to avoid default.", "warning")
            await risk.raise_flag("advance.overdue", user_id=adv["user_id"], subject_type="advance",
                                  subject_id=adv["id"], detail={"due_cents": _principal_due(adv) + _fee_due(adv)})
        if now >= due + timedelta(days=adv["grace_days"]):
            # A live claim means protection may settle it; don't write it off yet.
            if adv.get("coverage_id") and await store.find("capital_claims", {"coverage_id": adv["coverage_id"],
                                                                              "live": True}, limit=1):
                continue
            loss = _principal_due(adv)
            if loss > 0:
                await ledger.post("advance_written_off", [line("pool:losses", loss), line("pool:advances", -loss)],
                                  memo=f"Write-off of early payment {adv['id']}",
                                  refs={"user_id": adv["user_id"], "advance_id": adv["id"]},
                                  idem=f"advance:{adv['id']}:writeoff")
            await _update("capital_advances", adv, {"status": "defaulted", "written_off_cents": loss,
                                                    "defaulted_at": now})
            counts["defaulted"] += 1
            await repo.notify(adv["user_id"], "Early payment in default",
                              "You can still repay it; new early payments are paused until you do.", "warning")
            await risk.raise_flag("advance.default", user_id=adv["user_id"], subject_type="advance",
                                  subject_id=adv["id"], detail={"written_off_cents": loss})
            await audit.record(SYSTEM, "advance.defaulted", "advance", adv["id"], user_id=adv["user_id"],
                               detail={"written_off_cents": loss})
    # Marketplace raises and repayment agreements share this ledger and schedule.
    from . import crypto_pools, disputes, market
    from ..verification import service as verification
    counts.update(await market.run_jobs())
    counts.update(await crypto_pools.run_jobs())
    # Compliance: expire or finish approvals, expire verifications, platform disputes, provider operations.
    counts.update(await approvals.run_jobs())
    counts.update(await verification.run_jobs())
    counts.update(await disputes.run_jobs())
    counts["providerOperations"] = await outbox.dispatch_due()
    # Protection & Benefits Center: insurance polling, grants, savings sweeps, sponsored premiums, liquidity repair.
    from ..protection import jobs as protection_jobs
    counts["protection"] = await protection_jobs.run()
    return counts
