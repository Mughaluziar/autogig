"""Outbox of provider operations: the money movements a payment partner has to execute.

Product code posts to the ledger first (the ledger is the record of what the platform owes and holds), then enqueues
the operation that settles it with the partner. `enqueue` is idempotent on `idem_key`, so a retried request or a
reconcile pass never creates a second transfer. Dispatch is separate and safe to run from several workers: an
operation is claimed with a compare-and-set and a lease, and a claim whose worker died is picked up again after the
lease runs out (the adapter is idempotent on idem_key, so a re-send can't pay twice).

  queued -> submitting -> submitted -> settled | failed | returned
                       -> settled (partner settled at once)
                       -> queued   (retryable error; backoff 1m, 5m, 30m, 2h, 12h)
                       -> failed   (permanent error, or attempts exhausted: raises a high risk flag)
  queued -> cancelled  (the money went elsewhere before dispatch, e.g. an early payment taken into the balance)

Webhooks (webhooks.py) move submitted operations to settled / failed, and settled ones to returned (an ACH return).

Final statuses have effects on the product record (on_final, retried by dispatch_due until done):
  bank_transfer      capital/banking.on_operation: settle, reverse or return the member's deposit / withdrawal
  advance, claim     a failed or returned payout is credited to the member's AutoGig balance and they're notified
                     (clearing:payout_returns); a reversed payout can't be retried, so it can't be paid twice
  coverage           premium collections activate or suspend cover (capital/service.py)
"""
from datetime import timedelta

from .. import records
from ..compliance import audit, risk
from ..compliance.permissions import SYSTEM
from ..records import Unique
from . import registry
from .base import RailResult

KINDS = ("payout", "collection")
STATUSES = ("queued", "submitting", "submitted", "settled", "failed", "returned", "cancelled")
BACKOFF_MINUTES = (1, 5, 30, 120, 720)
MAX_ATTEMPTS = len(BACKOFF_MINUTES) + 1
LEASE_MINUTES = 5

operations = records.collection(
    "provider_operations",
    uniques=[Unique(("idem_key",), "one_operation_per_key", "This operation was already recorded.")],
    indexes=[[("status", 1), ("next_attempt_at", 1)], [("subject.id", 1)], [("provider_ref", 1)],
             [("user_id", 1), ("created_at", -1)]],
)


class OutboxError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


async def enqueue(kind: str, *, amount_cents: int, subject_type: str, subject_id: str, user_id: str | None,
                  destination: dict, idem_key: str, ledger_seq: int | None = None, memo: str = "",
                  currency: str = "USD") -> dict:
    if kind not in KINDS:
        raise ValueError(f"Unknown operation kind {kind}")
    if not isinstance(amount_cents, int) or amount_cents <= 0:
        raise ValueError("Operations move a positive whole number of cents.")
    existing = await operations.find_one({"idem_key": idem_key})
    if existing:
        return existing
    try:
        provider = registry.rails().name
    except registry.ProviderUnavailable as exc:
        provider = f"unavailable: {exc}"[:80]
    try:
        op = await operations.insert({
            "kind": kind, "amount_cents": amount_cents, "currency": currency, "user_id": user_id,
            "subject": {"type": subject_type, "id": subject_id}, "destination": audit.redact(destination),
            "idem_key": idem_key, "ledger_seq": ledger_seq, "memo": memo[:200], "provider": provider,
            "status": "queued", "attempts": 0, "next_attempt_at": records.now(), "lease_until": None,
            "provider_ref": None, "last_error": "", "history": [{"status": "queued", "at": records.now()}],
        })
    except records.Conflict:
        return await operations.find_one({"idem_key": idem_key})
    await audit.record(SYSTEM, f"provider.{kind}_queued", "provider_operation", op["id"], user_id=user_id,
                       detail={"amount_cents": amount_cents, "subject": f"{subject_type}:{subject_id}",
                               "provider": provider, "ledger_seq": ledger_seq})
    return op


EFFECT_STATUSES = ("settled", "failed", "returned")


