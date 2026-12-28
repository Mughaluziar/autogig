"""Banking: AutoGig balances, linked bank accounts, transfers, statements,
the unified transaction history, linked crypto wallets, member-to-member
transfers and business-financing applications.

SIMULATED SETTLEMENT. Balances live in the capital ledger (`wallet:<user>`
in USD, `usdc:<user>` in USDC, both integer cents) and every transfer posts a
balanced entry against `external:bank` or `external:chain`. No bank or chain
is contacted: a licensed banking or stablecoin partner replaces those
postings before real money moves (docs/banking.md). Bank accounts keep only
the routing number and the last four digits of the account number.

Business financing is an application that a licensed lending partner would
review. The indicative range comes only from revenue the marketplaces' own
APIs verified; nothing here is a credit decision or an offer.
"""
import csv
import io
import re
import secrets
import logging
from datetime import datetime, timedelta, timezone

from .. import db, repo
from . import activity, ledger, limits as limits_store, market, store
from .activity import CATEGORIES, category_of  # noqa: F401  (re-exported for callers)
from .ledger import LedgerRejected, line
from .service import CapitalError, _notify_operators, _update, get_profile, investor_position, require_verified

MAX_BANK_ACCOUNTS = 5
MAX_VERIFY_ATTEMPTS = 5
MIN_TRANSFER_CENTS = 1_00
MAX_TRANSFER_CENTS = 50_000_00
DAILY_DEPOSIT_CENTS = 50_000_00
# Kinds a user can start. "internal_receive" is created for the recipient of an internal_send only.
TRANSFER_KINDS = ("deposit", "withdraw", "to_usdc", "to_usd", "crypto_send", "crypto_receive", "internal_send")
CRYPTO_NETWORK = "Base (simulated)"
ADVANCE_PAYOUT_HOURS = 24
DAILY_CRYPTO_RECEIVE_CENTS = 50_000_00
DAILY_INTERNAL_SEND_CENTS = 10_000_00
MAX_CRYPTO_ADDRESSES = 10
NOTE_MAX = 140
ADDRESS_RE = re.compile(r"0x[0-9a-fA-F]{40}")
# Same answer whether the address is unknown or unverified, so the form can't be used to discover accounts.
RECIPIENT_REFUSED = ("We can't send to that email. Money can only go to another AutoGig account whose identity has "
                     "been verified.")

FINANCING_MIN_CENTS = 5_000_00
FINANCING_MAX_CENTS = 250_000_00
FINANCING_PRODUCTS = ("line_of_credit", "term_loan", "revenue_based")
FINANCING_OPEN = ("submitted", "in_review")
FINANCING_STATUSES = ("submitted", "in_review", "referred", "declined", "withdrawn")
# Indicative ceiling: a quarter of the last 12 months' verified revenue.
FINANCING_REVENUE_BPS = 2_500


def usdc(user_id: str) -> str:
    return f"usdc:{user_id}"


async def balances_for(user_id: str, bal: dict | None = None) -> dict:
    bal = bal if bal is not None else await ledger.balances()
    return {"usdCents": ledger.usd(bal, market.wallet(user_id)), "usdcCents": ledger.usd(bal, usdc(user_id))}


# --------------------------------------------------------------------------- #
# Bank accounts
# --------------------------------------------------------------------------- #
def valid_routing(routing: str) -> bool:
    """ABA routing-number checksum."""
    if not re.fullmatch(r"\d{9}", routing):
        return False
    d = [int(c) for c in routing]
    return (3 * (d[0] + d[3] + d[6]) + 7 * (d[1] + d[4] + d[7]) + (d[2] + d[5] + d[8])) % 10 == 0


async def add_bank_account(user_id: str, *, holder: str, nickname: str, routing: str, account_number: str,
                           kind: str) -> dict:
    holder = " ".join(holder.split())[:120]
    routing = re.sub(r"\D", "", routing)
    account_number = re.sub(r"\D", "", account_number)
    if len(holder) < 3:
        raise CapitalError("Enter the account holder's name as the bank shows it.")
    if not valid_routing(routing):
        raise CapitalError("That routing number isn't valid. It's the 9-digit number on the bottom left of a check.")
    if not 4 <= len(account_number) <= 17:
        raise CapitalError("Account numbers are 4 to 17 digits.")
    if kind not in ("checking", "savings"):
        raise CapitalError("Choose checking or savings.")
    existing = [a for a in await store.find("bank_accounts", {"user_id": user_id}) if a["status"] != "removed"]
    if len(existing) >= MAX_BANK_ACCOUNTS:
        raise CapitalError(f"You can link up to {MAX_BANK_ACCOUNTS} bank accounts.", 409)
    last4 = account_number[-4:]
    if any(a["routing"] == routing and a["last4"] == last4 for a in existing):
        raise CapitalError("This account is already linked.", 409)
    deposits = sorted(secrets.randbelow(99) + 1 for _ in range(2))
    from ..verification.service import fingerprint  # keyed hash: spots one account linked to two users
    account = await store.insert("bank_accounts", user_id, {
        "holder": holder, "nickname": " ".join(nickname.split())[:40] or f"{kind.title()} ••{last4}",
        "routing": routing, "last4": last4, "kind": kind, "status": "pending", "micro_deposits": deposits,
        "attempts": 0, "settlement": ledger.SETTLEMENT, "fingerprint": fingerprint(routing, account_number),
    })
    await repo.log_activity(user_id, "Banking", f"Linked bank account ••{last4} (pending verification)")
    return account


