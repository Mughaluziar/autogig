"""Crypto liquidity for future freelancer funding: the facility that lends crypto-pool capital to the Safety Net advance
book. SIMULATED: no USDC moves, no chain is contacted, and live transfers are refused until custody and lending partner
agreements and regulatory approvals are final (settings.liquidity_live_transfers, refused in production).

Two ledgers, kept apart
  crypto pool side   cpool:<slug>:cash -> cpool:<slug>:deployed, recorded as a pool allocation to the program
                     "safety_net_lending" (capital/crypto_pools.py). Pool holders carry the risk, and NAV still counts it.
  bridge side        bridge:cash (debit) against bridge:facility (credit: what the advance book owes the pool). Offers
                     reserve bridge:cash -> bridge:reserved; disbursement moves it to bridge:receivable (credit/service.py).
Neither side touches premiums, assistance, savings (the protection ledger) or Project Credit (credit:*).

Limits, all checked before a request and again at execution (state can change while an approval waits)
  max_nav_bps        the facility may hold at most this share of the pool's NAV
  cap_cents          absolute ceiling on what the facility has drawn
  pool_reserve_bps   the pool keeps liquid USDC of at least this share of its NAV after a draw
  member_cap_bps     one member's advance is at most this share of drawn capital (concentration limit)
  bridge reserve     the advance book keeps free cash of 10% of the money out (credit BOOKS["income_bridge"].reserve_bps)

Every draw is a compliance approval (two approvers from DUAL_FROM_CENTS); returns are recorded by benefits operations
and audited. Integrity: what the bridge book owes (-bridge:facility) equals the principal of the facility's open
allocations, and equals the pool's deployed allocations to the program.
"""
import logging

from .. import records
from ..capital import crypto_pools, ledger
from ..capital.ledger import LedgerRejected, line
from ..compliance import approvals, audit, risk
from ..compliance.permissions import SYSTEM
from ..config import get_settings
from ..credit import service as credit
from . import store

log = logging.getLogger("autopilot.protection.liquidity")

PROGRAM = "safety_net_lending"
DEFAULT_POOL = "early_pay_usdc"
CASH, FACILITY = "bridge:cash", "bridge:facility"
BOOK = credit.BOOKS["income_bridge"]
BPS = 10_000
DUAL_FROM_CENTS = 25_000_00
MIN_DRAW_CENTS = 1_000_00
DEFAULT_LIMITS = {"max_nav_bps": 2_500, "cap_cents": 250_000_00, "pool_reserve_bps": 2_000, "member_cap_bps": 500}
ALLOCATION_STATUSES = ("pending_approval", "deploying", "deployed", "returning", "returned", "rejected", "failed")


