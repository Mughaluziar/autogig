"""Segregated fund ledger for the Protection & Benefits Center. SIMULATED SETTLEMENT.

Why a separate ledger: insurance premiums held for carriers, platform-funded assistance, member savings held by a bank
partner and AutoGig's own protection revenue are different legal arrangements. The blueprint requires that they are never
confused or used for each other, and never used as lending or investment capital. Lending capital (bridge:*) and
investments (cpool:*) stay in the capital ledger; this ledger has no account that can reach them.

Rules enforced on every post
  * an entry belongs to exactly one fund, and every line's account starts with "<fund>:" (fund purity). Moving value from
    one fund to another is impossible by construction, not by convention;
  * lines are integer cents and sum to zero (double entry); a `check` runs on the post-entry balances inside the
    serialised section (for example "assistance cash never goes below zero", which is how a program budget is enforced);
  * an idempotency key makes a retried post return the original entry;
  * entries are append-only and hash-chained (each carries the previous entry's hash), so editing, deleting or reordering
    a stored entry is detected by verify().

Concurrency is the capital ledger's scheme: an entry claims _id = head.seq + 1 through the unique _id, a loser re-reads and
re-validates, and a cached head is repaired by replaying entries it missed. `at` is a fixed-width UTC string so the hash
survives MongoDB's millisecond datetime truncation.

Funds and their accounts (debit positive)
  premiums    premiums:trust_cash                   premiums collected for carriers (agency-bill partners only)
              premiums:payable:<partner>            owed to the carrier until remitted
  assistance  assistance:month:<YYYY-MM>            grants approved that month (budget counter; offset by month_offset)
              assistance:cash                       the program's approved, unspent budget
              assistance:funding                    budget allocations approved by finance (credit)
              assistance:reserved                   approved grants not yet paid
              assistance:grants_paid                grants paid out (expense)
  savings     savings:held:<pocket>:<user>          a member's balance HELD BY THE BANK PARTNER (memorandum only)
              savings:member:<pocket>:<user>        the member's claim on it (credit). AutoGig never holds these funds
  operations  operations:cash                       protection revenue and spend (commissions in, sponsored premiums out)
              operations:commission_income          commissions received from carriers (credit)
              operations:sponsored_premiums         platform-paid sponsored coverage (expense)
              operations:funding                    platform money put into protection operations (credit)
"""
import hashlib
import json
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError

from .. import db

SETTLEMENT = "simulated"
JOURNAL, HEAD = "protection_journal", "protection_head"
GENESIS = "0" * 64
_MAX_RETRIES = 16

FUNDS: dict[str, dict] = {
    "premiums": {"label": "Insurance premiums held for carriers", "custody": "trust",
                 "note": "Only for partners that bill through AutoGig (agency bill). Remitted to the carrier; never "
                         "AutoGig's money and never used for anything else."},
    "assistance": {"label": "Emergency assistance program", "custody": "platform_program",
                   "note": "A board-approved budget for grants. Not insurance and not a promise to any member."},
    "savings": {"label": "Member savings held by the bank partner", "custody": "partner_memo",
                "note": "Mirrors balances the bank partner reports, for reconciliation. AutoGig holds no deposits."},
    "operations": {"label": "Protection operations", "custody": "platform",
                   "note": "Commissions received and platform-paid sponsored coverage. Separate from premiums."},
}
# Programs that are NOT in this ledger, listed so reports show where each kind of money lives.
ELSEWHERE = {
    "lending": {"label": "Safety Net lending capital", "ledger": "capital", "prefix": "bridge:"},
    "project_credit": {"label": "Project credit capital", "ledger": "capital", "prefix": "credit:"},
    "investments": {"label": "Crypto investment pools", "ledger": "capital", "prefix": "cpool:"},
}

_mem_journal: list[dict] = []
_mem_head: dict = {"seq": 0, "balances": {}, "hash": GENESIS}


class LedgerRejected(Exception):
    """An entry would break an invariant (an overdrawn budget, a mixed-fund entry)."""


def reset_memory() -> None:
    _mem_journal.clear()
    _mem_head.clear()
    _mem_head.update({"seq": 0, "balances": {}, "hash": GENESIS})


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def line(account: str, amount: int) -> dict:
    if not isinstance(amount, int) or isinstance(amount, bool):
        raise TypeError("Ledger amounts must be integer cents.")
    return {"account": account, "amount": amount}