async def verify_bank_account(user_id: str, account_id: str, amounts: list[int]) -> dict:
    account = await store.get("bank_accounts", account_id, user_id=user_id)
    if account is None or account["status"] == "removed":
        raise CapitalError("Bank account not found.", 404)
    if account["status"] == "verified":
        return account
    if account["attempts"] >= MAX_VERIFY_ATTEMPTS:
        raise CapitalError("Too many attempts. Remove this account and link it again.", 429)
    if sorted(amounts) != sorted(account["micro_deposits"]):
        account = await _update("bank_accounts", account, {"attempts": account["attempts"] + 1})
        left = MAX_VERIFY_ATTEMPTS - account["attempts"]
        raise CapitalError(f"Those amounts don't match. {left} attempt{'s' if left != 1 else ''} left.")
    account = await _update("bank_accounts", account, {"status": "verified", "verified_at": store.now(),
                                                       "provider_ref": account.get("provider_ref") or simulated_account_ref(account)})
    await repo.notify(user_id, "Bank account verified", f"{account['nickname']} can now send and receive money.", "success")
    return account


def simulated_account_ref(account: dict) -> str:
    """The simulated partner's handle for a verified bank account. A real partner returns its own (for example a
    Stripe Financial Connections account or a processor token) when it verifies the account."""
    import hashlib
    return "sim_ba_" + hashlib.sha256(f"{account['id']}:{account['routing']}:{account['last4']}".encode()).hexdigest()[:20]


async def remove_bank_account(user_id: str, account_id: str) -> dict:
    account = await store.get("bank_accounts", account_id, user_id=user_id)
    if account is None or account["status"] == "removed":
        raise CapitalError("Bank account not found.", 404)
    return await _update("bank_accounts", account, {"status": "removed", "removed_at": store.now()})


# --------------------------------------------------------------------------- #
# Linked crypto wallets (the user's own addresses on Base)
# --------------------------------------------------------------------------- #
def _clean_address(address: str | None) -> str:
    address = (address or "").strip()
    if not ADDRESS_RE.fullmatch(address):
        raise CapitalError("Enter a wallet address on Base: 0x followed by 40 hex characters.")
    return address


async def crypto_addresses(user_id: str) -> list[dict]:
    return [a for a in await store.find("crypto_addresses", {"user_id": user_id}, limit=100) if a.get("live")]


WALLET_CHALLENGE_TTL = timedelta(minutes=10)
BASE_CHAIN_ID = 8453


def _challenge_key(user_id: str) -> str:
    return f"banking-wallet-challenge:{user_id}"


async def crypto_address_challenge(user_id: str, address: str) -> dict:
    """Step 1 of linking: a Sign-In-with-Ethereum style message (EIP-4361 layout, the same flow as the token program's
    wallet link) that the wallet signs to prove the person controls it. Single use, expires in ten minutes; asking
    again replaces the previous one."""
    from urllib.parse import urlparse

    from ..config import get_settings
    from ..token import state as challenge_state
    address = _clean_address(address)
    now = store.now()
    expires = now + WALLET_CHALLENGE_TTL
    origins = get_settings().cors_origin_list
    domain = (urlparse(origins[0]).netloc if origins else "") or "localhost"
    message = (
        f"{domain} wants you to sign in with your Ethereum account:\n{address}\n\n"
        "Link this wallet to your AutoGig banking account. Signing does not move funds or approve any transaction.\n\n"
        f"URI: https://{domain}\nVersion: 1\nChain ID: {BASE_CHAIN_ID}\nNonce: {secrets.token_hex(12)}\n"
        f"Issued At: {now.strftime('%Y-%m-%dT%H:%M:%SZ')}\nExpiration Time: {expires.strftime('%Y-%m-%dT%H:%M:%SZ')}"
    )
    await challenge_state.put(_challenge_key(user_id), {"address": address.lower(), "message": message,
                                                        "expires_at": expires})
    return {"message": message, "expiresAt": expires}


async def _check_wallet_proof(user_id: str, address: str, signature: str | None) -> None:
    from eth_account import Account
    from eth_account.messages import encode_defunct

    from ..token import state as challenge_state
    if not signature:
        raise CapitalError("Sign the link message with this wallet first, so we know it's yours.", 422)
    key = _challenge_key(user_id)
    challenge = await challenge_state.get(key)
    if (not challenge or challenge.get("address") != address.lower()
            or store.aware(challenge["expires_at"]) < store.now()):
        raise CapitalError("The signing request expired or doesn't match this wallet. Start again.", 422)
    await challenge_state.delete(key)  # single use, whatever the outcome
    try:
        signer = Account.recover_message(encode_defunct(text=challenge["message"]), signature=signature)
    except Exception:  # noqa: BLE001 - malformed signature bytes
        raise CapitalError("That signature isn't valid.", 422)
    if signer.lower() != address.lower():
        raise CapitalError("The signature wasn't made by this wallet.", 422)