async def _move(op: dict, status: str, **fields) -> dict | None:
    if status in EFFECT_STATUSES:
        fields.setdefault("effects_pending", True)    # on_final() clears it once the product record caught up
    history = (op.get("history") or [])[-30:] + [{"status": status, "at": records.now(),
                                                  **({"error": fields["last_error"]} if fields.get("last_error") else {})}]
    return await operations.update(op["id"], {"status": status, "history": history, **fields},
                                   expect_version=op["version"])


async def cancel(idem_key: str, reason: str) -> bool:
    """Cancel a queued operation. False when there's none, or it already went to the partner."""
    for _ in range(4):
        op = await operations.find_one({"idem_key": idem_key})
        if op is None:
            return True
        if op["status"] == "cancelled":
            return True
        if op["status"] != "queued":
            return False
        if await _move(op, "cancelled", cancel_reason=reason[:200]):
            await audit.record(SYSTEM, "provider.operation_cancelled", "provider_operation", op["id"],
                               user_id=op.get("user_id"), detail={"reason": reason})
            return True
    return False


async def _claim(op: dict) -> dict | None:
    return await _move(op, "submitting", attempts=op.get("attempts", 0) + 1,
                       lease_until=records.now() + timedelta(minutes=LEASE_MINUTES))


async def _record(op: dict, result: RailResult) -> dict:
    if result.status in ("settled", "submitted"):
        op = await _move(op, result.status, provider_ref=result.reference or op.get("provider_ref"), lease_until=None,
                         last_error="", **({"settled_at": records.now()} if result.status == "settled" else {})) or op
        await audit.record(SYSTEM, f"provider.operation_{result.status}", "provider_operation", op["id"],
                           user_id=op.get("user_id"), detail={"reference": result.reference})
        if result.status == "settled" and op["kind"] == "collection" and op["subject"]["type"] == "coverage":
            from ..capital.service import activate_settled_cover
            await activate_settled_cover(op["subject"]["id"])
        if result.status == "settled":
            op = await on_final(op)
        return op
    attempts = op.get("attempts", 0)
    if result.retryable and attempts < MAX_ATTEMPTS:
        wait = BACKOFF_MINUTES[min(attempts - 1, len(BACKOFF_MINUTES) - 1)]
        return await _move(op, "queued", lease_until=None, last_error=result.error[:300],
                           next_attempt_at=records.now() + timedelta(minutes=wait)) or op
    op = await _move(op, "failed", lease_until=None, last_error=result.error[:300], failed_at=records.now()) or op
    await audit.record(SYSTEM, "provider.operation_failed", "provider_operation", op["id"], user_id=op.get("user_id"),
                       detail={"error": result.error, "attempts": attempts})
    await risk.raise_flag("provider.operation_failed", user_id=op.get("user_id"), subject_type="provider_operation",
                          subject_id=op["id"], detail={"kind": op["kind"], "amount_cents": op["amount_cents"],
                                                       "error": result.error})
    return await on_final(op)


async def dispatch_due(limit: int = 50) -> dict:
    counts = {"dispatched": 0, "settled": 0, "submitted": 0, "retrying": 0, "failed": 0, "leasesRecovered": 0}
    now = records.now()
    from ..capital.service import activate_settled_cover, suspend_returned_cover
    for settled in await operations.find({"status": "settled", "kind": "collection", "subject.type": "coverage"}, limit=limit):
        await activate_settled_cover(settled["subject"]["id"])
    for returned in await operations.find({"status": "returned", "kind": "collection", "subject.type": "coverage"}, limit=limit):
        await suspend_returned_cover(returned["subject"]["id"])
    for pending in await operations.find({"effects_pending": True}, limit=limit):
        await on_final(pending)
    for stale in await operations.find({"status": "submitting", "lease_until": {"$lte": now}}, limit=limit):
        if await _move(stale, "queued", lease_until=None, next_attempt_at=now):
            counts["leasesRecovered"] += 1
    try:
        adapter = registry.rails()
    except registry.ProviderUnavailable:
        return {**counts, "blocked": True}
    for op in await operations.find({"status": "queued", "next_attempt_at": {"$lte": now}}, limit=limit,
                                    sort="next_attempt_at", descending=False):
        if op["kind"] == "payout" and op["subject"]["type"] == "claim" and await has_returned_premium():
            continue  # no new protection settlement while the fund balance is under review
        claimed = await _claim(op)
        if claimed is None:
            continue  # another worker took it
        try:
            result = await adapter.submit(claimed)
        except Exception as exc:  # the adapter is the boundary to someone else's system
            result = RailResult("failed", error=f"{type(exc).__name__}: {exc}"[:300], retryable=True)
        done = await _record(claimed, result)
        counts["dispatched"] += 1
        key = {"settled": "settled", "submitted": "submitted", "failed": "failed"}.get(done["status"], "retrying")
        counts[key] += 1
    return counts