def fund_of(account: str) -> str:
    return account.split(":", 1)[0]


def validate(fund: str, lines: list[dict]) -> None:
    if fund not in FUNDS:
        raise ValueError(f"Unknown fund {fund!r}.")
    if not lines:
        raise ValueError("An entry needs at least two lines.")
    total = 0
    for item in lines:
        if not isinstance(item.get("amount"), int) or isinstance(item.get("amount"), bool):
            raise TypeError("Ledger amounts must be integer cents.")
        account = str(item.get("account") or "")
        if fund_of(account) != fund or account.count(":") < 1:
            raise LedgerRejected(f"Account {account!r} is outside the {fund} fund: one entry can never touch two funds.")
        total += item["amount"]
    if total != 0:
        raise ValueError(f"Unbalanced entry: lines sum to {total}.")


def _apply(balances: dict, lines: list[dict]) -> dict:
    out = deepcopy(balances)
    for item in lines:
        out[item["account"]] = out.get(item["account"], 0) + item["amount"]
    return out


def _canonical(entry: dict) -> bytes:
    body = {k: entry[k] for k in ("seq", "at", "fund", "kind", "memo", "lines", "refs", "idem", "settlement", "prev_hash")}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode()


def entry_hash(entry: dict) -> str:
    return hashlib.sha256(_canonical(entry)).hexdigest()


async def ensure_indexes() -> None:
    if not db.enabled():
        return
    mdb = db._get_db()
    await mdb[JOURNAL].create_index("idem", unique=True, partialFilterExpression={"idem": {"$type": "string"}})
    await mdb[JOURNAL].create_index([("refs.user_id", ASCENDING), ("_id", ASCENDING)])
    await mdb[JOURNAL].create_index([("fund", ASCENDING), ("_id", ASCENDING)])


def _public(doc: dict | None) -> dict | None:
    if doc is None:
        return None
    return {k: v for k, v in deepcopy(doc).items() if k != "_id"}


async def _head() -> dict:
    if not db.enabled():
        return deepcopy(_mem_head)
    mdb = db._get_db()
    head = await mdb[HEAD].find_one({"_id": "head"}) or {"seq": 0, "balances": {}, "hash": GENESIS}
    missing = [e async for e in mdb[JOURNAL].find({"_id": {"$gt": head["seq"]}}).sort("_id", ASCENDING)]
    if not missing:
        return {"seq": head["seq"], "balances": head.get("balances") or {}, "hash": head.get("hash") or GENESIS}
    balances = head.get("balances") or {}
    for entry in missing:
        balances = _apply(balances, entry["lines"])
    seq, last_hash = missing[-1]["_id"], missing[-1]["hash"]
    await mdb[HEAD].update_one({"_id": "head"}, {"$max": {"seq": 0}}, upsert=True)
    await mdb[HEAD].update_one({"_id": "head", "seq": {"$lt": seq}},
                               {"$set": {"seq": seq, "balances": balances, "hash": last_hash}})
    return {"seq": seq, "balances": balances, "hash": last_hash}


async def balances() -> dict:
    return (await _head())["balances"]


def balance(bal: dict, account: str) -> int:
    return int(bal.get(account, 0))


async def find_by_idem(idem: str) -> dict | None:
    if not db.enabled():
        return deepcopy(next((e for e in _mem_journal if e.get("idem") == idem), None))
    return _public(await db._get_db()[JOURNAL].find_one({"idem": idem}))