async def add_crypto_address(user_id: str, *, label: str, address: str, source: str = "manual",
                             signature: str | None = None) -> dict:
    """Link one of the user's own wallets, proven by a signature over the challenge from crypto_address_challenge.
    Only the public address and when it was proven are stored: never a key, and not the signature."""
    address = _clean_address(address)
    label = " ".join((label or "").split())[:40] or f"Wallet {address[:6]}…{address[-4:]}"
    active = await crypto_addresses(user_id)
    if len(active) >= MAX_CRYPTO_ADDRESSES:
        raise CapitalError(f"You can link up to {MAX_CRYPTO_ADDRESSES} wallets. Remove one first.", 409)
    if any(a["address_lower"] == address.lower() for a in active):
        raise CapitalError("This wallet is already linked.", 409)
    await _check_wallet_proof(user_id, address, signature)
    try:
        record = await store.insert("crypto_addresses", user_id, {
            "label": label, "address": address, "address_lower": address.lower(), "network": CRYPTO_NETWORK,
            "source": source if source in ("manual", "browser_wallet") else "manual", "live": True,
            "verified": True, "verified_at": store.now(), "settlement": ledger.SETTLEMENT})
    except store.Conflict:
        raise CapitalError("This wallet is already linked.", 409)
    await repo.log_activity(user_id, "Banking", f"Linked wallet {address[:6]}…{address[-4:]}")
    return record


async def remove_crypto_address(user_id: str, address_id: str) -> dict:
    record = await store.get("crypto_addresses", address_id, user_id=user_id)
    if record is None or not record.get("live"):
        raise CapitalError("Wallet not found.", 404)
    return await _update("crypto_addresses", record, {"live": False, "removed_at": store.now()})


# --------------------------------------------------------------------------- #
# Transfers
# --------------------------------------------------------------------------- #
def _lines(kind: str, user_id: str, amount: int, counterparty: str | None = None) -> list[dict]:
    w, u = market.wallet(user_id), usdc(user_id)
    if kind == "internal_send":
        return [line(w, -amount), line(market.wallet(counterparty), amount)]
    return {
        "deposit": [line(w, amount), line("external:bank", -amount)],
        "withdraw": [line(w, -amount), line("external:bank", amount)],
        "to_usdc": [line(w, -amount), line(u, amount)],
        "to_usd": [line(u, -amount), line(w, amount)],
        "crypto_send": [line(u, -amount), line("external:chain", amount)],
        "crypto_receive": [line(u, amount), line("external:chain", -amount)],
    }[kind]


def _source_account(kind: str, user_id: str) -> str | None:
    """The balance a transfer draws from (None: money comes in from outside)."""
    if kind in ("deposit", "crypto_receive"):
        return None
    return market.wallet(user_id) if kind in ("withdraw", "to_usdc", "internal_send") else usdc(user_id)


async def _recipient(sender_id: str, email: str | None) -> dict:
    email = (email or "").strip().lower()
    if not re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,255}", email):
        raise CapitalError("Enter the recipient's email address.")
    recipient = await db.find_user(email)
    if recipient is None or recipient.get("deleted_at"):
        raise CapitalError(RECIPIENT_REFUSED)
    if recipient["id"] == sender_id:
        raise CapitalError("You can't send money to yourself. Use Convert to move money between your balances.")
    from ..verification import gates
    if not await gates.identity_verified(recipient["id"]):
        raise CapitalError(RECIPIENT_REFUSED)
    return recipient


async def _ensure_receipt(record: dict) -> None:
    """The recipient's copy of a completed internal transfer. Idempotent (fixed key per transfer), so a retry
    of the sender's request, or a crash after the ledger entry, never shows the money twice or not at all."""
    if record["kind"] != "internal_send" or record["status"] != "completed" or not record.get("counterparty_id"):
        return
    key = f"recv-{record['id']}"
    if await store.find("bank_transfers", {"user_id": record["counterparty_id"], "idem": key}, limit=1):
        return
    try:
        await store.insert("bank_transfers", record["counterparty_id"], {
            "kind": "internal_receive", "amount_cents": record["amount_cents"], "status": "completed", "idem": key,
            "bank_account_id": None, "bank_label": None, "address": None, "network": None,
            "counterparty_id": record["user_id"], "counterparty_label": record.get("sender_label") or "An AutoGig member",
            "note": record.get("note"), "seq": record.get("seq"), "completed_at": record.get("completed_at"),
            "settlement": ledger.SETTLEMENT})
    except store.Conflict:
        return  # a concurrent retry wrote the copy (and tells the recipient)
    amount = f"${record['amount_cents'] / 100:,.2f}"
    who = record.get("sender_label") or "An AutoGig member"
    await repo.notify(record["counterparty_id"], "Money received",
                      f"{who} sent you {amount} (simulated)." + (f" Note: {record['note']}" if record.get("note") else ""),
                      "success")