async def apply_event(event_type: str, reference: str, data: dict, *, provider: str | None = None) -> dict | None:
    """operation.settled / operation.failed / operation.returned from the partner's webhook."""
    op = await operations.find_one({"provider_ref": reference, **({"provider": provider} if provider else {})})
    if op is None:
        return None
    if event_type == "operation.settled" and op["status"] in ("submitted", "submitting"):
        return await _record(op, RailResult("settled", reference))
    if event_type == "operation.failed" and op["status"] in ("submitted", "submitting"):
        return await _record({**op, "attempts": MAX_ATTEMPTS},
                             RailResult("failed", reference, error=str(data.get("reason") or "Failed at the bank")))
    if event_type == "operation.returned" and op["status"] == "settled":
        op = await _move(op, "returned", return_reason=str(data.get("reason") or "")[:200], returned_at=records.now()) or op
        if op["status"] == "returned" and op["kind"] == "collection" and op["subject"]["type"] == "coverage":
            from ..capital.service import suspend_returned_cover
            await suspend_returned_cover(op["subject"]["id"])
        await audit.record(SYSTEM, "provider.operation_returned", "provider_operation", op["id"],
                           user_id=op.get("user_id"), detail={"reason": data.get("reason")})
        await risk.raise_flag("provider.operation_returned", user_id=op.get("user_id"), subject_type="provider_operation",
                              subject_id=op["id"], detail={"amount_cents": op["amount_cents"],
                                                           "reason": data.get("reason")})
        return await on_final(op)
    return op  # out-of-order or repeated: the operation is already past that state


PAYOUT_RETURNS = "clearing:payout_returns"   # carries the other side of payouts credited back to a member's balance


async def on_final(op: dict) -> dict:
    """What a settled, failed or returned operation means for the product record and the member. Idempotent (fixed
    ledger keys, checked statuses) and retried by dispatch_due until it succeeds (`effects_pending`)."""
    if op.get("status") not in EFFECT_STATUSES or op.get("effects_pending") is False:
        return op
    subject = op.get("subject") or {}
    try:
        if subject.get("type") == "bank_transfer":
            from ..capital import banking
            await banking.on_operation(op)
        elif op["kind"] == "payout" and op["status"] in ("failed", "returned") and subject.get("type") in REVERSIBLE:
            op = await _reverse_payout(op)
    except Exception as exc:  # the next dispatch pass retries; never lose the partner's answer
        import logging
        logging.getLogger("autopilot.outbox").error("outbox effects failed for %s (%s)", op["id"], type(exc).__name__)
        return op
    for _ in range(4):
        current = await operations.get(op["id"])
        if current is None or current.get("effects_pending") is not True:
            return current or op
        fields = {"effects_pending": False}
        if subject.get("type") == "bank_transfer" and current["status"] in ("failed", "returned") \
                and not current.get("reversed_at"):
            fields["reversed_at"] = records.now()        # the hold went back to the balance: never send it again
        done = await operations.update(op["id"], fields, expect_version=current["version"])
        if done:
            return done
    return op