async def post(fund: str, kind: str, lines, *, memo: str, refs: dict | None = None, idem: str | None = None,
               check=None) -> dict:
    """Append one balanced, single-fund entry. `lines` may be a function of the current balances (evaluated inside the
    serialised section). `check(balances_after)` may raise LedgerRejected. A repeated `idem` returns the first entry."""
    if not callable(lines):
        validate(fund, lines)
    if idem:
        existing = await find_by_idem(idem)
        if existing:
            if existing["fund"] != fund:
                raise LedgerRejected("This idempotency key belongs to another fund's entry.")
            return existing
    build = lines if callable(lines) else (lambda _bal: lines)
    for _ in range(_MAX_RETRIES):
        head = await _head()
        lines_now = build(head["balances"])
        validate(fund, lines_now)
        after = _apply(head["balances"], lines_now)
        if check is not None:
            check(after)
        entry = {"seq": head["seq"] + 1, "at": _stamp(), "fund": fund, "kind": kind[:60], "memo": memo[:300],
                 "lines": lines_now, "refs": refs or {}, "idem": idem, "settlement": SETTLEMENT,
                 "prev_hash": head["hash"]}
        entry["hash"] = entry_hash(entry)
        if not db.enabled():
            if _mem_head["seq"] != head["seq"]:
                continue
            _mem_journal.append(deepcopy(entry))
            _mem_head.update({"seq": entry["seq"], "balances": after, "hash": entry["hash"]})
            return deepcopy(entry)
        mdb = db._get_db()
        try:
            await mdb[JOURNAL].insert_one({"_id": entry["seq"], **entry})
        except DuplicateKeyError:
            if idem:
                existing = await find_by_idem(idem)
                if existing:
                    return existing
            continue
        await mdb[HEAD].update_one({"_id": "head"}, {"$max": {"seq": 0}}, upsert=True)
        await mdb[HEAD].update_one({"_id": "head", "seq": head["seq"]},
                                   {"$set": {"seq": entry["seq"], "balances": after, "hash": entry["hash"]}})
        return entry
    raise LedgerRejected("The protection ledger is busy; try again.")


def require_non_negative(*accounts: str):
    def check(after: dict) -> None:
        for account in accounts:
            if int(after.get(account, 0)) < 0:
                raise LedgerRejected(f"Insufficient balance in {account}.")
    return check


async def journal(*, fund: str | None = None, user_id: str | None = None, limit: int | None = None):
    """Entries oldest first (read-only), optionally one fund's or one member's."""
    if not db.enabled():
        rows = [e for e in _mem_journal if (fund is None or e["fund"] == fund)
                and (user_id is None or (e.get("refs") or {}).get("user_id") == user_id)]
        for entry in (rows if limit is None else rows[-limit:]):
            yield deepcopy(entry)
        return
    query: dict = {}
    if fund:
        query["fund"] = fund
    if user_id:
        query["refs.user_id"] = user_id
    if limit is not None:
        # The newest `limit` entries, still yielded oldest first (as the in-memory path does).
        newest = await db._get_db()[JOURNAL].find(query).sort("_id", DESCENDING).limit(max(0, int(limit))).to_list(None)
        for doc in reversed(newest):
            yield _public(doc)
        return
    cursor = db._get_db()[JOURNAL].find(query).sort("_id", ASCENDING)
    async for doc in cursor:
        yield _public(doc)


async def verify() -> dict:
    """Full replay: hash chain, contiguity, per-entry balance, fund purity, and replay == cached head."""
    expected_prev, seq, count, problems = GENESIS, 0, 0, []
    replayed: dict = {}
    async for entry in journal():
        count += 1
        seq += 1
        if entry["seq"] != seq:
            problems.append(f"sequence gap before #{entry['seq']}")
            seq = entry["seq"]
        if entry.get("prev_hash") != expected_prev:
            problems.append(f"#{entry['seq']} does not chain to the previous entry")
        if entry_hash(entry) != entry.get("hash"):
            problems.append(f"#{entry['seq']} was altered (hash mismatch)")
        try:
            validate(entry["fund"], entry["lines"])
        except (ValueError, TypeError, LedgerRejected) as exc:
            problems.append(f"#{entry['seq']}: {exc}")
        replayed = _apply(replayed, entry["lines"])
        expected_prev = entry.get("hash")
        if len(problems) >= 20:
            break
    head = await _head()
    differ = sorted(a for a in set(replayed) | set(head["balances"])
                    if int(replayed.get(a, 0)) != int(head["balances"].get(a, 0)))
    if differ and not problems:
        problems.append(f"{len(differ)} cached balance(s) differ from a replay")
    return {"ok": not problems, "entries": count, "headSeq": head["seq"], "problems": problems[:20]}


def fund_totals(bal: dict) -> dict[str, dict[str, int]]:
    """Balances grouped by fund, with customer-specific accounts (anything with an id part) aggregated."""
    out: dict[str, dict[str, int]] = defaultdict(dict)
    for account, amount in bal.items():
        fund = fund_of(account)
        parts = account.split(":")
        key = ":".join(parts[:2]) if fund in ("premiums", "assistance", "operations") else ":".join(parts[:3])
        if fund == "savings":
            key = f"savings:{parts[1]}:{parts[2]}" if len(parts) >= 3 else account
        out[fund][key] = out[fund].get(key, 0) + int(amount)
    return {f: dict(sorted(v.items())) for f, v in sorted(out.items())}