async def transfer(user_id: str, *, kind: str, amount_cents: int, idem: str, bank_account_id: str | None = None,
                   address: str | None = None, crypto_address_id: str | None = None,
                   recipient_email: str | None = None, note: str | None = None, sender_label: str | None = None) -> dict:
    """Move money in, out or between balances. Each kind needs its own counterparty: a verified bank account
    (deposit, withdraw), a wallet address or a linked wallet (crypto_send), a linked wallet (crypto_receive) or a
    verified member's email (internal_send). The idempotency key makes a retried request return the first result."""
    if kind not in TRANSFER_KINDS:
        raise CapitalError("Choose a transfer type.")
    if not MIN_TRANSFER_CENTS <= amount_cents <= MAX_TRANSFER_CENTS:
        raise CapitalError(f"Transfers must be between ${MIN_TRANSFER_CENTS / 100:,.2f} and ${MAX_TRANSFER_CENTS / 100:,.0f}.")
    existing = await store.find("bank_transfers", {"user_id": user_id, "idem": idem}, limit=1)
    if existing:
        await _ensure_receipt(existing[0])
        return existing[0]
    bank = linked = recipient = None
    if kind in ("deposit", "withdraw"):
        bank = await store.get("bank_accounts", bank_account_id or "", user_id=user_id)
        if bank is None or bank["status"] == "removed":
            raise CapitalError("Choose a linked bank account.", 404)
        if bank["status"] != "verified":
            raise CapitalError("Verify this bank account first.", 409)
    if kind == "withdraw":
        await require_verified(user_id, "bank_transfer")
    if kind in ("crypto_send", "crypto_receive") and crypto_address_id:
        linked = await store.get("crypto_addresses", crypto_address_id, user_id=user_id)
        if linked is None or not linked.get("live"):
            raise CapitalError("Choose one of your linked wallets.", 404)
        address = linked["address"]
    if kind == "crypto_receive" and linked is None:
        raise CapitalError("Choose the linked wallet the USDC comes from.")
    if kind == "crypto_send":
        address = _clean_address(address)
    note = " ".join((note or "").split())[:NOTE_MAX] or None
    if kind == "internal_send":
        await require_verified(user_id, "internal_send")
        recipient = await _recipient(user_id, recipient_email)
        if not sender_label:
            # Name and email together: a display name alone could impersonate someone else.
            sender = await db.find_user_by_id(user_id) or {}
            name = " ".join((sender.get("name") or "").split())[:60]
            sender_label = f"{name} ({sender.get('email')})" if name else sender.get("email")
    limits = {"deposit": (DAILY_DEPOSIT_CENTS, "Deposits"), "crypto_receive": (DAILY_CRYPTO_RECEIVE_CENTS, "USDC receipts"),
              "internal_send": (DAILY_INTERNAL_SEND_CENTS, "Transfers to other members"),
              "withdraw": (daily_withdrawal_cents(), "Withdrawals to your bank")}
    # The daily limit is reserved atomically before anything is recorded (capital/limits.py), keyed by the request's
    # idempotency key, so concurrent requests can't both slip under it and a retry isn't counted twice.
    reserved = None
    if kind in limits:
        cap, what = limits[kind]
        reserved = (f"transfer:{idem}", limits_store.today())
        if not await limits_store.reserve(user_id, kind, amount_cents, cap, reserved[0], day=reserved[1]):
            raise CapitalError(f"{what} are limited to ${cap / 100:,.0f} a day.", 409)
    crypto = kind in ("crypto_send", "crypto_receive")
    try:
        # The unique (user_id, idem) index makes a simultaneous copy of this request fail here (store.Conflict).
        record = await store.insert("bank_transfers", user_id, {
            "kind": kind, "amount_cents": amount_cents, "status": "posting", "idem": idem,
            "bank_account_id": bank["id"] if bank else None, "bank_label": f"{bank['nickname']}" if bank else None,
            "address": address if crypto else None, "network": CRYPTO_NETWORK if crypto else None,
            "wallet_label": linked["label"] if linked else None,
            "counterparty_id": recipient["id"] if recipient else None,
            "counterparty_label": recipient["email"] if recipient else None,
            "sender_label": (sender_label or "")[:120] or None if recipient else None,
            "note": note if kind == "internal_send" else None, "settlement": ledger.SETTLEMENT,
            "limit_ref": reserved[0] if reserved else None, "limit_day": reserved[1] if reserved else None,
        })
    except store.Conflict:
        # The same request (same key) is being handled right now: answer with its record. Its reservation is that
        # request's, so nothing is released here.
        return (await store.find("bank_transfers", {"user_id": user_id, "idem": idem}, limit=1))[0]
    if kind in BANK_KINDS:
        return await _start_bank_transfer(record, bank)
    source = _source_account(kind, user_id)
    refs = {"user_id": user_id, "transfer_id": record["id"]}
    if recipient:
        refs["users"] = [user_id, recipient["id"]]
    try:
        entry = await ledger.post(f"bank_{kind}", _lines(kind, user_id, amount_cents, recipient["id"] if recipient else None),
                                  memo=_memo(kind, record), refs=refs, idem=f"bank:{record['id']}",
                                  check=ledger.require_non_negative(source) if source else None)
    except LedgerRejected:
        if reserved:
            await limits_store.release(user_id, kind, amount_cents, reserved[0], day=reserved[1])
        await _update("bank_transfers", record, {"status": "failed", "reason": "Insufficient balance"})
        raise CapitalError("Not enough balance for that transfer.", 409)
    record = await _update("bank_transfers", record, {"status": "completed", "seq": entry["seq"],
                                                      "completed_at": store.now()})
    await _ensure_receipt(record)
    await repo.log_activity(user_id, "Banking", f"{_memo(kind, record)} (simulated)")
    return record


# --------------------------------------------------------------------------- #
# Bank transfers through the payment partner (providers/outbox.py)
# --------------------------------------------------------------------------- #
BANK_KINDS = ("deposit", "withdraw")
BANK_PAYOUTS = "clearing:bank_payouts"      # a withdrawal held between the member's balance and the bank


