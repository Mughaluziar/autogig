"""Crypto investment pools: USDC pools with deposits, a withdrawal queue and investor payouts. SIMULATED SETTLEMENT.

Nothing here holds, receives or sends USDC, and no blockchain is contacted. Every movement is a balanced entry in the
capital ledger (ledger.py) tagged settlement "simulated"; the transaction hashes and block confirmations shown for wallet
deposits and sends are simulated too and are labelled that way wherever they appear. Taking real deposits, paying real
redemptions or distributing real income would be regulated activity (securities, custody, money transmission) and stays
blocked until the go-live checklist in docs/crypto-pools.md is passed with counsel and licensed partners.

Pools
  A small fixed catalogue (CATALOGUE). Each pool's mutable state (open or paused) is a `crypto_pools` record created the
  first time the pool is read. A pool holds USDC and is priced at its net asset value (NAV): pool shares are minted and
  burned at NAV / shares outstanding, rounding in the pool's favour, like the USD early-payment pool (service.py).

Ledger accounts (unit USD, integer cents; 1 USDC is shown as $1.00, as in banking.py)
  cpool:<slug>:cash         USDC the pool holds
  cpool:<slug>:deployed     USDC out in the pool's programs (allocations an operator records)
  cpool:<slug>:capital      net investor contributions (credit)
  cpool:<slug>:income       realised income (credit)           cpool:<slug>:losses       realised losses (debit)
  cpool:<slug>:distributed  payouts declared (debit)           cpool:<slug>:payable      declared, not yet paid (credit)
  cpshares:<slug>:issued, cpshares:<slug>:<user>             pool shares (unit CPSHARE)
  clearing:cpool_funding    the other side of money crossing the pool boundary, so each pool's own accounts always sum
                            to zero (the convention clearing:pool_funding already uses)
  NAV = cash + deployed + payable.   Liquid = cash + payable: cash that a declared payout doesn't already own.

Workflows. Each step is intent record -> idempotent ledger post -> mark done, and run_jobs() finishes any step that was
interrupted between those writes.
  Deposit     From the AutoGig USDC balance (credited at once) or from one of the user's linked wallets (a simulated
              chain transfer, credited after CONFIRMATIONS simulated confirmations). Shares are minted when the money is
              credited, at that moment's NAV. The first deposit into a pool needs its risk disclosure accepted.
  Withdrawal  One open request per pool. A request at or above the pool's approval threshold goes to the compliance
              approval queue (two approvers above the dual threshold). Then it waits out the pool's notice period and is
              paid first-in first-out while the pool has liquid USDC; otherwise it waits for capital to come back. Paid
              into the USDC balance at once, or sent to a linked wallet (simulated confirmations).
  Payout      An operator declares a payout from realised, undistributed income. Holders at that moment (the record
              date) are allocated it pro rata to their shares, largest remainder so the cents add up exactly. The amount
              is set aside at once (payable), so withdrawals can't spend it and NAV no longer counts it. After approval
              each holder is paid into their USDC balance or, if they chose to, reinvested as new shares at NAV. A
              rejected or expired payout is reversed.
  Allocation  An operator records USDC deployed into one of the pool's programs and, later, what came back. The
              difference is realised income or loss for the holders. That is the only way a pool earns here: no rate,
              yield or return is assumed or projected anywhere in this module.
"""
import hashlib
import logging
from datetime import datetime, timedelta

from .. import db, records, repo
from ..compliance import approvals, audit, risk
from ..compliance.permissions import SYSTEM
from ..records import Unique
from . import banking, ledger, store
from .ledger import LedgerRejected, line
from .service import (DISPLAY_SHARE_UNITS, CapitalError, _notify_operators, get_profile, investor_check,
                      require_verified)

log = logging.getLogger("autopilot.capital.crypto_pools")

ASSET = "USDC"
NETWORK = banking.CRYPTO_NETWORK
SHARE_UNIT = "CPSHARE"
FUNDING = "clearing:cpool_funding"
CHAIN = "external:chain"
CONFIRMATIONS = 3
CONFIRMATION_SECONDS = 4            # one simulated confirmation every 4 s: a wallet deposit credits in about 12 s
ROUTES = ("usdc_balance", "linked_wallet")
ROUTE_TEXT = {"usdc_balance": "investor's AutoGig USDC balance", "linked_wallet": "investor's linked wallet"}
PREFERENCES = ("usdc_balance", "reinvest")
POOL_STATUSES = ("open", "paused")
PROGRAM_STATUSES = ("deploying", "deployed", "settling", "settled", "failed")
MIN_WITHDRAWAL_CENTS = 1_00
MIN_PAYOUT_CENTS = 1_00
MIN_ALLOCATION_CENTS = 1_00
# A settlement can't report more than this multiple of the principal back: it catches a typed extra zero.
MAX_RETURN_MULTIPLE = 2
OPEN_WITHDRAWAL = ("pending_approval", "queued", "paying")
LIVE_PAYOUT = ("declaring", "pending_approval", "paying")
STALE_SECONDS = 60                  # an in-flight step older than this was interrupted; run_jobs finishes it

LIQUIDITY_TEXT = ("The pool doesn't have enough liquid USDC right now: capital is out in its programs. The request "
                  "stays first in line and is paid as soon as capital comes back.")

RISKS = (
    "Simulated: no USDC is held, received or sent, and no blockchain is contacted. Transaction hashes and "
    "confirmations shown here are simulated.",
    "Pool shares can lose value. If capital the pool deploys isn't repaid, every holder shares the loss pro rata.",
    "Payouts come only from income the pool has already realised. Nothing is promised, forecast or guaranteed.",
    "Withdrawals depend on liquid USDC. Capital out in the pool's programs can't be withdrawn until it comes back, and "
    "some pools have a notice period.",
    "Not a bank deposit, not FDIC insured, not insurance. USDC is issued by a third party; it can lose its peg or be "
    "frozen by its issuer.",
)

CATALOGUE: tuple[dict, ...] = (
    {
        "slug": "early_pay_usdc",
        "name": "USDC Early-Payment Pool",
        "summary": "Funds early payments to identity-verified freelancers against fixed-price orders the marketplace's "
                   "own API has verified, repaid within 30 days.",
        "programs": {"early_payments": "Early payments on verified orders",
                     "protection_backstop": "Protection fund backstop",
                     # Capital lent to the Safety Net advance book through its liquidity facility (protection/liquidity.py),
                     # which enforces exposure limits and reserves. Only that module deploys or settles this program.
                     "safety_net_lending": "Safety Net advance facility"},
        "risk": "moderate",
        "min_deposit_cents": 100_00, "max_deposit_cents": 250_000_00,
        "notice_hours": 0, "approval_over_cents": 10_000_00, "dual_over_cents": 50_000_00,
        "payout_frequency": "Monthly, from realised income",
    },
    {
        "slug": "marketplace_usdc",
        "name": "USDC Marketplace Pool",
        "summary": "Backs A- and B-graded marketplace raises (project funding and revenue shares) through the "
                   "Platform Index. Longer terms, so withdrawals need notice.",
        "programs": {"platform_index": "Platform Index (A and B raises)",
                     "project_funding": "Project-funding agreements"},
        "risk": "higher",
        "min_deposit_cents": 500_00, "max_deposit_cents": 100_000_00,
        "notice_hours": 72, "approval_over_cents": 5_000_00, "dual_over_cents": 25_000_00,
        "payout_frequency": "Quarterly, from realised income",
    },
)
_SPECS = {spec["slug"]: spec for spec in CATALOGUE}

pools = records.collection("crypto_pools")
positions = records.collection(
    "crypto_pool_positions",
    uniques=[Unique(("user_id", "pool"), "one_position_per_pool", "This position already exists.")],
    indexes=[[("pool", 1)]])
deposits = records.collection(
    "crypto_pool_deposits",
    uniques=[Unique(("user_id", "idem"), "one_pool_deposit_per_request", "This deposit was already submitted.")],
    indexes=[[("status", 1), ("submitted_at", 1)], [("user_id", 1), ("created_at", -1)]])
