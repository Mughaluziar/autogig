"""Savings automation: set aside part of every verified payment into pockets (emergency, long-term, tax) at a bank partner.
SIMULATED: the sandbox bank holds nothing.

AutoGig never holds these funds. The bank partner does; the `savings` fund of the protection ledger is a memorandum that
mirrors what the partner confirmed, for reconciliation (savings:held:<pocket>:<user> against savings:member:<pocket>:<user>).
Savings never pay premiums, grants or advances, and are never lent or invested by AutoGig.

  link      after the savings disclosure and data-sharing consent, the bank partner opens the account. Income that was
            already verified before linking is never swept (a baseline of its references is kept)
  rules     a share of each payment per pocket, in basis points (0-30% each, 50% in total), or paused
  sweep     each new verified payment (earnings.verified_items) is split by the rules; one transfer per (payment, pocket)
            is enforced by a unique index, so a payment is never swept twice
  move      a one-off deposit, or a withdrawal at any time: it is the member's money (a withdrawal can't exceed the pocket)
"""
from .. import records
from ..compliance import audit
from ..compliance.permissions import SYSTEM
from . import catalog, consents, earnings, ledger, store
from .partners import registry
from .partners.base import PartnerRefused, PartnerUnavailable

BANK = "sandbox_bank"
DISCLOSURE = "disclosure:savings"
BPS = 10_000
MAX_POCKET_BPS, MAX_TOTAL_BPS = 3_000, 5_000
MIN_TRANSFER = 1_00
MAX_MANUAL = 50_000_00
DEFAULT_RULES = {"emergency": 500, "long_term": 0, "tax": 0}
TAX_GUIDE = ("Many US freelancers set aside 25-30% of income for federal and state taxes. That is a common rule of thumb, "
             "not tax advice: a tax professional can tell you your own number.")


class SavingsError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _held(pocket: str, user_id: str) -> str:
    return f"savings:held:{pocket}:{user_id}"


def _member(pocket: str, user_id: str) -> str:
    return f"savings:member:{pocket}:{user_id}"


async def account(user_id: str) -> dict | None:
    return await store.savings_accounts.find_one({"user_id": user_id, "live": True})


def validate_rules(rules: dict) -> dict:
    out = {}
    for pocket in catalog.POCKETS:
        value = rules.get(pocket, 0)
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= MAX_POCKET_BPS:
            raise SavingsError(f"Each pocket takes 0% to {MAX_POCKET_BPS / 100:g}% of a payment.", 422)
        out[pocket] = value
    if set(rules) - set(catalog.POCKETS):
        raise SavingsError("Unknown pocket.", 422)
    if sum(out.values()) > MAX_TOTAL_BPS:
        raise SavingsError(f"All pockets together take at most {MAX_TOTAL_BPS / 100:g}% of a payment.", 422)
    return out


async def link(user: dict, idem: str) -> dict:
    existing = await account(user["id"])
    if existing:
        return existing
    await consents.require(user["id"], DISCLOSURE, f"data_sharing:{BANK}")
    partner, adapter = await registry.for_capability(BANK, "bank")
    try:
        result = await registry.call(partner, "open_account", lambda: adapter.open_account({"user_id": user["id"]}, idem),
                                     idem=f"{user['id']}:{idem}", user_id=user["id"])
    except (PartnerRefused, PartnerUnavailable) as exc:
        raise SavingsError(f"The bank partner couldn't open the account: {exc}", 503)
    baseline = sorted(i["ref"] for i in await earnings.verified_items(user["id"]))[-5000:]
    try:
        row = await store.savings_accounts.insert({
            "user_id": user["id"], "partner": BANK, "account_ref": result["reference"], "live": True, "paused": False,
            "rules": dict(DEFAULT_RULES), "baseline_refs": baseline, "settlement": "simulated"})
    except records.Conflict:
        return await account(user["id"])
    await audit.record(user, "savings.linked", "savings_account", row["id"], user_id=user["id"], detail={"partner": BANK})
    return row


async def set_rules(user: dict, rules: dict, paused: bool | None = None) -> dict:
    row = await account(user["id"])
    if row is None:
        raise SavingsError("Link a savings account first.", 404)
    fields = {"rules": validate_rules(rules)}
    if paused is not None:
        fields["paused"] = bool(paused)
    out = await store.savings_accounts.update(row["id"], fields, expect_version=row["version"])
    if out is None:
        raise SavingsError("Your savings settings changed meanwhile. Try again.", 409)
    await audit.record(user, "savings.rules_set", "savings_account", row["id"], user_id=user["id"],
                       detail={"rules": fields["rules"], "paused": out["paused"]})
    return out