def daily_withdrawal_cents() -> int:
    from ..config import get_settings
    return max(0, int(get_settings().bank_daily_withdrawal_cents))


def _bank_destination(bank: dict) -> dict:
    return {"type": "bank_account", "bank_account_id": bank["id"], "last4": bank["last4"],
            "provider_ref": bank.get("provider_ref")}


async def _release_limit(record: dict) -> None:
    if record.get("limit_ref") and record.get("limit_day"):
        await limits_store.release(record["user_id"], record["kind"], record["amount_cents"], record["limit_ref"],
                                   day=record["limit_day"])


async def _start_bank_transfer(record: dict, bank: dict) -> dict:
    """A withdrawal leaves the balance at once (held in clearing:bank_payouts); a deposit reaches it only when the
    partner settles the collection. Either way the transfer is `processing` until the outbox operation (idempotency key
    `bank:<transfer id>`) settles, fails or is returned (on_operation). The simulated rail settles immediately."""
    from ..providers import outbox
    amount, user_id = record["amount_cents"], record["user_id"]
    seq = None
    if record["kind"] == "withdraw":
        try:
            entry = await ledger.post("bank_withdraw_hold", [line(market.wallet(user_id), -amount), line(BANK_PAYOUTS, amount)],
                                      memo=_memo("withdraw", record), refs={"user_id": user_id, "transfer_id": record["id"]},
                                      idem=f"bank:{record['id']}", check=ledger.require_non_negative(market.wallet(user_id)))
        except LedgerRejected:
            await _release_limit(record)
            await _update("bank_transfers", record, {"status": "failed", "reason": "Insufficient balance"})
            raise CapitalError("Not enough balance for that transfer.", 409)
        seq = entry["seq"]
    record = await _update("bank_transfers", record, {"status": "processing", "seq": seq})
    op = await outbox.enqueue("payout" if record["kind"] == "withdraw" else "collection", amount_cents=amount,
                              subject_type="bank_transfer", subject_id=record["id"], user_id=user_id,
                              destination=_bank_destination(bank), idem_key=f"bank:{record['id']}", ledger_seq=seq,
                              memo=_memo(record["kind"], record))
    await outbox.dispatch_one(op["idem_key"])
    return await store.get("bank_transfers", record["id"]) or record


RESUME_AFTER = timedelta(minutes=5)         # younger than this, the request that made the transfer may still be on it


async def resume_pending_transfers(at=None) -> int:
    """Finish deposits and withdrawals whose request died before the transfer reached the outbox. Every step is keyed
    by the transfer id, so money already held is not held again and nothing is sent twice."""
    cutoff = (at or store.now()) - RESUME_AFTER
    from ..providers import outbox
    resumed = 0
    # "posting": the request died around the hold; "processing": it died before the transfer was queued.
    stuck = [r for status in ("posting", "processing") for kind in BANK_KINDS
             for r in await store.find("bank_transfers", {"status": status, "kind": kind}, limit=200)]
    for record in stuck:
        if store.aware(record["created_at"]) > cutoff:
            continue
        try:
            if await outbox.operations.find_one({"idem_key": f"bank:{record['id']}"}):
                continue                        # queued: the outbox owns it from here
            posted = await ledger.find_by_idem(f"bank:{record['id']}")
            if posted and posted["kind"] == f"bank_{record['kind']}":
                # The previous release booked straight to the bank and only the status was left to write. Queuing it
                # now would pay a second time.
                await _update("bank_transfers", record, {"status": "completed", "seq": posted["seq"],
                                                         "completed_at": store.now()})
            elif record["status"] == "posting" and not posted:
                # Nothing moved and the member saw an error, so they may well have tried again: close it, don't run it.
                await _update("bank_transfers", record, {"status": "failed", "reason": "Interrupted before any money moved"})
                await _release_limit({**record, "limit_ref": record.get("limit_ref") or f"transfer:{record['idem']}",
                                      "limit_day": record.get("limit_day") or f"{store.aware(record['created_at']):%Y-%m-%d}"})
            else:
                bank = await store.get("bank_accounts", record.get("bank_account_id") or "", user_id=record["user_id"])
                if bank is None:
                    continue
                await _start_bank_transfer(record, bank)
        except CapitalError:
            continue                            # the balance no longer covers it: now marked failed, with nothing held
        except Exception as exc:                # one bad transfer must not stop the job pass
            logging.getLogger("autopilot.banking").error("resume failed for %s (%s)", record["id"], type(exc).__name__)
            continue
        resumed += 1
    return resumed