REVERSIBLE = ("advance", "claim")
_SUBJECT_LABEL = {"advance": "early payment", "claim": "protection claim payout"}


async def _reverse_payout(op: dict) -> dict:
    """A payout to the member's bank failed or came back: the platform still owes them the money, so it's credited to
    their AutoGig USD balance (from where they can withdraw to a corrected account) and they're told. Once reversed,
    the operation can't be retried (retry() refuses), so the money can never be paid twice."""
    from ..capital import ledger, market
    from ..capital.ledger import line
    user_id, amount = op.get("user_id"), op["amount_cents"]
    if not user_id:
        return op
    label = _SUBJECT_LABEL.get(op["subject"]["type"], "payout")
    entry = await ledger.post("payout_reversal", [line(PAYOUT_RETURNS, -amount), line(market.wallet(user_id), amount)],
                              memo=f"Your {label} of ${amount / 100:,.2f} couldn't reach your bank: added to your balance",
                              refs={"user_id": user_id, "operation_id": op["id"], op["subject"]["type"] + "_id": op["subject"]["id"]},
                              idem=f"outbox:{op['id']}:reversal")
    for _ in range(4):
        current = await operations.get(op["id"])
        if current.get("reversed_at"):
            return current
        moved = await operations.update(op["id"], {"reversed_at": records.now(), "reversal_seq": entry["seq"]},
                                        expect_version=current["version"])
        if moved:
            await audit.record(SYSTEM, "provider.payout_reversed", "provider_operation", op["id"], user_id=user_id,
                               detail={"amount_cents": amount, "ledger_seq": entry["seq"], "status": op["status"]})
            try:
                from .. import repo
                await repo.notify(user_id, "Payout couldn't reach your bank",
                                  f"Your {label} of ${amount / 100:,.2f} was {op['status']} by the bank, so we added it to "
                                  "your AutoGig balance. Check your bank account details, then withdraw it. (Simulated.)",
                                  "warning")
            except Exception:  # pragma: no cover - notifications are best effort
                pass
            return moved
    return op


async def dispatch_one(idem_key: str) -> dict | None:
    """Send one queued operation now (the request that created it waits for the answer, as with the simulated rail).
    Leaves it queued for dispatch_due if no adapter is available or another worker has it."""
    op = await operations.find_one({"idem_key": idem_key})
    if op is None or op["status"] != "queued":
        return op
    try:
        adapter = registry.rails()
    except registry.ProviderUnavailable:
        return op
    claimed = await _claim(op)
    if claimed is None:
        return await operations.find_one({"idem_key": idem_key})
    try:
        result = await adapter.submit(claimed)
    except Exception as exc:
        result = RailResult("failed", error=f"{type(exc).__name__}: {exc}"[:300], retryable=True)
    return await _record(claimed, result)


async def has_returned_premium() -> bool:
    """An unresolved return makes the protection fund balance unreliable for payouts."""
    return bool(await operations.find({"status": "returned", "kind": "collection", "subject.type": "coverage"}, limit=1))


async def retry(actor: dict, op_id: str) -> dict:
    op = await operations.get(op_id)
    if op is None:
        raise OutboxError("Operation not found.", 404)
    if op["status"] != "failed":
        raise OutboxError(f"Only failed operations can be retried; this one is {op['status']}.")
    if op.get("reversed_at"):
        raise OutboxError("This payout was reversed: the money went back to the member's AutoGig balance, so it can't "
                          "be sent again. The member can withdraw it to a corrected bank account.")
    moved = await _move(op, "queued", attempts=0, next_attempt_at=records.now(), last_error="")
    if moved is None:
        raise OutboxError("The operation changed meanwhile. Refresh and try again.")
    await audit.record(actor, "provider.operation_retried", "provider_operation", op_id, user_id=op.get("user_id"),
                       detail={})
    return moved


async def summary() -> dict:
    counts = {s: await operations.count({"status": s}) for s in STATUSES}
    return {"byStatus": counts, "attention": counts["failed"] + counts["returned"]}