async def _transfer(row: dict, pocket: str, amount: int, direction: str, source: str, actor: dict) -> dict:
    """One transfer at the bank partner, then its memorandum entry. Unique per (member, source, pocket)."""
    user_id = row["user_id"]
    try:
        rec = await store.savings_transfers.insert({
            "user_id": user_id, "source": source, "pocket": pocket, "amount_cents": amount, "direction": direction,
            "status": "pending", "partner": row["partner"], "settlement": "simulated"})
    except records.Conflict:
        return await store.savings_transfers.find_one({"user_id": user_id, "source": source, "pocket": pocket})
    if direction == "out":
        bal = await ledger.balances()
        if ledger.balance(bal, _held(pocket, user_id)) < amount:
            await store.savings_transfers.update(rec["id"], {"status": "refused", "error": "More than the pocket holds."},
                                                 expect_version=rec["version"])
            raise SavingsError("You can withdraw up to what the pocket holds.", 422)
    partner, adapter = await registry.for_capability(row["partner"], "bank")
    try:
        result = await registry.call(partner, "transfer", lambda: adapter.transfer(row["account_ref"], pocket, amount, direction,
                                                                                  rec["id"]),
                                     idem=rec["id"], user_id=user_id)
    except (PartnerRefused, PartnerUnavailable) as exc:
        await store.savings_transfers.update(rec["id"], {"status": "failed", "error": str(exc)[:300]}, expect_version=rec["version"])
        raise SavingsError(f"The bank partner couldn't make the transfer: {exc}", 503)
    sign = 1 if direction == "in" else -1
    await ledger.post("savings", f"savings_{direction}", [ledger.line(_held(pocket, user_id), sign * amount),
                                                          ledger.line(_member(pocket, user_id), -sign * amount)],
                      memo=f"Savings {'deposit to' if direction == 'in' else 'withdrawal from'} {pocket} (bank partner memo)",
                      refs={"user_id": user_id, "transfer_id": rec["id"], "partner_ref": result["reference"]},
                      idem=f"savings:{rec['id']}", check=ledger.require_non_negative(_held(pocket, user_id)))
    out = await store.savings_transfers.update(rec["id"], {"status": "settled", "partner_ref": result["reference"]},
                                               expect_version=rec["version"])
    await audit.record(actor, f"savings.{direction}", "savings_transfer", rec["id"], user_id=user_id,
                       detail={"pocket": pocket, "amount_cents": amount, "source": source.split(":")[0]})
    return out or rec


async def move(user: dict, pocket: str, amount: int, direction: str, idem: str) -> dict:
    if pocket not in catalog.POCKETS or direction not in ("in", "out"):
        raise SavingsError("Choose a pocket and a direction.", 422)
    if not MIN_TRANSFER <= amount <= MAX_MANUAL:
        raise SavingsError("Enter an amount between $1 and $50,000.", 422)
    row = await account(user["id"])
    if row is None:
        raise SavingsError("Link a savings account first.", 404)
    return await _transfer(row, pocket, amount, direction, f"manual:{idem}", user)


async def sweep(user_id: str) -> dict:
    """Split each new verified payment by the member's rules. Safe to run any number of times."""
    row = await account(user_id)
    if row is None or row.get("paused"):
        return {"swept": 0}
    baseline = set(row.get("baseline_refs") or [])
    count = 0
    for item in await earnings.verified_items(user_id):
        if item["ref"] in baseline:
            continue
        for pocket, bps in row["rules"].items():
            amount = item["cents"] * bps // BPS
            if amount < MIN_TRANSFER:
                continue
            done = await store.savings_transfers.find_one({"user_id": user_id, "source": f"income:{item['ref']}", "pocket": pocket})
            if done:
                continue
            try:
                await _transfer(row, pocket, amount, "in", f"income:{item['ref']}", SYSTEM)
                count += 1
            except SavingsError:
                pass                                     # the next pass retries a failed partner call
    return {"swept": count}


async def summary(user_id: str) -> dict:
    row = await account(user_id)
    bal = await ledger.balances()
    pockets = {p: ledger.balance(bal, _held(p, user_id)) for p in catalog.POCKETS}
    transfers = await store.savings_transfers.find({"user_id": user_id}, limit=50)
    return {"linked": row is not None, "partner": (row or {}).get("partner"), "paused": (row or {}).get("paused", False),
            "rules": (row or {}).get("rules") or dict(DEFAULT_RULES), "pocketsCents": pockets,
            "totalCents": sum(pockets.values()), "transfers": transfers, "taxGuide": TAX_GUIDE,
            "custody": "Held by the bank partner, not by AutoGig.", "settlement": "simulated", "notice": catalog.SIMULATED}


async def run_jobs() -> dict:
    swept = 0
    for row in await store.savings_accounts.find({"live": True, "paused": False}, limit=5000):
        try:
            swept += (await sweep(row["user_id"]))["swept"]
        except Exception:  # pragma: no cover - one member mustn't stop the pass
            pass
    return {"savingsSwept": swept}