async def on_operation(op: dict) -> None:
    """Apply a bank transfer's outbox result to the member's balance. Idempotent: every posting has a fixed key and
    every status change is checked first, so webhook repeats and the reconciliation pass change nothing twice."""
    record = await store.get("bank_transfers", op["subject"]["id"])
    if record is None or record["kind"] not in BANK_KINDS:
        return
    amount, user_id, kind = record["amount_cents"], record["user_id"], record["kind"]
    wallet = market.wallet(user_id)
    refs = {"user_id": user_id, "transfer_id": record["id"], "operation_id": op["id"]}
    pretty = f"${amount / 100:,.2f}"
    if op["status"] == "settled" and record["status"] == "processing":
        lines = ([line(BANK_PAYOUTS, -amount), line("external:bank", amount)] if kind == "withdraw" else
                 [line(wallet, amount), line("external:bank", -amount)])
        entry = await ledger.post(f"bank_{kind}", lines, memo=_memo(kind, record), refs=refs, idem=f"bank:{record['id']}:settle")
        record = await _update("bank_transfers", record, {"status": "completed", "settled_seq": entry["seq"],
                                                          "seq": record.get("seq") or entry["seq"], "completed_at": store.now()})
        await repo.log_activity(user_id, "Banking", f"{_memo(kind, record)} (simulated)")
    elif op["status"] == "failed" and record["status"] == "processing":
        if kind == "withdraw":
            await ledger.post("bank_withdraw_reversal", [line(BANK_PAYOUTS, -amount), line(wallet, amount)],
                              memo=f"Withdrawal of {pretty} failed: returned to your balance", refs=refs,
                              idem=f"bank:{record['id']}:reverse")
        await _release_limit(record)
        await _update("bank_transfers", record, {"status": "failed", "reason": (op.get("last_error") or "Failed at the bank")[:200],
                                                 "failed_at": store.now()})
        await repo.notify(user_id, "Bank transfer failed",
                          (f"Your withdrawal of {pretty} couldn't be sent; the money is back in your AutoGig balance."
                           if kind == "withdraw" else f"Your deposit of {pretty} couldn't be collected from your bank.")
                          + " Check the bank account details and try again.", "warning")
    elif op["status"] == "returned" and record["status"] in ("completed", "processing"):
        if record["status"] == "processing":          # settled and returned before we applied the settlement
            await on_operation({**op, "status": "settled"})
            record = await store.get("bank_transfers", record["id"])
        lines = ([line("external:bank", -amount), line(wallet, amount)] if kind == "withdraw" else
                 [line(wallet, -amount), line("external:bank", amount)])
        await ledger.post(f"bank_{kind}_return", lines, refs=refs, idem=f"bank:{record['id']}:return",
                          memo=(f"Withdrawal of {pretty} returned by the bank" if kind == "withdraw" else
                                f"Deposit of {pretty} returned by the bank"))
        await _update("bank_transfers", record, {"status": "returned", "returned_at": store.now(),
                                                 "reason": (op.get("return_reason") or "Returned by the bank")[:200]})
        await repo.notify(user_id, "Bank transfer returned",
                          (f"Your bank returned the {pretty} withdrawal; the money is back in your AutoGig balance."
                           if kind == "withdraw" else
                           f"Your bank returned the {pretty} deposit, so it was taken back out of your balance."),
                          "warning")


def _memo(kind: str, record: dict) -> str:
    amount = f"${record['amount_cents'] / 100:,.2f}"
    wallet = record.get("wallet_label") or (record.get("address") or "")[:10] + "…"
    return {
        "deposit": f"Added {amount} from {record.get('bank_label') or 'bank'}",
        "withdraw": f"Withdrew {amount} to {record.get('bank_label') or 'bank'}",
        "to_usdc": f"Converted {amount} to USDC",
        "to_usd": f"Converted {amount} USDC to USD",
        "crypto_send": f"Sent {amount} USDC to {wallet}",
        "crypto_receive": f"Received {amount} USDC from {wallet}",
        # The memo is visible to both members, so it names neither of them.
        "internal_send": f"Member transfer of {amount}",
    }[kind]


async def payout_advance(user_id: str, advance_id: str, currency: str) -> dict:
    """Receive an early payment in the AutoGig balance (USD or USDC)
    instead of the payout bank account. Allowed once, within a day of
    accepting it."""
    if currency not in ("usd", "usdc"):
        raise CapitalError("Choose USD or USDC.")
    adv = await store.get("capital_advances", advance_id, user_id=user_id)
    if adv is None:
        raise CapitalError("Early payment not found.", 404)
    if adv.get("payout_to"):
        raise CapitalError("This early payment was already paid out.", 409)
    if adv["status"] not in ("active", "overdue"):
        raise CapitalError(f"This early payment is {adv['status']}.", 409)
    accepted = store.aware(adv.get("accepted_at"))
    if accepted is None or store.now() - accepted > timedelta(hours=ADVANCE_PAYOUT_HOURS):
        raise CapitalError("Early payments can be moved to your balance only within a day of accepting them.", 409)
    principal = adv["principal_cents"]
    # The disbursement queued a bank payout (providers/outbox.py); taking the money into the balance replaces it.
    from ..providers import outbox
    if not await outbox.cancel(f"advance:{advance_id}:payout", "Received in the AutoGig balance instead"):
        raise CapitalError("This early payment was already sent to your bank.", 409)
    account = market.wallet(user_id) if currency == "usd" else usdc(user_id)
    await ledger.post("advance_payout_wallet", [line("clearing:advance_payouts", -principal), line(account, principal)],
                      memo=f"Early payment received in your {currency.upper()} balance",
                      refs={"user_id": user_id, "advance_id": advance_id}, idem=f"advance:{advance_id}:wallet")
    return await _update("capital_advances", adv, {"payout_to": f"{currency}_balance"})