class LiquidityError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _usd(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def assert_simulated() -> None:
    if get_settings().liquidity_live_transfers:
        raise LiquidityError("Live liquidity transfers are switched on, but no live custody adapter exists. Turn "
                             "LIQUIDITY_LIVE_TRANSFERS off: real transfers wait for partner agreements and regulatory approval.", 503)


async def facility(pool: str = DEFAULT_POOL) -> dict:
    row = await store.facilities.find_one({"pool": pool, "program": PROGRAM})
    if row:
        return row
    try:
        return await store.facilities.insert({"pool": pool, "program": PROGRAM, "status": "active", "limits": dict(DEFAULT_LIMITS),
                                              "settlement": "simulated"})
    except records.Conflict:
        return await store.facilities.find_one({"pool": pool, "program": PROGRAM})


def drawn_cents(bal: dict) -> int:
    return -ledger.usd(bal, FACILITY)


async def member_cap_cents() -> int:
    """The most one member may be offered: a share of capital actually drawn. No facility capital means no advances."""
    fac = await facility()
    if fac["status"] != "active":
        return 0
    return drawn_cents(await ledger.balances()) * fac["limits"]["member_cap_bps"] // BPS


def check_limits(fac: dict, bal: dict, amount: int) -> list[str]:
    """Breaches a draw of `amount` would cause (empty = within every limit)."""
    lim, slug = fac["limits"], fac["pool"]
    nav = crypto_pools.nav_cents(bal, slug)
    liquid = crypto_pools.liquid_cents(bal, slug)
    after = drawn_cents(bal) + amount
    problems = []
    if fac["status"] != "active":
        problems.append("The facility is paused.")
    if nav <= 0 or after * BPS > nav * lim["max_nav_bps"]:
        problems.append(f"The facility would hold more than {lim['max_nav_bps'] / 100:g}% of the pool's NAV ({_usd(nav)}).")
    if after > lim["cap_cents"]:
        problems.append(f"The facility would pass its {_usd(lim['cap_cents'])} ceiling.")
    if (liquid - amount) * BPS < nav * lim["pool_reserve_bps"]:
        problems.append(f"The pool must keep at least {lim['pool_reserve_bps'] / 100:g}% of NAV liquid after the draw.")
    return problems


async def request_draw(actor: dict, amount_cents: int, note: str = "", pool: str = DEFAULT_POOL) -> dict:
    assert_simulated()
    if amount_cents < MIN_DRAW_CENTS:
        raise LiquidityError(f"Draw at least {_usd(MIN_DRAW_CENTS)}.", 422)
    fac = await facility(pool)
    problems = check_limits(fac, await ledger.balances(), amount_cents)
    if problems:
        raise LiquidityError(" ".join(problems), 409)
    rec = await store.allocations.insert({
        "facility_id": fac["id"], "pool": pool, "program": PROGRAM, "principal_cents": amount_cents,
        "status": "pending_approval", "note": " ".join((note or "").split())[:200], "settlement": "simulated",
        "requested_by": {"id": actor["id"], "email": actor.get("email", "")}})
    try:
        approval = await approvals.request(
            "liquidity_allocation", subject_type="liquidity_allocation", subject_id=rec["id"], subject_user_id=None,
            summary=f"Draw {_usd(amount_cents)} from {pool} into the Safety Net advance facility", amount_cents=amount_cents,
            required=2 if amount_cents >= DUAL_FROM_CENTS else 1, requested_by={**actor, "kind": "staff"},
            context={"limits": fac["limits"], "pool": pool}, ttl_hours=72)
    except approvals.ApprovalError as exc:
        await store.allocations.update(rec["id"], {"status": "failed", "reason": str(exc)}, expect_version=rec["version"])
        raise LiquidityError(str(exc), 409)
    rec = await store.allocations.update(rec["id"], {"approval_id": approval["id"]}, expect_version=rec["version"]) or rec
    await audit.record(actor, "liquidity.draw_requested", "liquidity_allocation", rec["id"],
                       detail={"amount_cents": amount_cents, "pool": pool})
    return rec


async def _move(rec: dict, fields: dict, expect: tuple[str, ...]) -> dict | None:
    current = await store.allocations.get(rec["id"])
    if not current or current["status"] not in expect:
        return None
    return await store.allocations.update(rec["id"], fields, expect_version=current["version"])


async def _deployed(rec: dict) -> tuple[dict, dict] | None:
    """The pool allocation that carried this draw, and its ledger entry, if the money has moved."""
    tag = f"liquidity:{rec['id']}"
    for row in await crypto_pools.allocations.find({"pool": rec["pool"], "program": PROGRAM}, limit=1000):
        if (row.get("note") or "").startswith(tag):
            entry = await ledger.find_by_idem(f"cpool:allocation:{row['id']}:deployed")
            if entry:
                return row, entry
    return None


async def _finish_draw(rec: dict, actor: dict) -> dict:
    """Idempotent. The pool's cash and the advance book move in one ledger entry, and the limits are checked inside that
    write: two draws approved together can't both pass them, and one draw can't be taken twice (approval and repair job)."""
    fac = await facility(rec["pool"])
    amount = rec["principal_cents"]
    mine = f"bridge:draw:{rec['id']}"

    def within_limits(after: dict) -> None:
        if ledger.usd(after, mine) > amount:
            raise LedgerRejected("This draw has already been taken from the pool.")
        problems = check_limits(fac, after, 0)
        if problems:
            raise LedgerRejected(" ".join(problems))

    found = await _deployed(rec)
    if found is None:
        try:
            await crypto_pools.deploy(actor, rec["pool"], amount, PROGRAM, f"liquidity:{rec['id']} Safety Net facility draw",
                                      extra_lines=[line(CASH, amount), line(FACILITY, -amount),
                                                   line(mine, amount), line("bridge:draw_offset", -amount)],
                                      check_after=within_limits)
        except Exception as exc:
            if await _deployed(rec) is None:
                await _move(rec, {"status": "failed", "reason": str(exc)[:300]}, ("deploying",))
                raise approvals.ExecutionRefused(f"The pool couldn't deploy the capital: {exc}")
        found = await _deployed(rec)
    pool_alloc, entry = found
    done = await _move(rec, {"status": "deployed", "pool_allocation_id": pool_alloc["id"], "draw_seq": entry["seq"],
                             "deployed_at": records.now()}, ("deploying",))
    if done:
        await audit.record(actor, "liquidity.drawn", "liquidity_allocation", rec["id"], detail={"amount_cents": amount})
    return done or await store.allocations.get(rec["id"])


async def _approve(approval: dict, actor: dict) -> None:
    assert_simulated()
    rec = await store.allocations.get(approval["subject"]["id"])
    if rec is None:
        raise approvals.ExecutionRefused("The allocation no longer exists.")
    if rec["status"] == "deployed":
        return
    if rec["status"] == "pending_approval":
        fac = await facility(rec["pool"])
        problems = check_limits(fac, await ledger.balances(), rec["principal_cents"])
        if problems:
            await _move(rec, {"status": "failed", "reason": " ".join(problems)[:300]}, ("pending_approval",))
            raise approvals.ExecutionRefused(" ".join(problems))
        rec = await _move(rec, {"status": "deploying"}, ("pending_approval",)) or await store.allocations.get(rec["id"])
    if rec["status"] != "deploying":
        raise approvals.ExecutionRefused(f"The allocation is {rec['status']}.")
    await _finish_draw(rec, actor)


async def _reject(approval: dict, actor: dict) -> None:
    rec = await store.allocations.get(approval["subject"]["id"])
    if rec:
        await _move(rec, {"status": "rejected"}, ("pending_approval",))


async def _expire(approval: dict) -> None:
    rec = await store.allocations.get(approval["subject"]["id"])
    if rec:
        await _move(rec, {"status": "rejected", "reason": "The approval expired."}, ("pending_approval",))


approvals.register("liquidity_allocation", approvals.Handler(permission="compliance.approve", on_approved=_approve,
                                                             on_rejected=_reject, on_expired=_expire))


async def return_capital(actor: dict, allocation_id: str, returned_cents: int, note: str = "") -> dict:
    """Give capital back to the pool. Less than the principal passes that loss to the pool's holders; more passes on part of
    the advance book's fee income. The advance book must keep its loss reserve afterwards."""
    assert_simulated()
    rec = await store.allocations.get(allocation_id)
    if rec is None:
        raise LiquidityError("Allocation not found.", 404)
    if rec["status"] not in ("deployed", "returning"):
        raise LiquidityError(f"This allocation is {rec['status']}.", 409)
    principal = rec["principal_cents"]
    if rec["status"] == "deployed":
        if not 0 <= returned_cents <= principal * crypto_pools.MAX_RETURN_MULTIPLE:
            raise LiquidityError(f"Return between {_usd(0)} and {_usd(principal * crypto_pools.MAX_RETURN_MULTIPLE)}.", 422)
        rec = await _move(rec, {"status": "returning", "returned_cents": returned_cents,
                                "return_note": " ".join((note or "").split())[:200]}, ("deployed",))
        if rec is None:
            raise LiquidityError("This allocation changed meanwhile.", 409)
    returned = rec["returned_cents"]
    diff = returned - principal
    lines = [line(FACILITY, principal), line(CASH, -returned)]
    if diff:
        lines.append(line(BOOK.income if diff > 0 else BOOK.losses, diff))

    def keep_reserve(after: dict) -> None:
        if ledger.usd(after, CASH) < 0:
            raise LedgerRejected("The advance book doesn't have that much free cash.")
        out = ledger.usd(after, BOOK.receivable) + ledger.usd(after, BOOK.reserved)
        if ledger.usd(after, CASH) * BPS < out * BOOK.reserve_bps:
            raise LedgerRejected("Returning this much would take the advance book below its loss reserve.")

    try:
        await ledger.post("bridge_facility_return", lines, memo=f"Safety Net facility returned {_usd(returned)} to {rec['pool']}",
                          refs={"allocation_id": rec["id"]}, idem=f"bridge:facility:return:{rec['id']}", check=keep_reserve)
    except LedgerRejected as exc:
        await _move(rec, {"status": "deployed", "returned_cents": None}, ("returning",))
        raise LiquidityError(str(exc), 409)
    pool_alloc = await crypto_pools.allocations.get(rec["pool_allocation_id"])
    if pool_alloc and pool_alloc["status"] == "deployed":
        await crypto_pools.settle(actor, pool_alloc["id"], returned, f"liquidity:{rec['id']} returned")
    done = await _move(rec, {"status": "returned", "returned_at": records.now()}, ("returning",))
    await audit.record(actor, "liquidity.returned", "liquidity_allocation", rec["id"],
                       detail={"principal_cents": principal, "returned_cents": returned})
    return done or await store.allocations.get(rec["id"])


async def set_status(actor: dict, status: str, pool: str = DEFAULT_POOL) -> dict:
    if status not in ("active", "paused"):
        raise LiquidityError("A facility is active or paused.", 422)
    fac = await facility(pool)
    out = await store.facilities.update(fac["id"], {"status": status}, expect_version=fac["version"])
    if out is None:
        raise LiquidityError("The facility changed meanwhile.", 409)
    await audit.record(actor, f"liquidity.{status}", "liquidity_facility", fac["id"], detail={"pool": pool})
    return out


async def set_limits(actor: dict, limits: dict, pool: str = DEFAULT_POOL) -> dict:
    fac = await facility(pool)
    new = dict(fac["limits"])
    bounds = {"max_nav_bps": (0, 5_000), "cap_cents": (0, 1_000_000_00), "pool_reserve_bps": (1_000, 9_000),
              "member_cap_bps": (0, 1_000)}
    for key, value in limits.items():
        if key not in bounds or not isinstance(value, int) or not bounds[key][0] <= value <= bounds[key][1]:
            raise LiquidityError(f"{key} must be a whole number within {bounds.get(key)}.", 422)
        new[key] = value
    out = await store.facilities.update(fac["id"], {"limits": new}, expect_version=fac["version"])
    if out is None:
        raise LiquidityError("The facility changed meanwhile.", 409)
    await audit.record(actor, "liquidity.limits_changed", "liquidity_facility", fac["id"], detail={"before": fac["limits"], "after": new})
    return out


# -------------------------------------------------------------------------------------------------------- monitoring
async def book() -> dict:
    """The Safety Net advance book, and whether its records agree with the ledger."""
    from ..capital import store as capital_store
    bal = await ledger.balances()
    agreements = [a for a in await capital_store.find("credit_agreements", {}, limit=5000) if credit.product_of(a) == "income_bridge"]
    held = [a for a in await capital_store.find("credit_applications", {"status": {"$in": ["offered", "accepted"]}, "reservation": "held"},
                                                limit=5000) if credit.product_of(a) == "income_bridge"]
    return credit.book_totals(bal, BOOK, agreements, held)


async def status() -> dict:
    fac = await facility()
    bal = await ledger.balances()
    slug, lim = fac["pool"], fac["limits"]
    nav, liquid, drawn = crypto_pools.nav_cents(bal, slug), crypto_pools.liquid_cents(bal, slug), drawn_cents(bal)
    adv = await book()
    out_cents = adv["outstandingCents"] + adv["reservedCents"]
    reserve_needed = out_cents * BOOK.reserve_bps // BPS
    allocs = await store.allocations.find({"facility_id": fac["id"]}, limit=500)
    open_principal = sum(a["principal_cents"] for a in allocs if a["status"] in ("deployed", "returning"))
    pool_deployed = sum(a["principal_cents"] for a in await crypto_pools.allocations.find({"pool": slug, "program": PROGRAM}, limit=1000)
                        if a["status"] == "deployed")
    alerts = []
    if nav and drawn * BPS > nav * lim["max_nav_bps"] * 9 // 10:
        alerts.append("Facility exposure is above 90% of its NAV limit.")
    if adv["cashCents"] < reserve_needed:
        alerts.append("The advance book is below its loss reserve: new offers are paused until repayments or capital arrive.")
    if adv["disbursedCents"] and adv["lossesCents"] * BPS > adv["disbursedCents"] * 500:
        alerts.append("Losses are above 5% of capital disbursed.")
    if nav and liquid * BPS < nav * lim["pool_reserve_bps"]:
        alerts.append("The pool's liquid USDC is below its reserve.")
    integrity = {"facilityMatchesAllocations": drawn == open_principal,
                 "allocationsMatchPool": open_principal == pool_deployed or any(a["status"] == "returning" for a in allocs),
                 "bookMatchesRecords": adv["ledgerCheck"]}
    return {
        "settlement": "simulated", "liveTransfers": False,
        "notice": "Simulated. No USDC moves. Live transfers stay off until custody and lending partner agreements and "
                  "regulatory approvals are final.",
        "facility": {"id": fac["id"], "pool": slug, "program": PROGRAM, "status": fac["status"], "limits": lim},
        "pool": {"navCents": nav, "liquidCents": liquid,
                 "exposureBps": drawn * BPS // nav if nav else 0, "headroomCents": max(0, min(
                     nav * lim["max_nav_bps"] // BPS - drawn, lim["cap_cents"] - drawn,
                     liquid - nav * lim["pool_reserve_bps"] // BPS))},
        "book": {**adv, "drawnCents": drawn, "reserveNeededCents": reserve_needed,
                 "availableForOffersCents": max(0, adv["cashCents"] - reserve_needed),
                 "memberCapCents": drawn * lim["member_cap_bps"] // BPS,
                 "utilizationBps": out_cents * BPS // drawn if drawn else 0},
        "allocations": sorted(allocs, key=lambda a: str(a.get("created_at")), reverse=True)[:50],
        "alerts": alerts, "integrity": integrity, "ok": all(integrity.values()),
    }


async def run_jobs() -> dict:
    """Finish interrupted draws; raise a flag when a limit or the integrity check breaks."""
    counts = {"liquidityRepaired": 0}
    for rec in await store.allocations.find({"status": "deploying"}, limit=200):
        try:
            await _finish_draw(rec, SYSTEM)
            counts["liquidityRepaired"] += 1
        except Exception as exc:  # one bad record mustn't stop the pass
            log.error("liquidity draw repair failed for %s (%s)", rec["id"], type(exc).__name__)
    try:
        st = await status()
        if not st["ok"] or st["alerts"]:
            await risk.raise_flag("liquidity.limit", user_id=None, subject_type="liquidity_facility",
                                  subject_id=st["facility"]["id"], detail={"alerts": st["alerts"], "integrity": st["integrity"]},
                                  dedupe=f"liquidity.limit:{st['facility']['id']}")
    except Exception as exc:  # pragma: no cover
        log.error("liquidity status check failed (%s)", type(exc).__name__)
    return counts