withdrawals = records.collection(
    "crypto_pool_withdrawals",
    uniques=[Unique(("user_id", "idem"), "one_pool_withdrawal_per_request", "This withdrawal was already submitted."),
             Unique(("user_id", "pool"), "one_open_pool_withdrawal",
                    "You already have a withdrawal waiting in this pool. Cancel it or wait for it to be paid.",
                    partial={"open": True})],
    indexes=[[("pool", 1), ("status", 1), ("requested_at", 1)], [("user_id", 1), ("created_at", -1)],
             [("status", 1), ("sent_at", 1)]])
allocations = records.collection("crypto_pool_allocations", indexes=[[("pool", 1), ("created_at", -1)],
                                                                     [("status", 1)]])
payouts = records.collection(
    "crypto_pool_payouts",
    uniques=[Unique(("pool",), "one_live_payout_per_pool",
                    "This pool already has a payout in progress. Finish or reject it first.", partial={"live": True})],
    indexes=[[("pool", 1), ("created_at", -1)], [("status", 1)]])


class _Liquidity(LedgerRejected):
    """Not enough liquid USDC for this withdrawal right now; it keeps its place in the queue."""


class _NothingHeld(LedgerRejected):
    """The position is empty, so there is nothing to pay."""


def _now() -> datetime:
    """The clock for notice periods and simulated confirmations (tests move it)."""
    return records.now()


def money(cents: int) -> str:
    return f"{cents / 100:,.2f} {ASSET}"


def sim_tx_hash(*parts: str) -> str:
    """A deterministic, obviously simulated transaction id (no chain is contacted)."""
    return "0x" + hashlib.sha256(":".join(("autogig-simulated",) + parts).encode()).hexdigest()


# --------------------------------------------------------------------------------------------------- pure arithmetic
def acct(slug: str, part: str) -> str:
    return f"cpool:{slug}:{part}"


def holder(slug: str, user_id: str) -> str:
    return f"cpshares:{slug}:{user_id}"


def issued(slug: str) -> str:
    return f"cpshares:{slug}:issued"


def units(bal: dict, account: str) -> int:
    return int((bal.get(SHARE_UNIT) or {}).get(account, 0))


def nav_cents(bal: dict, slug: str) -> int:
    return sum(ledger.usd(bal, acct(slug, p)) for p in ("cash", "deployed", "payable"))


def liquid_cents(bal: dict, slug: str) -> int:
    return ledger.usd(bal, acct(slug, "cash")) + ledger.usd(bal, acct(slug, "payable"))


def undistributed_cents(bal: dict, slug: str) -> int:
    """Realised income, net of realised losses, that still belongs to the current holders and hasn't been declared as
    a payout. A withdrawal at NAV takes its share of this with it (the `retained_out` account), so a later payout can
    never hand the remaining holders their own capital labelled as income."""
    return (-ledger.usd(bal, acct(slug, "income")) - ledger.usd(bal, acct(slug, "losses"))
            - ledger.usd(bal, acct(slug, "distributed")) - ledger.usd(bal, acct(slug, "retained_out")))