# --------------------------------------------------------------------------- #
# Overview and statements
# --------------------------------------------------------------------------- #
async def overview(user_id: str) -> dict:
    bal = await ledger.balances()
    accounts = [a for a in await store.find("bank_accounts", {"user_id": user_id}) if a["status"] != "removed"]
    transfers = await store.find("bank_transfers", {"user_id": user_id}, limit=20)
    pool = await investor_position(user_id)
    folio = await market.portfolio(user_id)
    applications = await store.find("financing_applications", {"user_id": user_id}, limit=20)
    profile = await get_profile(user_id)
    return {
        "settlement": ledger.SETTLEMENT,
        "balances": await balances_for(user_id, bal),
        "pool": {"valueCents": pool["valueCents"], "shares": pool["shares"]},
        "marketplace": folio["totals"],
        "accounts": accounts, "transfers": [t for t in transfers if t["status"] != "posting"],
        "applications": applications, "kycStatus": profile["kyc"].get("status", "none"),
        "limits": {"minTransferCents": MIN_TRANSFER_CENTS, "maxTransferCents": MAX_TRANSFER_CENTS,
                   "dailyDepositCents": DAILY_DEPOSIT_CENTS, "network": CRYPTO_NETWORK},
    }


def _month_bounds(month: str) -> tuple[datetime, datetime]:
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise CapitalError("Use a month like 2026-11.")
    year, mon = int(month[:4]), int(month[5:])
    start = datetime(year, mon, 1, tzinfo=timezone.utc)
    end = datetime(year + (mon == 12), mon % 12 + 1, 1, tzinfo=timezone.utc)
    return start, end


async def statement(user_id: str, month: str) -> dict:
    start, end = _month_bounds(month)
    accounts = {market.wallet(user_id): "usd", usdc(user_id): "usdc"}
    opening = {"usd": 0, "usdc": 0}
    rows = []
    for entry in reversed(await ledger.entries(user_id=user_id, limit=5000)):
        delta = {"usd": 0, "usdc": 0}
        for item in entry["lines"]:
            if item["account"] in accounts and item["unit"] == "USD":
                delta[accounts[item["account"]]] += item["amount"]
        if not delta["usd"] and not delta["usdc"]:
            continue
        at = datetime.strptime(entry["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if at < start:
            opening = {k: opening[k] + delta[k] for k in opening}
        elif at < end:
            rows.append({"seq": entry["seq"], "at": entry["at"], "kind": entry["kind"], "memo": entry["memo"],
                         "usdCents": delta["usd"], "usdcCents": delta["usdc"]})
    closing = dict(opening)
    for r in rows:
        closing["usd"] += r["usdCents"]
        closing["usdc"] += r["usdcCents"]
    return {"month": month, "settlement": ledger.SETTLEMENT, "openingCents": opening, "closingCents": closing,
            "inCents": sum(max(0, r["usdCents"]) + max(0, r["usdcCents"]) for r in rows),
            "outCents": sum(min(0, r["usdCents"]) + min(0, r["usdcCents"]) for r in rows) * -1,
            "rows": rows}


# --------------------------------------------------------------------------- #
# Transaction history: every movement of the user's USD and USDC balances
# --------------------------------------------------------------------------- #
MAX_HISTORY_DAYS = 366


def _day(value: str | None, field: str):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        raise CapitalError(f"Use a date like 2026-11-27 for {field}.")


def _filters(*, currency: str | None = None, direction: str | None = None, category: str | None = None,
             start: str | None = None, end: str | None = None, search: str | None = None) -> dict:
    """Validate the history filters. Dates are inclusive UTC days."""
    if currency not in (None, "", "usd", "usdc"):
        raise CapitalError("Currency is usd or usdc.")
    if direction not in (None, "", "in", "out"):
        raise CapitalError("Direction is in or out.")
    if category not in (None, "", *CATEGORIES):
        raise CapitalError(f"Category is one of: {', '.join(CATEGORIES)}.")
    since, until = _day(start, "from"), _day(end, "to")
    if since and until and until < since:
        raise CapitalError("The end date is before the start date.")
    if since and until and (until - since).days > MAX_HISTORY_DAYS:
        raise CapitalError(f"Choose at most {MAX_HISTORY_DAYS} days.")
    return activity.filters(currency=currency, direction=direction, category=category, since=since,
                            until=until + timedelta(days=1) if until else None, search=search)


async def transactions(user_id: str, *, before: int | None = None, limit: int = 50, **filters) -> dict:
    """One page of the history, newest first, with totals over every matching row (capital/activity.py)."""
    f = _filters(**filters)
    rows, more = await activity.page(user_id, f, before=before, limit=limit)
    totals = await activity.totals(user_id, f)
    return {"settlement": ledger.SETTLEMENT, "rows": [activity.view(r) for r in rows], "categories": list(CATEGORIES),
            "nextBefore": rows[-1]["seq"] if more else None,
            "inCents": totals["in"], "outCents": totals["out"], "count": totals["count"]}


def _cell(value) -> str:
    """Spreadsheet-safe text: a cell starting with = + - @ (or a tab/CR) would run as a formula in Excel/Sheets."""
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


async def transactions_csv(user_id: str, **filters) -> str:
    """Every matching row (not one page), newest first."""
    f = _filters(**filters)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["Date", "Category", "Description", "USD", "USDC", "USD balance", "USDC balance", "Reference"])
    async for row in activity.every(user_id, f):
        r = activity.view(row)
        writer.writerow([r["at"], r["category"], _cell(r["memo"]), f"{r['usdCents'] / 100:.2f}", f"{r['usdcCents'] / 100:.2f}",
                         f"{r['balanceUsdCents'] / 100:.2f}", f"{r['balanceUsdcCents'] / 100:.2f}", r["seq"]])
    return buf.getvalue()


# --------------------------------------------------------------------------- #
# Business financing (applications for a licensed lending partner)
# --------------------------------------------------------------------------- #
async def financing_estimate(user_id: str) -> dict:
    record = await market.track_record(user_id)
    trailing = record["trailingYearCents"]
    ceiling = min(FINANCING_MAX_CENTS, trailing * FINANCING_REVENUE_BPS // 10_000 // 500_00 * 500_00)
    reasons = []
    if not record["verifiedOrders"]:
        reasons.append("Connect a marketplace account with API verification so your revenue can be verified.")
    elif ceiling < FINANCING_MIN_CENTS:
        reasons.append(f"About ${FINANCING_MIN_CENTS * 10_000 // FINANCING_REVENUE_BPS / 100:,.0f} of verified revenue "
                       "in the last 12 months is needed for an estimate.")
    return {
        "trackRecord": record, "verifiedTrailingYearCents": trailing,
        "estimate": {"lowCents": ceiling // 2 // 100 * 100, "highCents": ceiling} if not reasons else None,
        "reasons": reasons, "minCents": FINANCING_MIN_CENTS, "maxCents": FINANCING_MAX_CENTS,
        "products": list(FINANCING_PRODUCTS),
    }


async def apply_for_financing(user: dict, *, amount_cents: int, product: str, purpose: str, business_type: str,
                              years_in_business: str, team_size: int, monthly_revenue_cents: int, consent: bool) -> dict:
    if not FINANCING_MIN_CENTS <= amount_cents <= FINANCING_MAX_CENTS:
        raise CapitalError(f"Request between ${FINANCING_MIN_CENTS / 100:,.0f} and ${FINANCING_MAX_CENTS / 100:,.0f}.")
    if product not in FINANCING_PRODUCTS:
        raise CapitalError("Choose a financing type.")
    if business_type not in ("freelancer", "agency"):
        raise CapitalError("Choose freelancer or agency.")
    if years_in_business not in ("<1", "1-2", "3-5", "5+"):
        raise CapitalError("Choose how long you've been in business.")
    purpose = " ".join(purpose.split())[:600]
    if len(purpose) < 10:
        raise CapitalError("Tell us briefly what the money is for.")
    if not consent:
        raise CapitalError("Agree to share your verified business data with the lending partner.")
    open_apps = [a for a in await store.find("financing_applications", {"user_id": user["id"]}, limit=50)
                 if a["status"] in FINANCING_OPEN]
    if open_apps:
        raise CapitalError("You already have an application in review.", 409)
    estimate = await financing_estimate(user["id"])
    app = await store.insert("financing_applications", user["id"], {
        "amount_cents": amount_cents, "product": product, "purpose": purpose, "business_type": business_type,
        "years_in_business": years_in_business, "team_size": max(1, min(int(team_size or 1), 10_000)),
        "monthly_revenue_cents": max(0, min(int(monthly_revenue_cents or 0), 100_000_000_00)),
        "verified_trailing_year_cents": estimate["verifiedTrailingYearCents"], "estimate": estimate["estimate"],
        "grade": estimate["trackRecord"]["grade"], "status": "submitted", "email": user["email"],
        "history": [{"status": "submitted", "at": store.now()}],
    })
    await repo.notify(user["id"], "Financing application received",
                      "A lending partner reviews it, usually within a few business days. Nothing has been approved yet.",
                      "info")
    await repo.log_activity(user["id"], "Banking", f"Applied for ${amount_cents / 100:,.0f} business financing")
    await _notify_operators("Financing application", f"{user['email']} requested ${amount_cents / 100:,.0f}.")
    return app


async def withdraw_application(user_id: str, app_id: str) -> dict:
    app = await store.get("financing_applications", app_id, user_id=user_id)
    if app is None:
        raise CapitalError("Application not found.", 404)
    if app["status"] not in FINANCING_OPEN:
        raise CapitalError(f"This application is {app['status']}.", 409)
    return await _update("financing_applications", app, {
        "status": "withdrawn", "history": [*app.get("history", []), {"status": "withdrawn", "at": store.now()}]})


async def review_application(reviewer: dict, app_id: str, status: str, note: str) -> dict:
    if status not in ("in_review", "referred", "declined"):
        raise CapitalError("Choose in_review, referred or declined.")
    app = await store.get("financing_applications", app_id)
    if app is None:
        raise CapitalError("Application not found.", 404)
    if app["status"] not in FINANCING_OPEN:
        raise CapitalError(f"This application is {app['status']}.", 409)
    note = note.strip()[:300]
    app = await _update("financing_applications", app, {
        "status": status, "review_note": note, "reviewed_by": reviewer.get("email"),
        "history": [*app.get("history", []), {"status": status, "at": store.now(), "note": note}]})
    messages = {
        "in_review": "A lending partner is reviewing your financing application.",
        "referred": "Your application was referred to a lending partner. They'll contact you directly.",
        "declined": note or "Your financing application wasn't approved this time.",
    }
    await repo.notify(app["user_id"], "Financing application update", messages[status],
                      "warning" if status == "declined" else "info")
    return app