def retained_share(bal: dict, slug: str, burn: int, amount: int) -> int:
    """The part of a withdrawal of `amount` (redeeming `burn` shares) that is the holder's share of undistributed income
    (positive) or of net losses (negative); the rest is a return of capital. Rounded so the remaining holders are never
    left with more undistributed income than their own share, and never more than the amount paid."""
    total = total_units(bal, slug)
    if total <= 0:
        return 0
    share = -(-burn * undistributed_cents(bal, slug) // total)
    return min(share, amount)


def total_units(bal: dict, slug: str) -> int:
    return -units(bal, issued(slug))


def holders(bal: dict, slug: str) -> dict[str, int]:
    prefix = f"cpshares:{slug}:"
    return {a[len(prefix):]: u for a, u in (bal.get(SHARE_UNIT) or {}).items()
            if a.startswith(prefix) and a != issued(slug) and u > 0}


def mint_for(bal: dict, slug: str, cents: int) -> int:
    """Shares bought by `cents` at NAV, rounded down (rounding favours the pool)."""
    total, nav = total_units(bal, slug), nav_cents(bal, slug)
    if total == 0:
        return cents * ledger.SHARE_SCALE
    if nav <= 0:
        raise LedgerRejected("The pool has no value right now, so no shares can be issued.")
    return cents * total // nav


def burn_for(bal: dict, slug: str, cents: int) -> int:
    """Shares redeemed to pay `cents`, rounded up."""
    total, nav = total_units(bal, slug), nav_cents(bal, slug)
    if total == 0 or nav <= 0:
        raise _NothingHeld("The pool has no value to redeem.")
    return -(-cents * total // nav)


def value_of(bal: dict, slug: str, held: int) -> int:
    total = total_units(bal, slug)
    return held * nav_cents(bal, slug) // total if total else 0


def split_pro_rata(total_cents: int, weights: dict[str, int]) -> dict[str, int]:
    """Largest-remainder split: every cent is allocated, ties broken by id so the result is deterministic."""
    whole = sum(weights.values())
    if whole <= 0 or total_cents <= 0:
        return {}
    base = {k: total_cents * w // whole for k, w in weights.items()}
    rest = total_cents - sum(base.values())
    for k in sorted(weights, key=lambda k: (-(total_cents * weights[k] % whole), k))[:rest]:
        base[k] += 1
    return {k: v for k, v in base.items() if v > 0}


def _confirmations(started) -> int:
    elapsed = (_now() - records.aware(started)).total_seconds()
    return max(0, min(CONFIRMATIONS, int(elapsed // CONFIRMATION_SECONDS)))


# --------------------------------------------------------------------------------------------------- record helpers
async def _move(coll, record: dict, fields: dict, *, expect: tuple[str, ...] | None = None) -> dict | None:
    """Compare-and-set. On a concurrent change, reload and retry while the record is still in one of the `expect`
    statuses; None once it has left them (someone else moved it on)."""
    for _ in range(6):
        if expect is not None and record.get("status") not in expect:
            return None
        updated = await coll.update(record["id"], fields, expect_version=record["version"])
        if updated is not None:
            return updated
        record = await coll.get(record["id"])
        if record is None:
            return None
    raise CapitalError("This record is busy right now. Try again.", 409)


async def get_pool(slug: str) -> dict:
    spec = _SPECS.get(slug)
    if spec is None:
        raise CapitalError("Pool not found.", 404)
    state = await pools.get(slug)
    if state is None:
        try:
            state = await pools.insert({"slug": slug, "status": "open"}, record_id=slug)
        except records.Conflict:
            state = await pools.get(slug)
    return {**spec, "status": state["status"], "state": state}


async def _position_record(user_id: str, slug: str) -> dict:
    found = await positions.find_one({"user_id": user_id, "pool": slug})
    if found:
        return found
    try:
        return await positions.insert({"user_id": user_id, "pool": slug, "payout_preference": "usdc_balance",
                                       "terms_accepted_at": None})
    except records.Conflict:
        return await positions.find_one({"user_id": user_id, "pool": slug})


async def _linked_wallet(user_id: str, wallet_id: str | None) -> dict:
    wallet = await store.get("crypto_addresses", wallet_id or "", user_id=user_id)
    if wallet is None or not wallet.get("live"):
        raise CapitalError("Choose one of your linked wallets. Link one under Banking, Crypto wallet.", 404)
    return {"id": wallet["id"], "label": wallet["label"], "address": wallet["address"], "network": NETWORK}


# ----------------------------------------------------------------------------------------------------- read models
def _figures(bal: dict, slug: str) -> dict:
    total = total_units(bal, slug)
    nav = nav_cents(bal, slug)
    income = -ledger.usd(bal, acct(slug, "income"))
    losses = ledger.usd(bal, acct(slug, "losses"))
    distributed = ledger.usd(bal, acct(slug, "distributed"))
    retained_out = ledger.usd(bal, acct(slug, "retained_out"))
    return {
        "navCents": nav, "cashCents": ledger.usd(bal, acct(slug, "cash")),
        "deployedCents": ledger.usd(bal, acct(slug, "deployed")),
        "payableCents": -ledger.usd(bal, acct(slug, "payable")), "liquidCents": liquid_cents(bal, slug),
        "capitalCents": -ledger.usd(bal, acct(slug, "capital")), "incomeCents": income, "lossesCents": losses,
        "distributedCents": distributed, "withdrawnIncomeCents": retained_out,
        "undistributedCents": income - losses - distributed - retained_out,
        "totalShares": total / DISPLAY_SHARE_UNITS,
        "sharePriceCents": nav * DISPLAY_SHARE_UNITS // total if total else 100,
        "investors": len(holders(bal, slug)),
    }


def _terms(pool: dict) -> dict:
    return {"minDepositCents": pool["min_deposit_cents"], "maxDepositCents": pool["max_deposit_cents"],
            "noticeHours": pool["notice_hours"], "approvalOverCents": pool["approval_over_cents"],
            "dualOverCents": pool["dual_over_cents"], "payoutFrequency": pool["payout_frequency"],
            "confirmations": CONFIRMATIONS}


async def pool_summary(slug: str, bal: dict | None = None) -> dict:
    pool = await get_pool(slug)
    bal = bal if bal is not None else await ledger.balances()
    waiting = await withdrawals.find({"pool": slug, "open": True}, limit=1000)
    paid = await payouts.find({"pool": slug, "status": "paid"}, limit=12)
    return {
        "slug": slug, "name": pool["name"], "asset": ASSET, "network": NETWORK, "summary": pool["summary"],
        "programs": [{"key": k, "label": v} for k, v in pool["programs"].items()], "risk": pool["risk"],
        "risks": list(RISKS), "status": pool["status"], "terms": _terms(pool), **_figures(bal, slug),
        "pendingWithdrawals": {"count": len(waiting), "cents": sum(w.get("estimate_cents") or 0 for w in waiting)},
        # Past simulated payouts: what was paid, never a forecast of what will be.
        "payouts": [{"id": p["id"], "period": p["period"], "totalCents": p["total_cents"],
                     "holders": len(p.get("allocations") or []), "paidAt": p.get("paid_at")} for p in paid],
        "settlement": ledger.SETTLEMENT,
    }


async def position(user_id: str, slug: str, bal: dict | None = None) -> dict:
    bal = bal if bal is not None else await ledger.balances()
    held = units(bal, holder(slug, user_id))
    cash = acct(slug, "cash")
    deposited = withdrawn = paid_out = reinvested = 0
    for entry in await ledger.entries(user_id=user_id, limit=5000):
        if (entry.get("refs") or {}).get("pool") != slug:
            continue
        moved = sum(i["amount"] for i in entry["lines"] if i["account"] == cash)
        if entry["kind"] == "cpool_deposit":
            deposited += moved
        elif entry["kind"] == "cpool_withdrawal":
            withdrawn -= moved
        elif entry["kind"] == "cpool_payout":
            paid_out -= moved
        elif entry["kind"] == "cpool_reinvest":
            reinvested -= sum(i["amount"] for i in entry["lines"] if i["account"] == acct(slug, "capital"))
    value = value_of(bal, slug, held)
    record = await positions.find_one({"user_id": user_id, "pool": slug}) or {}
    open_wd = await withdrawals.find_one({"user_id": user_id, "pool": slug, "open": True})
    return {
        "pool": slug, "shares": held / DISPLAY_SHARE_UNITS, "valueCents": value, "depositedCents": deposited,
        "withdrawnCents": withdrawn, "payoutsCents": paid_out, "reinvestedCents": reinvested,
        # Gain counts payouts taken as cash; reinvested payouts are already inside the value.
        "gainCents": value + withdrawn + paid_out - deposited,
        "payoutPreference": record.get("payout_preference") or "usdc_balance",
        "termsAcceptedAt": record.get("terms_accepted_at"), "openWithdrawalId": open_wd["id"] if open_wd else None,
        "settlement": ledger.SETTLEMENT,
    }


async def _investor_context(user_id: str, bal: dict) -> dict:
    profile = await get_profile(user_id)
    wallets = [{"id": w["id"], "label": w["label"], "address": w["address"], "network": NETWORK}
               for w in await banking.crypto_addresses(user_id)]
    return {"reasons": investor_check(profile), "kycStatus": (profile.get("kyc") or {}).get("status", "none"),
            "balances": {"usdcCents": ledger.usd(bal, banking.usdc(user_id))}, "wallets": wallets,
            "confirmationSeconds": CONFIRMATION_SECONDS, "asset": ASSET, "network": NETWORK,
            "settlement": ledger.SETTLEMENT}


async def investor_overview(user_id: str) -> dict:
    await catch_up(user_id)
    bal = await ledger.balances()
    return {"pools": [await pool_summary(slug, bal) for slug in _SPECS],
            "positions": [await position(user_id, slug, bal) for slug in _SPECS],
            **await _investor_context(user_id, bal)}


async def pool_detail(user_id: str, slug: str) -> dict:
    await get_pool(slug)  # 404 before anything moves
    await catch_up(user_id)
    bal = await ledger.balances()
    return {"pool": await pool_summary(slug, bal), "position": await position(user_id, slug, bal),
            "activity": await _activity(user_id, slug), **await _investor_context(user_id, bal)}


async def my_activity(user_id: str, slug: str | None = None) -> dict:
    await catch_up(user_id)
    return await _activity(user_id, slug)


async def _activity(user_id: str, slug: str | None) -> dict:
    """Deposits, withdrawals and payouts received, newest first."""
    query = {"user_id": user_id} | ({"pool": slug} if slug else {})
    received = []
    names: dict[str, dict | None] = {}
    for entry in await ledger.entries(user_id=user_id, limit=2000):
        refs = entry.get("refs") or {}
        if entry["kind"] not in ("cpool_payout", "cpool_reinvest") or (slug and refs.get("pool") != slug):
            continue
        pid = refs.get("payout_id")
        if pid not in names:
            names[pid] = await payouts.get(pid)
        record = names[pid] or {}
        owed = acct(refs.get("pool", ""), "payable")  # both payout kinds settle the holder's share of payable
        amount = sum(i["amount"] for i in entry["lines"] if i["account"] == owed)
        received.append({"payoutId": pid, "pool": refs.get("pool"), "period": record.get("period", ""),
                         "amountCents": amount, "reinvested": entry["kind"] == "cpool_reinvest", "at": entry["at"],
                         "seq": entry["seq"]})
    return {"deposits": await deposits.find(query, limit=50), "withdrawals": await withdrawals.find(query, limit=50),
            "payouts": received, "settlement": ledger.SETTLEMENT}


# ----------------------------------------------------------------------------------------------------------- deposits
async def deposit(user_id: str, slug: str, amount_cents: int, idem: str, *, source: str, wallet_id: str | None = None,
                  accept_terms: bool = False) -> dict:
    pool = await get_pool(slug)
    reasons = investor_check(await get_profile(user_id))
    await require_verified(user_id, "invest", reasons)
    if reasons:
        raise CapitalError("You can't invest yet.", 403, reasons)
    if pool["status"] != "open":
        raise CapitalError("This pool isn't taking deposits right now.", 409)
    if source not in ROUTES:
        raise CapitalError("Deposit from your USDC balance or from one of your linked wallets.")
    if not pool["min_deposit_cents"] <= amount_cents <= pool["max_deposit_cents"]:
        raise CapitalError(f"Deposits into this pool must be between {money(pool['min_deposit_cents'])} and "
                           f"{money(pool['max_deposit_cents'])}.")
    existing = await deposits.find_one({"user_id": user_id, "idem": idem})
    if existing:
        return existing
    pos = await _position_record(user_id, slug)
    if not pos.get("terms_accepted_at"):
        if not accept_terms:
            raise CapitalError("Read and accept this pool's risk disclosure before your first deposit.")
        await _move(positions, pos, {"terms_accepted_at": _now()})
    wallet = await _linked_wallet(user_id, wallet_id) if source == "linked_wallet" else None
    try:
        record = await deposits.insert({
            "user_id": user_id, "pool": slug, "amount_cents": amount_cents, "source": source, "wallet": wallet,
            "idem": idem, "status": "confirming" if wallet else "crediting", "confirmations": 0,
            "confirmations_required": CONFIRMATIONS if wallet else 0, "submitted_at": _now(),
            "tx_hash": sim_tx_hash("deposit", user_id, idem) if wallet else None, "settlement": ledger.SETTLEMENT})
    except records.Conflict:
        return await deposits.find_one({"user_id": user_id, "idem": idem})
    if wallet is None:
        record = await _credit_deposit(record, raise_on_refusal=True)
    else:
        await repo.notify(user_id, "Deposit on its way (simulated)",
                          f"{money(amount_cents)} from {wallet['label']} is waiting for {CONFIRMATIONS} confirmations "
                          f"on {NETWORK}, then it buys shares in {pool['name']}.", "info")
    await repo.log_activity(user_id, "Crypto pools", f"Deposited {money(amount_cents)} into {pool['name']} (simulated)")
    return record


async def _credit_deposit(record: dict, *, raise_on_refusal: bool = False) -> dict:
    """Post the deposit and mint shares. Idempotent: a repeat returns the entry already posted."""
    slug, user_id, amount = record["pool"], record["user_id"], record["amount_cents"]
    from_balance = record["source"] == "usdc_balance"

    def lines(bal: dict) -> list[dict]:
        minted = mint_for(bal, slug, amount)
        if minted <= 0:
            raise LedgerRejected("The deposit is too small to buy a share at the current price.")
        return [line(acct(slug, "cash"), amount), line(acct(slug, "capital"), -amount),
                line(holder(slug, user_id), minted, SHARE_UNIT), line(issued(slug), -minted, SHARE_UNIT),
                line(banking.usdc(user_id) if from_balance else CHAIN, -amount), line(FUNDING, amount)]

    def check(after: dict) -> None:
        if from_balance and ledger.usd(after, banking.usdc(user_id)) < 0:
            raise LedgerRejected("Not enough USDC in your AutoGig balance. Convert USD to USDC or receive USDC in "
                                 "Banking first.")

    pool = _SPECS[slug]
    try:
        entry = await ledger.post("cpool_deposit", lines,
                                  memo=f"Deposit {money(amount)} into {pool['name']}"
                                       + (" from your USDC balance" if from_balance else " from a linked wallet"),
                                  refs={"user_id": user_id, "pool": slug, "deposit_id": record["id"]},
                                  idem=f"cpool:deposit:{record['id']}", check=check)
    except LedgerRejected as exc:
        failed = await _move(deposits, record, {"status": "failed", "reason": str(exc)[:300]},
                             expect=("crediting", "confirming"))
        if not from_balance and failed:
            await repo.notify(user_id, "Deposit returned (simulated)", f"{money(amount)} couldn't be credited to "
                              f"{pool['name']}: {exc} It goes back to your wallet.", "warning")
        if raise_on_refusal:
            raise CapitalError(str(exc), 409)
        return failed or record
    minted = next(i["amount"] for i in entry["lines"] if i["account"] == holder(slug, user_id))
    credited = await _move(deposits, record, {"status": "credited", "seq": entry["seq"], "shares_minted": minted,
                                              "confirmations": record.get("confirmations_required") or 0,
                                              "credited_at": _now()}, expect=("crediting", "confirming"))
    if credited is None:
        return await deposits.get(record["id"])
    if not from_balance:
        await repo.notify(user_id, "Deposit credited (simulated)",
                          f"{money(amount)} is confirmed and now holds shares in {pool['name']}.", "success")
    return credited


async def advance_pending(user_id: str | None = None) -> dict:
    """Move simulated chain transfers along: count confirmations, credit confirmed wallet deposits, complete sends.
    Runs before every investor read (their own records) and from run_jobs (everyone's)."""
    counts = {"poolDepositsCredited": 0, "poolSendsCompleted": 0}
    scope = {"user_id": user_id} if user_id else {}
    for rec in await deposits.find({"status": "confirming", **scope}, limit=500, sort="submitted_at", descending=False):
        seen = _confirmations(rec["submitted_at"])
        if seen >= CONFIRMATIONS:
            moved = await _move(deposits, rec, {"status": "crediting", "confirmations": seen}, expect=("confirming",))
            if moved:
                if (await _credit_deposit(moved)).get("status") == "credited":
                    counts["poolDepositsCredited"] += 1
        elif seen != rec.get("confirmations"):
            await _move(deposits, rec, {"confirmations": seen}, expect=("confirming",))
    for rec in await withdrawals.find({"status": "sending", **scope}, limit=500, sort="sent_at", descending=False):
        seen = _confirmations(rec["sent_at"])
        fields = {"confirmations": seen}
        if seen >= CONFIRMATIONS:
            fields |= {"status": "completed", "completed_at": _now()}
        if seen != rec.get("confirmations") or seen >= CONFIRMATIONS:
            done = await _move(withdrawals, rec, fields, expect=("sending",))
            if done and done["status"] == "completed":
                counts["poolSendsCompleted"] += 1
                await repo.notify(done["user_id"], "Withdrawal arrived (simulated)",
                                  f"{money(done['paid_cents'])} reached {done['wallet']['label']}.", "success")
    return counts


# -------------------------------------------------------------------------------------------------------- withdrawals
async def request_withdrawal(user_id: str, slug: str, amount_cents: int | None, idem: str, *, destination: str,
                             wallet_id: str | None = None, everything: bool = False) -> dict:
    pool = await get_pool(slug)
    profile = await get_profile(user_id)
    if (profile.get("kyc") or {}).get("status") != "verified":
        raise CapitalError("Identity verification is required to withdraw.", 403)
    if destination not in ROUTES:
        raise CapitalError("Withdraw to your USDC balance or to one of your linked wallets.")
    existing = await withdrawals.find_one({"user_id": user_id, "idem": idem})
    if existing:
        return existing
    wallet = await _linked_wallet(user_id, wallet_id) if destination == "linked_wallet" else None
    bal = await ledger.balances()
    held = units(bal, holder(slug, user_id))
    worth = value_of(bal, slug, held)
    if held <= 0 or worth <= 0:
        raise CapitalError("You have nothing to withdraw from this pool.", 409)
    if everything:
        estimate = worth
    else:
        if amount_cents is None or amount_cents < MIN_WITHDRAWAL_CENTS:
            raise CapitalError(f"Withdraw at least {money(MIN_WITHDRAWAL_CENTS)}, or withdraw everything.")
        if amount_cents > worth:
            raise CapitalError(f"That's more than your position is worth ({money(worth)}).", 409)
        estimate = amount_cents
    required = 2 if estimate >= pool["dual_over_cents"] else 1 if estimate >= pool["approval_over_cents"] else 0
    now = _now()
    try:
        record = await withdrawals.insert({
            "user_id": user_id, "pool": slug, "amount_cents": None if everything else amount_cents,
            "all": everything, "estimate_cents": estimate, "destination": destination, "wallet": wallet,
            "idem": idem, "open": True, "status": "pending_approval" if required else "queued",
            "requested_at": now, "process_after": now + timedelta(hours=pool["notice_hours"]),
            "settlement": ledger.SETTLEMENT})
    except records.Conflict as exc:
        same = await withdrawals.find_one({"user_id": user_id, "idem": idem})
        if same:
            return same
        raise CapitalError(str(exc), 409)
    if required:
        try:
            approval = await approvals.request(
                "pool_withdrawal", subject_type="pool_withdrawal", subject_id=record["id"], subject_user_id=user_id,
                summary=f"Withdraw {'everything (about ' + money(estimate) + ')' if everything else money(estimate)} "
                        f"from {pool['name']}",
                amount_cents=estimate, required=required, requested_by={"id": user_id, "email": "", "kind": "user"},
                risk={"flags": risk.flag_summary(await risk.open_flags(user_id))},
                context={"pool": slug, "destination": destination, "all": everything,
                         "notice_hours": pool["notice_hours"], "position_value_cents": worth,
                         "pool_liquid_cents": liquid_cents(bal, slug),
                         "reason": f"Simulated USDC. Withdrawals of {money(pool['approval_over_cents'])} or more are "
                                   f"reviewed{'; ' + money(pool['dual_over_cents']) + ' or more needs two people' if required == 2 else ''}. "
                                   f"The investor's position is worth {money(worth)}; the pool has {money(liquid_cents(bal, slug))} "
                                   f"liquid now. Once approved it joins the pool's queue and is paid in request order when "
                                   f"liquid USDC allows, to the {ROUTE_TEXT[destination]}."},
                ttl_hours=72)
        except approvals.ApprovalError:
            await _move(withdrawals, record, {"status": "cancelled", "open": False,
                                              "reason": "Couldn't open the approval."})
            raise CapitalError("This withdrawal is already waiting for approval.", 409)
        record = await _move(withdrawals, record, {"approval_id": approval["id"]}) or record
        await repo.notify(user_id, "Withdrawal sent for review",
                          f"Withdrawals of {money(pool['approval_over_cents'])} or more are checked by a reviewer. "
                          "You'll be notified of the decision.", "info")
        await _notify_operators("Pool withdrawal to approve", f"{money(estimate)} from {pool['name']}"
                                + (" (two approvers)" if approval["required"] == 2 else "") + ".")
    else:
        await process_queue(slug)
        record = await withdrawals.get(record["id"]) or record
    await repo.log_activity(user_id, "Crypto pools",
                            f"Asked to withdraw {money(estimate)} from {pool['name']} (simulated)")
    return record


async def cancel_withdrawal(user_id: str, withdrawal_id: str) -> dict:
    wd = await withdrawals.get(withdrawal_id, user_id=user_id)
    if wd is None:
        raise CapitalError("Withdrawal not found.", 404)
    if wd["status"] not in ("pending_approval", "queued"):
        raise CapitalError(f"This withdrawal is {wd['status'].replace('_', ' ')} and can't be cancelled.", 409)
    pending = await approvals.live_for("pool_withdrawal", withdrawal_id)
    if pending and pending["status"] == "approved":
        raise CapitalError("It was just approved and is being paid.", 409)
    cancelled = await _move(withdrawals, wd, {"status": "cancelled", "open": False, "cancelled_at": _now()},
                            expect=("pending_approval", "queued"))
    if cancelled is None:
        raise CapitalError("This withdrawal is already being paid.", 409)
    if pending:
        await approvals.cancel(pending, {"id": user_id, "kind": "user"}, "Cancelled by the investor")
    return cancelled


async def process_queue(slug: str) -> dict:
    """Pay due withdrawals first-in first-out while the pool has liquid USDC. The first one the pool can't cover
    stops the queue, so a later, smaller request never jumps ahead of it."""
    counts = {"poolWithdrawalsPaid": 0}
    now = _now()
    for wd in await withdrawals.find({"pool": slug, "status": "queued"}, limit=500, sort="requested_at",
                                     descending=False):
        if records.aware(wd["process_after"]) > now:
            break  # every request in a pool has the same notice period, so later ones aren't due either
        claimed = await _move(withdrawals, wd, {"status": "paying"}, expect=("queued",))
        if claimed is None:
            continue  # cancelled or claimed by a concurrent run
        try:
            await _pay_withdrawal(claimed)
            counts["poolWithdrawalsPaid"] += 1
        except _Liquidity:
            if claimed.get("waiting_reason") != "liquidity":
                await repo.notify(claimed["user_id"], "Withdrawal waiting for liquidity (simulated)",
                                  LIQUIDITY_TEXT, "info")
            await _move(withdrawals, claimed, {"status": "queued", "waiting_reason": "liquidity"}, expect=("paying",))
            break
    return counts


async def _pay_withdrawal(wd: dict) -> dict:
    """Burn shares and pay. `wd` is claimed (status paying). Idempotent on the withdrawal id."""
    slug, user_id = wd["pool"], wd["user_id"]
    to_wallet = wd["destination"] == "linked_wallet"

    def lines(bal: dict) -> list[dict]:
        held = units(bal, holder(slug, user_id))
        if held <= 0:
            raise _NothingHeld("You have nothing left to withdraw from this pool.")
        if wd["all"]:
            burn, amount = held, value_of(bal, slug, held)
        else:
            amount = wd["amount_cents"]
            burn = burn_for(bal, slug, amount)
            if burn > held:  # the position lost value since the request: pay what it is worth now
                burn, amount = held, value_of(bal, slug, held)
        if amount <= 0:
            raise _NothingHeld("Your position has no value to withdraw.")
        # The payment is part return of capital, part the holder's share of undistributed income (or net losses).
        retained = retained_share(bal, slug, burn, amount)
        out = [line(acct(slug, "cash"), -amount), line(acct(slug, "capital"), amount - retained),
               line(holder(slug, user_id), -burn, SHARE_UNIT), line(issued(slug), burn, SHARE_UNIT),
               line(CHAIN if to_wallet else banking.usdc(user_id), amount), line(FUNDING, -amount)]
        if retained:
            out.append(line(acct(slug, "retained_out"), retained))
        return out

    def check(after: dict) -> None:
        if liquid_cents(after, slug) < 0:
            raise _Liquidity(LIQUIDITY_TEXT)

    pool = _SPECS[slug]
    try:
        entry = await ledger.post("cpool_withdrawal", lines,
                                  memo=f"Withdrawal from {pool['name']}"
                                       + (" to a linked wallet" if to_wallet else " to your USDC balance"),
                                  refs={"user_id": user_id, "pool": slug, "withdrawal_id": wd["id"]},
                                  idem=f"cpool:withdrawal:{wd['id']}", check=check)
    except _NothingHeld as exc:
        await _move(withdrawals, wd, {"status": "failed", "open": False, "reason": str(exc)}, expect=("paying",))
        return wd
    paid = -next(i["amount"] for i in entry["lines"] if i["account"] == acct(slug, "cash"))
    burned = -next(i["amount"] for i in entry["lines"] if i["account"] == holder(slug, user_id))
    now = _now()
    fields = {"open": False, "paid_cents": paid, "shares_burned": burned, "seq": entry["seq"], "paid_at": now,
              "waiting_reason": None}
    if to_wallet:
        fields |= {"status": "sending", "sent_at": now, "confirmations": 0,
                   "tx_hash": sim_tx_hash("withdrawal", wd["id"])}
    else:
        fields |= {"status": "completed", "completed_at": now}
    done = await _move(withdrawals, wd, fields, expect=("paying",)) or await withdrawals.get(wd["id"])
    await repo.notify(user_id, "Withdrawal paid (simulated)",
                      f"{money(paid)} from {pool['name']} "
                      + (f"is on its way to {wd['wallet']['label']}." if to_wallet else "is in your USDC balance."),
                      "success")
    return done


async def _approve_withdrawal(approval: dict, actor: dict) -> None:
    wd = await withdrawals.get(approval["subject"]["id"])
    if wd is None:
        raise approvals.ExecutionRefused("The withdrawal no longer exists.")
    if wd["status"] in ("queued", "paying", "sending", "completed"):
        return  # finishing an interrupted execution
    if wd["status"] != "pending_approval":
        raise approvals.ExecutionRefused(f"The withdrawal is {wd['status'].replace('_', ' ')}.")
    approvers = [d["by"]["email"] for d in approval.get("decisions") or [] if d["decision"] == "approve"]
    moved = await _move(withdrawals, wd, {"status": "queued", "approved_by": approvers, "approved_at": _now()},
                        expect=("pending_approval",))
    if moved is None:
        raise approvals.ExecutionRefused("The withdrawal was cancelled while it was being approved.")
    await process_queue(moved["pool"])
    now = await withdrawals.get(moved["id"])
    if now and now["status"] == "queued":
        due = records.aware(now["process_after"])
        await repo.notify(now["user_id"], "Withdrawal approved",
                          f"It will be paid after the notice period ends ({due:%d %b %Y, %H:%M} UTC)." if due > _now()
                          else LIQUIDITY_TEXT, "info")


async def _close_withdrawal(approval: dict, status: str, text: str) -> None:
    wd = await withdrawals.get(approval["subject"]["id"])
    if wd is None or wd["status"] != "pending_approval":
        return
    note = next((d["note"] for d in reversed(approval.get("decisions") or []) if d["decision"] == "reject"), "")
    await _move(withdrawals, wd, {"status": status, "open": False, "decline_note": note}, expect=("pending_approval",))
    await repo.notify(wd["user_id"], text, note or "Your shares stay in the pool. Contact support for details.",
                      "warning")


async def _reject_withdrawal(approval: dict, actor: dict) -> None:
    await _close_withdrawal(approval, "rejected", "Withdrawal declined")


async def _expire_withdrawal(approval: dict) -> None:
    await _close_withdrawal(approval, "expired", "Withdrawal request expired")


approvals.register("pool_withdrawal", approvals.Handler(permission="compliance.approve",
                                                        on_approved=_approve_withdrawal,
                                                        on_rejected=_reject_withdrawal,
                                                        on_expired=_expire_withdrawal))


# ------------------------------------------------------------------------------------------------------------ payouts
async def set_preference(user_id: str, slug: str, preference: str) -> dict:
    if preference not in PREFERENCES:
        raise CapitalError("Choose payouts to your USDC balance, or reinvested in the pool.")
    await get_pool(slug)
    pos = await _position_record(user_id, slug)
    return await _move(positions, pos, {"payout_preference": preference}) or pos


async def payout_preview(slug: str, amount_cents: int) -> dict:
    """What declaring this payout would do right now. Posts nothing."""
    await get_pool(slug)
    bal = await ledger.balances()
    holding = holders(bal, slug)
    split = split_pro_rata(amount_cents, holding)
    problems = []
    if amount_cents < MIN_PAYOUT_CENTS:
        problems.append(f"A payout must be at least {money(MIN_PAYOUT_CENTS)}.")
    if not holding:
        problems.append("No one holds shares in this pool.")
    if amount_cents > undistributed_cents(bal, slug):
        problems.append(f"Only {money(max(0, undistributed_cents(bal, slug)))} of realised income hasn't been paid "
                        "out yet. Payouts can't come from investors' capital.")
    if amount_cents > liquid_cents(bal, slug):
        problems.append(f"Only {money(max(0, liquid_cents(bal, slug)))} is liquid; the rest is out in the pool's "
                        "programs.")
    total = total_units(bal, slug)
    return {"amountCents": amount_cents, "holders": len(split), "undistributedCents": undistributed_cents(bal, slug),
            "liquidCents": liquid_cents(bal, slug), "navCents": nav_cents(bal, slug),
            "perShareCents": amount_cents * DISPLAY_SHARE_UNITS / total if total else 0,
            "largestCents": max(split.values(), default=0), "smallestCents": min(split.values(), default=0),
            "problems": problems, "settlement": ledger.SETTLEMENT}


async def declare_payout(actor: dict, slug: str, amount_cents: int, period: str, note: str = "") -> dict:
    pool = await get_pool(slug)
    if amount_cents < MIN_PAYOUT_CENTS:
        raise CapitalError(f"A payout must be at least {money(MIN_PAYOUT_CENTS)}.")
    period = " ".join((period or "").split())[:40] or _now().strftime("%B %Y")
    try:
        record = await payouts.insert({
            "pool": slug, "period": period, "note": " ".join((note or "").split())[:300], "total_cents": amount_cents,
            "status": "declaring", "live": True, "allocations": [],
            "requested_by": {"id": actor["id"], "email": actor.get("email", ""), "kind": actor.get("kind", "staff")},
            "settlement": ledger.SETTLEMENT})
    except records.Conflict as exc:
        raise CapitalError(str(exc), 409)
    snapshot: dict = {}

    def lines(bal: dict) -> list[dict]:
        holding = holders(bal, slug)
        if not holding:
            raise LedgerRejected("No one holds shares in this pool, so there is no one to pay.")
        # Runs inside the ledger's serialised write: the holders are exactly those at the entry's seq (record date).
        snapshot.update(holding=holding, split=split_pro_rata(amount_cents, holding), total=total_units(bal, slug))
        return [line(acct(slug, "distributed"), amount_cents), line(acct(slug, "payable"), -amount_cents)]

    def check(after: dict) -> None:
        if undistributed_cents(after, slug) < 0:
            raise LedgerRejected("Payouts can only come from realised income that hasn't been paid out yet, never "
                                 "from investors' capital.")
        if liquid_cents(after, slug) < 0:
            raise LedgerRejected("The pool doesn't have enough liquid USDC for this payout; capital is out in its "
                                 "programs.")

    try:
        entry = await ledger.post("cpool_payout_declared", lines,
                                  memo=f"{period} payout of {money(amount_cents)} declared for {pool['name']}",
                                  refs={"pool": slug, "payout_id": record["id"]},
                                  idem=f"cpool:payout:{record['id']}:declared", check=check)
    except LedgerRejected as exc:
        await _move(payouts, record, {"status": "cancelled", "live": False, "reason": str(exc)[:300]},
                    expect=("declaring",))
        raise CapitalError(str(exc), 409)
    allocs = []
    for user_id, cents in sorted(snapshot["split"].items(), key=lambda kv: (-kv[1], kv[0])):
        pref = (await positions.find_one({"user_id": user_id, "pool": slug}) or {}).get("payout_preference")
        allocs.append({"user_id": user_id, "units": snapshot["holding"][user_id], "amount_cents": cents,
                       "preference": pref if pref in PREFERENCES else "usdc_balance", "paid": False})
    record = await _move(payouts, record, {
        "status": "pending_approval", "record_seq": entry["seq"], "record_total_units": snapshot["total"],
        "allocations": allocs, "declared_at": _now()}, expect=("declaring",))
    try:
        approval = await approvals.request(
            "pool_payout", subject_type="pool_payout", subject_id=record["id"], subject_user_id=None,
            summary=f"{period} payout of {money(amount_cents)} to {len(allocs)} holder(s) of {pool['name']}",
            amount_cents=amount_cents, required=2 if amount_cents >= pool["dual_over_cents"] else 1,
            requested_by=record["requested_by"],
            context={"pool": slug, "period": period, "holders": len(allocs), "record_seq": entry["seq"],
                     "reinvesting": sum(1 for a in allocs if a["preference"] == "reinvest"),
                     "largest_cents": allocs[0]["amount_cents"] if allocs else 0,
                     "reason": f"Simulated USDC, from income the pool has already realised. {money(amount_cents)} is set "
                               f"aside now and split pro rata over {len(allocs)} holder(s) as of the declaration; "
                               f"{sum(1 for a in allocs if a['preference'] == 'reinvest')} reinvest(s). Approving pays it; "
                               f"rejecting or letting it expire returns the amount to the pool."},
            ttl_hours=72)
    except approvals.ApprovalError as exc:
        await _cancel_payout(record, f"Couldn't open the approval: {exc}")
        raise CapitalError("Couldn't open an approval for this payout.", 409)
    record = await _move(payouts, record, {"approval_id": approval["id"]}) or record
    await audit.record(actor, "crypto_pool.payout_declared", "crypto_pool_payout", record["id"],
                       detail={"pool": slug, "period": period, "total_cents": amount_cents, "holders": len(allocs),
                               "record_seq": entry["seq"]})
    return record


async def _pay_holder(record: dict, alloc: dict) -> dict:
    """Pay one holder's share. Idempotent on (payout, holder): a retry returns the entry already posted."""
    slug, user_id, cents = record["pool"], alloc["user_id"], alloc["amount_cents"]
    idem = f"cpool:payout:{record['id']}:{user_id}"
    memo = f"{record['period']} payout from {_SPECS[slug]['name']}"
    refs = {"user_id": user_id, "pool": slug, "payout_id": record["id"]}
    if alloc["preference"] == "reinvest" and not investor_check(await get_profile(user_id)):
        def reinvest(bal: dict) -> list[dict]:
            minted = mint_for(bal, slug, cents)
            if minted <= 0:
                raise LedgerRejected("Too small to buy a share.")
            return [line(acct(slug, "payable"), cents), line(acct(slug, "capital"), -cents),
                    line(holder(slug, user_id), minted, SHARE_UNIT), line(issued(slug), -minted, SHARE_UNIT)]
        try:
            return await ledger.post("cpool_reinvest", reinvest, memo=memo + ", reinvested", refs=refs, idem=idem)
        except LedgerRejected:
            pass  # can't buy shares right now: pay it to the balance instead
    return await ledger.post("cpool_payout", [line(acct(slug, "payable"), cents), line(acct(slug, "cash"), -cents),
                                              line(banking.usdc(user_id), cents), line(FUNDING, -cents)],
                             memo=memo, refs=refs, idem=idem,
                             check=ledger.require_non_negative(acct(slug, "cash")))


async def _pay_out(record: dict) -> dict:
    paid = []
    for alloc in record["allocations"]:
        entry = await _pay_holder(record, alloc)
        paid.append({**alloc, "paid": True, "seq": entry["seq"], "reinvested": entry["kind"] == "cpool_reinvest"})
    done = await _move(payouts, record, {"allocations": paid, "status": "paid", "live": False, "paid_at": _now()},
                       expect=("paying",))
    if done is None:
        return await payouts.get(record["id"])
    pool = _SPECS[record["pool"]]
    for alloc in paid:
        await repo.notify(alloc["user_id"], "Payout received (simulated)",
                          f"{money(alloc['amount_cents'])}, your share of the {record['period']} payout from "
                          f"{pool['name']}, " + ("was reinvested as new shares." if alloc["reinvested"]
                                                 else "is in your USDC balance."), "success")
    return done


async def _approve_payout(approval: dict, actor: dict) -> None:
    record = await payouts.get(approval["subject"]["id"])
    if record is None:
        raise approvals.ExecutionRefused("The payout no longer exists.")
    if record["status"] == "paid":
        return
    if record["status"] == "pending_approval":
        approvers = [d["by"]["email"] for d in approval.get("decisions") or [] if d["decision"] == "approve"]
        record = await _move(payouts, record, {"status": "paying", "approved_by": approvers},
                             expect=("pending_approval",))
        if record is None:
            raise approvals.ExecutionRefused("The payout changed while it was being approved.")
    if record["status"] != "paying":
        raise approvals.ExecutionRefused(f"The payout is {record['status']}.")
    await _pay_out(record)
    await audit.record(actor, "crypto_pool.payout_paid", "crypto_pool_payout", record["id"],
                       detail={"pool": record["pool"], "total_cents": record["total_cents"],
                               "holders": len(record["allocations"])})


async def _cancel_payout(record: dict, reason: str) -> dict | None:
    """Reverse a declared payout that won't be paid (rejected, expired, or interrupted before approval)."""
    if record["status"] not in ("declaring", "pending_approval"):
        return record
    if await ledger.find_by_idem(f"cpool:payout:{record['id']}:declared"):
        slug, total = record["pool"], record["total_cents"]
        await ledger.post("cpool_payout_cancelled", [line(acct(slug, "distributed"), -total),
                                                     line(acct(slug, "payable"), total)],
                          memo=f"{record['period']} payout for {_SPECS[slug]['name']} withdrawn",
                          refs={"pool": slug, "payout_id": record["id"]},
                          idem=f"cpool:payout:{record['id']}:cancelled")
    return await _move(payouts, record, {"status": "cancelled", "live": False, "reason": reason[:300],
                                         "cancelled_at": _now()}, expect=("declaring", "pending_approval"))


async def _reject_payout(approval: dict, actor: dict) -> None:
    record = await payouts.get(approval["subject"]["id"])
    if record:
        note = next((d["note"] for d in reversed(approval.get("decisions") or []) if d["decision"] == "reject"), "")
        await _cancel_payout(record, f"Rejected: {note}")


async def _expire_payout(approval: dict) -> None:
    record = await payouts.get(approval["subject"]["id"])
    if record:
        await _cancel_payout(record, "The approval expired.")


approvals.register("pool_payout", approvals.Handler(permission="compliance.approve", on_approved=_approve_payout,
                                                    on_rejected=_reject_payout, on_expired=_expire_payout))


# -------------------------------------------------------------------------------------------- operator: allocations
async def deploy(actor: dict, slug: str, amount_cents: int, program: str, note: str = "", *,
                 extra_lines: list | None = None, check_after=None) -> dict:
    """Record liquid USDC going out into one of the pool's programs.

    A caller with its own book and limits passes them here: `extra_lines` land in the same ledger entry and
    `check_after(balances)` runs inside the serialised write, so draws arriving together can't both fit under a limit."""
    pool = await get_pool(slug)
    if program not in pool["programs"]:
        raise CapitalError("Choose one of this pool's programs.")
    if amount_cents < MIN_ALLOCATION_CENTS:
        raise CapitalError(f"Deploy at least {money(MIN_ALLOCATION_CENTS)}.")
    record = await allocations.insert({
        "pool": slug, "program": program, "program_label": pool["programs"][program],
        "principal_cents": amount_cents, "status": "deploying", "note": " ".join((note or "").split())[:200],
        "deployed_by": {"id": actor["id"], "email": actor.get("email", "")}, "settlement": ledger.SETTLEMENT})

    def check(after: dict) -> None:
        if liquid_cents(after, slug) < 0:
            raise LedgerRejected("Only liquid USDC can be deployed: cash a declared payout doesn't already own.")
        if check_after:
            check_after(after)

    try:
        entry = await ledger.post("cpool_deploy", [line(acct(slug, "cash"), -amount_cents),
                                                   line(acct(slug, "deployed"), amount_cents), *(extra_lines or [])],
                                  memo=f"{money(amount_cents)} deployed from {pool['name']} to "
                                       f"{pool['programs'][program]}",
                                  refs={"pool": slug, "allocation_id": record["id"]},
                                  idem=f"cpool:allocation:{record['id']}:deployed", check=check)
    except LedgerRejected as exc:
        await _move(allocations, record, {"status": "failed", "reason": str(exc)[:300]}, expect=("deploying",))
        raise CapitalError(str(exc), 409)
    record = await _move(allocations, record, {"status": "deployed", "deployed_seq": entry["seq"],
                                               "deployed_at": _now()}, expect=("deploying",)) or record
    await audit.record(actor, "crypto_pool.deployed", "crypto_pool_allocation", record["id"],
                       detail={"pool": slug, "program": program, "principal_cents": amount_cents})
    return record


async def settle(actor: dict, allocation_id: str, returned_cents: int, note: str = "") -> dict:
    """Record what came back from a deployment. Above the principal is realised income; below it, a realised loss."""
    record = await allocations.get(allocation_id)
    if record is None:
        raise CapitalError("Allocation not found.", 404)
    if record["status"] != "deployed":
        raise CapitalError(f"This allocation is {record['status']}.", 409)
    principal = record["principal_cents"]
    if not 0 <= returned_cents <= principal * MAX_RETURN_MULTIPLE:
        raise CapitalError(f"Enter what came back, between {money(0)} and {money(principal * MAX_RETURN_MULTIPLE)}.")
    record = await _move(allocations, record, {"status": "settling", "returned_cents": returned_cents,
                                               "settle_note": " ".join((note or "").split())[:200],
                                               "settled_by": {"id": actor["id"], "email": actor.get("email", "")}},
                         expect=("deployed",))
    if record is None:
        raise CapitalError("This allocation was settled meanwhile.", 409)
    return await _finish_settle(record, actor)


async def _finish_settle(record: dict, actor: dict) -> dict:
    slug, principal, returned = record["pool"], record["principal_cents"], record["returned_cents"]
    lines = [line(acct(slug, "deployed"), -principal), line(acct(slug, "cash"), returned)]
    if returned > principal:
        lines.append(line(acct(slug, "income"), principal - returned))
    elif returned < principal:
        lines.append(line(acct(slug, "losses"), principal - returned))
    entry = await ledger.post("cpool_settle", lines,
                              memo=f"{record['program_label']} returned {money(returned)} on {money(principal)} to "
                                   f"{_SPECS[slug]['name']}",
                              refs={"pool": slug, "allocation_id": record["id"]},
                              idem=f"cpool:allocation:{record['id']}:settled")
    done = await _move(allocations, record, {
        "status": "settled", "settled_seq": entry["seq"], "settled_at": _now(),
        "income_cents": max(0, returned - principal), "loss_cents": max(0, principal - returned)},
        expect=("settling",)) or await allocations.get(record["id"])
    await audit.record(actor, "crypto_pool.settled", "crypto_pool_allocation", record["id"],
                       detail={"pool": slug, "principal_cents": principal, "returned_cents": returned})
    await process_queue(slug)  # capital came back: waiting withdrawals may now be paid
    return done


async def set_status(actor: dict, slug: str, status: str) -> dict:
    if status not in POOL_STATUSES:
        raise CapitalError("A pool is open or paused.")
    pool = await get_pool(slug)
    await _move(pools, pool["state"], {"status": status})
    await audit.record(actor, f"crypto_pool.{'opened' if status == 'open' else 'paused'}", "crypto_pool", slug,
                       detail={"status": status})
    return await get_pool(slug)


# ------------------------------------------------------------------------------------------------ operator: reading
async def _who(user_id: str, cache: dict) -> str:
    if user_id not in cache:
        cache[user_id] = ((await db.find_user_by_id(user_id)) or {}).get("email") or user_id
    return cache[user_id]


async def admin_overview() -> dict:
    await catch_up()
    bal = await ledger.balances()
    emails: dict[str, str] = {}
    out = []
    for slug in _SPECS:
        summary = await pool_summary(slug, bal)
        queue = await withdrawals.find({"pool": slug, "open": True}, limit=200, sort="requested_at", descending=False)
        recent = await withdrawals.find({"pool": slug, "open": False}, limit=20)
        out.append({
            **summary,
            "allocations": await allocations.find({"pool": slug}, limit=50),
            "queue": [{**w, "email": await _who(w["user_id"], emails)} for w in queue],
            "recentWithdrawals": [{**w, "email": await _who(w["user_id"], emails)} for w in recent],
            "payoutRecords": await payouts.find({"pool": slug}, limit=20),
            "holders": [{"userId": uid, "email": await _who(uid, emails), "shares": u / DISPLAY_SHARE_UNITS,
                         "valueCents": value_of(bal, slug, u)}
                        for uid, u in sorted(holders(bal, slug).items(), key=lambda kv: -kv[1])],
        })
    return {"pools": out, "checks": await integrity(bal), "dualControl": approvals.dual_control(),
            "settlement": ledger.SETTLEMENT}


async def integrity(bal: dict | None = None) -> list[dict]:
    """Sub-ledger checks the treasury's journal checks can't see: each pool balances on its own, what a pool owes
    matches the declared payouts not yet paid, and no pool's cash is short of what it owes."""
    bal = bal if bal is not None else await ledger.balances()
    unbalanced, owed_off, short, in_flight = [], [], [], []
    for slug in _SPECS:
        own = sum(v for a, v in (bal.get("USD") or {}).items() if a.startswith(f"cpool:{slug}:"))
        if own:
            unbalanced.append(slug)
        live = await payouts.find({"pool": slug, "live": True}, limit=5)
        if any(p["status"] in ("declaring", "paying") for p in live):
            in_flight.append(slug)  # mid-step: the records lag the ledger until the step finishes
            continue
        unpaid = sum(a["amount_cents"] for p in live if p["status"] == "pending_approval" for a in p["allocations"])
        if -ledger.usd(bal, acct(slug, "payable")) != unpaid:
            owed_off.append(slug)
        if ledger.usd(bal, acct(slug, "cash")) < 0 or liquid_cents(bal, slug) < 0:
            short.append(slug)
    return [
        {"key": "crypto_pools_balanced", "label": "Each crypto pool's own accounts balance", "ok": not unbalanced,
         "detail": "Every pool's accounts sum to zero; money crossing a pool's boundary goes through "
                   "clearing:cpool_funding." if not unbalanced else f"Out of balance: {', '.join(unbalanced)}."},
        {"key": "crypto_pools_payable", "label": "Declared payouts match what each pool owes", "ok": not owed_off,
         "detail": (f"A payout is being declared or paid in {', '.join(in_flight)}; the scheduled job finishes it."
                    if in_flight else "Each pool owes exactly its declared, unpaid payouts.") if not owed_off else
                   f"Payable doesn't match the declared payouts in: {', '.join(owed_off)}."},
        {"key": "crypto_pools_liquid", "label": "No crypto pool owes more than its cash", "ok": not short,
         "detail": "Every pool's cash covers its declared payouts." if not short else
                   f"Short of cash: {', '.join(short)}."},
    ]


# ------------------------------------------------------------------------------------------------------------- jobs
async def catch_up(user_id: str | None = None) -> dict:
    """Bring simulated time-based steps up to date before a read: count confirmations (the user's own, or everyone's)
    and pay any withdrawals whose notice period has ended. The scheduled job does the same every 15 minutes; doing it
    on reads keeps a demo moving without the background worker."""
    counts = await advance_pending(user_id)
    for slug in _SPECS:
        for k, v in (await process_queue(slug)).items():
            counts[k] = counts.get(k, 0) + v
    return counts


def _stale(record: dict) -> bool:
    return (records.now() - records.aware(record["updated_at"])).total_seconds() > STALE_SECONDS


async def run_jobs() -> dict:
    """Finish steps interrupted between their ledger post and their record update, credit confirmed deposits, complete
    sends, and pay due withdrawals. Safe to run any time and concurrently."""
    counts = {"poolStepsFinished": 0}
    for rec in await deposits.find({"status": "crediting"}, limit=500):
        if _stale(rec):
            await _credit_deposit(rec)
            counts["poolStepsFinished"] += 1
    for wd in await withdrawals.find({"status": "paying"}, limit=500):
        if _stale(wd):
            try:
                await _pay_withdrawal(wd)
            except _Liquidity:
                await _move(withdrawals, wd, {"status": "queued", "waiting_reason": "liquidity"}, expect=("paying",))
            counts["poolStepsFinished"] += 1
    for rec in await payouts.find({"status": "declaring"}, limit=100):
        if _stale(rec):
            # Interrupted before the holders were recorded: reverse the declaration rather than guess them.
            await _cancel_payout(rec, "Interrupted while being declared; declare it again.")
            counts["poolStepsFinished"] += 1
    for rec in await allocations.find({"status": {"$in": ["deploying", "settling"]}}, limit=100):
        if not _stale(rec):
            continue
        if rec["status"] == "settling":
            await _finish_settle(rec, SYSTEM)
        elif entry := await ledger.find_by_idem(f"cpool:allocation:{rec['id']}:deployed"):
            await _move(allocations, rec, {"status": "deployed", "deployed_seq": entry["seq"],
                                           "deployed_at": _now()}, expect=("deploying",))
        else:
            await _move(allocations, rec, {"status": "failed", "reason": "Interrupted before it was recorded."},
                        expect=("deploying",))
        counts["poolStepsFinished"] += 1
    counts.update(await catch_up())
    return counts


async def deletion_blockers(user_id: str) -> list[str]:
    """Why the account can't be deleted yet: it still holds pool shares or has money in flight."""
    bal = await ledger.balances()
    out = []
    held = [s for s in _SPECS if units(bal, holder(s, user_id)) > 0]
    if held:
        out.append(f"You still hold shares in {len(held)} simulated crypto pool(s). Withdraw them first.")
    waiting = [w for w in await withdrawals.find({"user_id": user_id}, limit=200)
               if w["status"] in OPEN_WITHDRAWAL + ("sending",)]
    waiting += [d for d in await deposits.find({"user_id": user_id}, limit=200)
                if d["status"] in ("confirming", "crediting")]
    if waiting:
        out.append(f"{len(waiting)} simulated crypto-pool deposit(s) or withdrawal(s) are still in progress.")
    return out
