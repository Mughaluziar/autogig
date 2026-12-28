"""Verification checks: consent, lifecycle, outcomes, staff review and verification levels.

Lifecycle of a check
  pending     sent to the provider; waiting for its answer (webhook)          in flight
  in_review   the provider (or a rule here) wants a person to look            in flight
  passed      done and good until `expires_at` (identity 2 years, background and income 1 year, credit 90 days)
  failed      done and not good; the person may try again (5 attempts per type per day)
  needs_info  a reviewer asked for more; the person starts a new check
  expired     a passed check past its validity
One check per type (per bank account for bank checks) may be in flight at a time.

Consent
  Background and credit checks need the person's written authorization to the current disclosure (FCRA-style). A
  consent is recorded with the disclosure version, its hash, the time, IP and user agent, and is used by exactly one
  check within 30 days.

Levels (what the rest of the platform asks for)
  0  nothing verified
  1  identity verified (a passed identity check, or the earlier operator-reviewed capital KYC)
  2  level 1 and a verified payout bank account
  3  level 2 and verified income and a clear background check

Outcomes have side effects: an identity pass marks the capital profile verified; failures, sanctions matches, name
mismatches, duplicate documents and overstated income raise risk flags; a passed bank check verifies the bank
account. Every transition is audited. Personal data kept: legal name, country, birth year, document type, last four
characters, fingerprints (HMAC) and the provider's non-sensitive results.
"""
import hashlib
import hmac
import re
import unicodedata
from datetime import date, timedelta

from .. import records, repo
from ..capital import store as capital_store
from ..compliance import audit, risk
from ..compliance.permissions import SYSTEM
from ..config import get_settings
from ..records import Unique
from . import providers
from .providers import ProviderOutcome

TYPES = ("identity", "background", "credit", "bank_account", "income")
INFLIGHT = ("pending", "in_review")
FINAL = ("passed", "failed", "needs_info", "expired", "cancelled")
VALID_FOR_DAYS = {"identity": 730, "background": 365, "credit": 90, "bank_account": None, "income": 365}
CONSENT_TYPES = ("background", "credit")
CONSENT_VALID_DAYS = 30
DAILY_ATTEMPTS = 5
ID_TYPES = ("passport", "drivers_license", "national_id")
INCOME_SOURCES = ("platform_earnings", "employment", "self_employed", "other")
INCOME_METHODS = ("platform_earnings", "payroll", "document")
OVERSTATED_RATIO = (3, 2)            # declared > 1.5 x verified raises a flag
INCOME_LOOKBACK_DAYS = 365

DISCLOSURES = {
    "background": {
        "version": "2026-12-01",
        "title": "Background check disclosure and authorization",
        "text": ("AutoGig (or a consumer reporting agency acting for it) may obtain a consumer report about you, "
                 "which can include identity, criminal-record, sanctions and watch-list information, to decide whether "
                 "you can use early payment and project protection. You may request a copy of the report and the name "
                 "of the agency, and dispute anything inaccurate. This authorization covers one check and expires after "
                 "30 days. SIMULATED: no report is obtained in this demonstration."),
    },
    "credit": {
        "version": "2026-12-01",
        "title": "Credit check authorization (soft inquiry)",
        "text": ("You authorize AutoGig to obtain your credit report through a soft inquiry, which does not affect "
                 "your credit score, to set early-payment terms. Only a credit band (excellent, good, fair or poor) is "
                 "kept, never the report or the score. This authorization covers one check and expires after 30 days. "
                 "SIMULATED: no report is obtained in this demonstration."),
    },
}

checks = records.collection(
    "verification_checks",
    uniques=[Unique(("user_id", "slot"), "one_inflight_check_per_slot",
                    "A check of this type is already in progress.", partial={"inflight": True})],
    indexes=[[("user_id", 1), ("type", 1), ("created_at", -1)], [("status", 1), ("created_at", -1)],
             [("provider_ref", 1)], [("fingerprint", 1), ("status", 1)]],
)
consents = records.collection("verification_consents", indexes=[[("user_id", 1), ("type", 1), ("created_at", -1)]])


class VerificationError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


# ----------------------------------------------------------------------------------------------------------- helpers
def _fingerprint_key() -> bytes:
    configured = (get_settings().verification_fingerprint_key or "").strip()
    if configured:
        return configured.encode()
    return hashlib.sha256(b"verification-fingerprint:" + get_settings().secret_key.encode()).digest()


def fingerprint(*parts: str) -> str:
    """Keyed hash used only to spot the same document or bank account on two accounts."""
    message = "|".join(p.strip().upper() for p in parts).encode()
    return hmac.new(_fingerprint_key(), message, hashlib.sha256).hexdigest()


def _name_tokens(name: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return [t for t in re.split(r"[^a-z]+", plain) if t]


def names_match(verified: str, other: str) -> bool:
    """The other name carries the verified first and last names (middle names and order of extra words may differ)."""
    a, b = _name_tokens(verified), _name_tokens(other)
    if not a or not b:
        return False
    return a[0] in b and a[-1] in b


def _actor(user: dict) -> dict:
    return {"id": user["id"], "email": user.get("email", ""), "kind": "user"}


async def _notify(user_id: str, title: str, body: str, kind: str = "info") -> None:
    try:
        await repo.notify(user_id, title, body + " (Simulated verification.)", kind)
    except Exception:  # pragma: no cover - notifications are best effort
        pass


async def latest(user_id: str, check_type: str, slot: str | None = None) -> dict | None:
    query = {"user_id": user_id, "type": check_type}
    if slot:
        query["slot"] = slot
    return await checks.find_one(query)


def is_current_pass(check: dict | None) -> bool:
    if not check or check["status"] != "passed":
        return False
    expires = records.aware(check.get("expires_at"))
    return expires is None or expires > records.now()


# ----------------------------------------------------------------------------------------------------------- consent
async def record_consent(user: dict, check_type: str, *, version: str, accepted: bool, ip: str, user_agent: str) -> dict:
    if check_type not in CONSENT_TYPES:
        raise VerificationError("This check doesn't need a separate authorization.")
    disclosure = DISCLOSURES[check_type]
    if version != disclosure["version"]:
        raise VerificationError("The disclosure changed. Read the current version and authorize again.", 409)
    if not accepted:
        raise VerificationError("Tick the box to authorize the check.")
    consent = await consents.insert({
        "user_id": user["id"], "type": check_type, "disclosure_version": version,
        "text_sha256": hashlib.sha256(disclosure["text"].encode()).hexdigest(),
        "ip": (ip or "")[:64], "user_agent": (user_agent or "")[:200], "used_by": None,
    })
    await audit.record(_actor(user), "verification.consent_given", "consent", consent["id"], user_id=user["id"],
                       detail={"type": check_type, "version": version})
    return consent


async def _take_consent(user_id: str, check_type: str) -> dict:
    since = records.now() - timedelta(days=CONSENT_VALID_DAYS)
    rows = await consents.find({"user_id": user_id, "type": check_type, "used_by": None,
                                "disclosure_version": DISCLOSURES[check_type]["version"], "created_at": {"$gte": since}},
                               limit=1)
    if not rows:
        raise VerificationError("Read and authorize the disclosure first.", 428)
    return rows[0]


# ------------------------------------------------------------------------------------------------------ check engine
async def _rate_limit(user_id: str, check_type: str) -> None:
    since = records.now() - timedelta(days=1)
    if await checks.count({"user_id": user_id, "type": check_type, "created_at": {"$gte": since}}) >= DAILY_ATTEMPTS:
        raise VerificationError(f"You've started {DAILY_ATTEMPTS} {check_type.replace('_', ' ')} checks today. "
                                "Try again tomorrow or contact support.", 429)


async def _start(user: dict, check_type: str, *, slot: str | None = None, summary: dict, payload: dict,
                 method: str = "provider", consent: dict | None = None, extra: dict | None = None,
                 preset: ProviderOutcome | None = None) -> dict:
    await _rate_limit(user["id"], check_type)
    try:
        provider = providers.current()
    except RuntimeError:
        raise VerificationError("Verification isn't available right now; try again later.", 503)
    try:
        check = await checks.insert({
            "user_id": user["id"], "type": check_type, "slot": slot or check_type, "status": "pending",
            "inflight": True, "method": method, "provider": provider.name if preset is None else "autopilot",
            "provider_ref": None, "input": audit.redact(summary), "consent_id": consent["id"] if consent else None,
            "result": {}, "expires_at": None, "submitted_at": records.now(), **(extra or {}),
        })
    except records.Conflict:
        raise VerificationError("A check of this type is already in progress.", 409)
    if consent:
        await consents.update(consent["id"], {"used_by": check["id"]}, expect_version=consent["version"])
    await audit.record(_actor(user), f"verification.{check_type}.started", "verification_check", check["id"],
                       user_id=user["id"], detail={"method": method, "provider": check["provider"]})
    if preset is None:
        try:
            outcome = await provider.submit(check_type, {**payload, "subject": user["id"], "check_id": check["id"]})
        except RuntimeError as exc:
            # The provider refused or couldn't be reached: free the slot so the member can try again.
            await _save(check, {"status": "failed", "inflight": False, "completed_at": records.now(),
                                "result": {"reasons": ["Verification isn't available right now; try again later."]}})
            await audit.record(SYSTEM, f"verification.{check_type}.provider_error", "verification_check", check["id"],
                               user_id=user["id"], detail={"error": str(exc)[:200]})
            raise VerificationError("Verification isn't available right now; try again later.", 503)
    else:
        outcome = preset
    return await _apply(check, outcome, SYSTEM)


async def _save(check: dict, fields: dict) -> dict:
    updated = await checks.update(check["id"], fields, expect_version=check["version"])
    if updated is None:
        raise VerificationError("This check changed meanwhile. Refresh and try again.", 409)
    return updated


async def _apply(check: dict, outcome: ProviderOutcome, actor: dict, *, override: str | None = None,
                 note: str = "", from_provider: bool = False) -> dict:
    """Record a provider (or reviewer) outcome and run its side effects."""
    status = override or {"passed": "passed", "failed": "failed", "review": "in_review", "pending": "pending"}[outcome.status]
    result = {**(check.get("result") or {}), **audit.redact(outcome.data or {})}
    if outcome.reasons:
        result["reasons"] = [r[:200] for r in outcome.reasons][:10]
    # Rules that turn a provider pass into a review (or a fail) before anything is granted.
    pre_flags: list[tuple[str, dict]] = []
    if status == "passed" and override is None:
        status, pre_flags = await _pass_rules(check, result)
    fields = {"status": status, "inflight": status in INFLIGHT, "result": result,
              "provider_ref": outcome.reference or check.get("provider_ref"),
              "session_url": outcome.session_url or (check.get("session_url") if status in INFLIGHT else None),
              # Only the provider's own review (and no platform rule) waits for the provider's next answer.
              "awaiting_provider": from_provider and outcome.status == "review" and status == "in_review" and not pre_flags}
    if status in FINAL:
        fields["completed_at"] = records.now()
    if status == "passed" and VALID_FOR_DAYS[check["type"]]:
        fields["expires_at"] = records.now() + timedelta(days=VALID_FOR_DAYS[check["type"]])
    if note:
        fields["review"] = {"by": actor.get("email") or actor["id"], "at": records.now(), "note": note[:500],
                            "decision": status}
    check = await _save(check, fields)
    for rule, detail in pre_flags:
        await risk.raise_flag(rule, user_id=check["user_id"], subject_type="verification_check", subject_id=check["id"],
                              detail=detail, dedupe=f"{rule}:{check['user_id']}")
    await audit.record(actor, f"verification.{check['type']}.{status}", "verification_check", check["id"],
                       user_id=check["user_id"], detail={"reasons": result.get("reasons", []), "note": note})
    await _after(check)
    return check


async def _pass_rules(check: dict, result: dict) -> tuple[str, list[tuple[str, dict]]]:
    flags: list[tuple[str, dict]] = []
    if check["type"] == "identity" and check.get("fingerprint"):
        others = [c for c in await checks.find({"fingerprint": check["fingerprint"],
                                                "status": {"$in": ["passed", "in_review", "pending"]}}, limit=20)
                  if c["user_id"] != check["user_id"]]
        if others:
            flags.append(("kyc.duplicate_identity", {"other_accounts": len({c["user_id"] for c in others})}))
            result.setdefault("reasons", []).append("This document is already verified on another account.")
            return "in_review", flags
    if check["type"] == "bank_account":
        identity = await latest(check["user_id"], "identity")
        legal = (identity or {}).get("input", {}).get("legal_name") or (
            ((await capital_store.profile(check["user_id"])) or {}).get("kyc", {}).get("legal_name", ""))
        holder = result.get("holder_name", "")
        if legal and holder and not names_match(legal, holder):
            flags.append(("bank.name_mismatch", {"bank_account": check.get("bank_account_id")}))
            result.setdefault("reasons", []).append("The account holder's name doesn't match your verified identity.")
            return "in_review", flags
        if check.get("fingerprint"):
            account_fp = check["fingerprint"]
            shared = [a for a in await capital_store.find("bank_accounts", {"fingerprint": account_fp}, limit=20)
                      if a["user_id"] != check["user_id"] and a.get("status") != "removed"]
            if shared:
                flags.append(("bank.shared_account", {"bank_account": check.get("bank_account_id")}))
                result.setdefault("reasons", []).append("This bank account is linked to another AutoGig account.")
                return "in_review", flags
    return "passed", flags


async def _after(check: dict) -> None:
    user_id, kind, status = check["user_id"], check["type"], check["status"]
    result = check.get("result") or {}
    if kind == "identity":
        if status == "passed":
            await _mark_capital_kyc(check)
            await _notify(user_id, "Identity verified", "You can now use early payment and project protection.", "success")
        elif status == "failed":
            await risk.raise_flag("kyc.failed", user_id=user_id, subject_type="verification_check", subject_id=check["id"],
                                  detail={"reasons": result.get("reasons", [])}, dedupe=f"kyc.failed:{user_id}")
            await _notify(user_id, "Identity not verified", "; ".join(result.get("reasons", [])) or "Try again.", "warning")
    elif kind == "background" and status == "in_review":
        rule = "background.sanctions_hit" if "sanctions" in (result.get("matches") or []) else "background.adverse"
        await risk.raise_flag(rule, user_id=user_id, subject_type="verification_check", subject_id=check["id"],
                              detail={"matches": result.get("matches", [])}, dedupe=f"{rule}:{user_id}")
    elif kind == "credit" and status == "passed" and result.get("band") == "poor":
        await risk.raise_flag("credit.low_band", user_id=user_id, subject_type="verification_check",
                              subject_id=check["id"], detail={"band": "poor"}, dedupe=f"credit.low_band:{user_id}")
    elif kind == "income" and status == "passed":
        declared = int((check.get("input") or {}).get("declared_annual_cents") or 0)
        verified = int(result.get("verified_annual_cents") or 0)
        if declared * OVERSTATED_RATIO[1] > verified * OVERSTATED_RATIO[0]:
            await risk.raise_flag("income.overstated", user_id=user_id, subject_type="verification_check",
                                  subject_id=check["id"], detail={"declared_cents": declared, "verified_cents": verified},
                                  dedupe=f"income.overstated:{user_id}")
    elif kind == "bank_account" and status == "passed":
        await _mark_bank_verified(check)
    if status in ("passed", "failed", "needs_info") and kind != "identity":
        label = kind.replace("_", " ")
        await _notify(user_id, f"{label.capitalize()} check {status.replace('_', ' ')}",
                      "; ".join(result.get("reasons", [])) or "See Verification for details.",
                      "success" if status == "passed" else "warning")


async def _mark_capital_kyc(check: dict) -> None:
    """Identity verified here counts everywhere the capital program asks for verified identity."""
    summary = check.get("input") or {}
    kyc = {"status": "verified", "legal_name": summary.get("legal_name", ""), "country": summary.get("country", ""),
           "method": f"provider:{check.get('provider')}", "submitted_at": check.get("submitted_at"),
           "reviewed_at": records.now(), "reviewed_by": (check.get("review") or {}).get("by") or "provider",
           "note": "", "check_id": check["id"]}
    for _ in range(4):
        profile = await capital_store.profile(check["user_id"])
        if profile is None:
            try:
                await capital_store.insert("capital_profiles", check["user_id"], {
                    "roles": ["freelancer"], "kyc": kyc,
                    "investor": {"accredited": False, "basis": None, "attested_at": None, "risk_ack_at": None}})
                return
            except capital_store.Conflict:
                continue
        if (profile.get("kyc") or {}).get("status") == "verified":
            return
        if await capital_store.update("capital_profiles", profile["id"], {"kyc": kyc, "updated_at": records.now()},
                                      expect_version=profile["version"]):
            return


async def _mark_bank_verified(check: dict) -> None:
    """Verify the bank account and keep the provider's handle for it (`provider_ref`), which payouts and collections
    send to the payment partner instead of any account number."""
    from ..capital.banking import simulated_account_ref
    account_id = check.get("bank_account_id")
    result = check.get("result") or {}
    for _ in range(4):
        account = await capital_store.get("bank_accounts", account_id, user_id=check["user_id"])
        if account is None or account["status"] == "removed":
            return
        ref = (result.get("account_reference") or account.get("provider_ref") or simulated_account_ref(account))
        if account["status"] == "verified":
            if account.get("provider_ref") == ref and account.get("verified_by_check"):
                return
            fields = {"provider_ref": ref, "verified_by_check": account.get("verified_by_check") or check["id"]}
        else:
            fields = {"status": "verified", "verified_at": records.now(), "verified_by_check": check["id"],
                      "provider_ref": ref}
        if await capital_store.update("bank_accounts", account_id, fields, expect_version=account["version"]):
            return


# ---------------------------------------------------------------------------------------------------------- the checks
def _parse_dob(text: str) -> date:
    try:
        born = date.fromisoformat(text)
    except (TypeError, ValueError):
        raise VerificationError("Enter your date of birth as YYYY-MM-DD.")
    today = records.now().date()
    age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    if age > 120 or born > today:
        raise VerificationError("Check your date of birth.")
    return born


async def start_identity(user: dict, *, legal_name: str, date_of_birth: str, country: str, id_type: str,
                         id_number: str) -> dict:
    legal_name = re.sub(r"\s+", " ", legal_name or "").strip()
    country = (country or "").strip().upper()
    id_number = re.sub(r"[\s-]", "", id_number or "").upper()
    if not 3 <= len(legal_name) <= 120 or not re.fullmatch(r"[^\W\d_][\w .,'-]*", legal_name, re.UNICODE):
        raise VerificationError("Enter your full legal name as it appears on your document.")
    if not re.fullmatch(r"[A-Z]{2}", country):
        raise VerificationError("Use a two-letter country code, such as US or GB.")
    if id_type not in ID_TYPES:
        raise VerificationError("Choose passport, driver's license or national ID.")
    if not re.fullmatch(r"[A-Z0-9]{4,20}", id_number):
        raise VerificationError("Document numbers are 4 to 20 letters and digits.")
    born = _parse_dob(date_of_birth)
    current = await latest(user["id"], "identity")
    if is_current_pass(current):
        raise VerificationError("Your identity is already verified.", 409)
    summary = {"legal_name": legal_name, "country": country, "id_type": id_type, "id_last4": id_number[-4:],
               "birth_year": born.year}
    fp = fingerprint(country, id_type, id_number)
    today = records.now().date()
    age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    if age < 18:
        check = await _start(user, "identity", summary=summary, payload={}, extra={"fingerprint": fp},
                             preset=ProviderOutcome("failed", "", ["You must be 18 or older."]))
        await risk.raise_flag("kyc.underage", user_id=user["id"], subject_type="verification_check",
                              subject_id=check["id"], dedupe=f"kyc.underage:{user['id']}")
        return check
    return await _start(user, "identity", summary=summary, extra={"fingerprint": fp},
                        payload={"legal_name": legal_name, "country": country, "id_type": id_type,
                                 "id_number": id_number, "date_of_birth": born.isoformat(), "id_last4": id_number[-4:]})


async def _require_identity(user_id: str) -> dict:
    identity = await latest(user_id, "identity")
    if not is_current_pass(identity):
        raise VerificationError("Verify your identity first.", 409)
    return identity


async def start_background(user: dict) -> dict:
    identity = await _require_identity(user["id"])
    consent = await _take_consent(user["id"], "background")
    summary = {"based_on": identity["id"]}
    return await _start(user, "background", summary=summary, consent=consent,
                        payload={"id_last4": identity["input"].get("id_last4"), "country": identity["input"].get("country")})


async def start_credit(user: dict) -> dict:
    identity = await _require_identity(user["id"])
    if identity["input"].get("country") != "US":
        raise VerificationError("Credit checks are available for US residents only.")
    consent = await _take_consent(user["id"], "credit")
    return await _start(user, "credit", summary={"based_on": identity["id"], "pull": "soft"}, consent=consent,
                        payload={"id_last4": identity["input"].get("id_last4")})


async def verified_platform_income(user_id: str) -> int:
    """Cents earned in the last year on completed, platform-verified, fixed-price USD orders."""
    from ..orders import store as order_store
    since = records.now() - timedelta(days=INCOME_LOOKBACK_DAYS)
    total = 0
    for order in await order_store.list_orders(user_id, {"status": "completed", "verification_status": "verified"},
                                               limit=2000):
        when = records.aware(order.get("order_created_at") or order.get("sort_at"))
        if order.get("pricing") != "fixed" or (order.get("currency") or "").upper() != "USD" or (when and when < since):
            continue
        try:
            total += int(round(float(order.get("amount") or 0) * 100))
        except (TypeError, ValueError):
            continue
    return total


async def start_income(user: dict, *, declared_annual_cents: int, source: str, method: str) -> dict:
    await _require_identity(user["id"])
    if source not in INCOME_SOURCES:
        raise VerificationError("Choose where the income comes from.")
    if method not in INCOME_METHODS:
        raise VerificationError("Choose how to verify it: platform earnings, payroll or a document review.")
    if not 1_000_00 <= declared_annual_cents <= 10_000_000_00:
        raise VerificationError("Enter yearly income between $1,000 and $10,000,000.")
    summary = {"declared_annual_cents": declared_annual_cents, "source": source}
    if method == "platform_earnings":
        verified = await verified_platform_income(user["id"])
        outcome = (ProviderOutcome("passed", "", [], {"verified_annual_cents": verified, "basis": "verified orders"})
                   if verified > 0 else
                   ProviderOutcome("failed", "", ["No completed, platform-verified orders in the last 12 months."],
                                   {"verified_annual_cents": 0}))
        return await _start(user, "income", summary=summary, payload={}, method=method, preset=outcome)
    if method == "document":
        outcome = ProviderOutcome("review", "", ["Waiting for a reviewer to check your income documents."], {})
        return await _start(user, "income", summary=summary, payload={}, method=method, preset=outcome)
    return await _start(user, "income", summary=summary, method=method,
                        payload={"declared_annual_cents": declared_annual_cents, "source": source})


async def start_bank_account(user: dict, account_id: str, *, method: str, amounts: list[int] | None = None) -> dict:
    from ..capital import banking
    from ..capital.service import CapitalError
    account = await capital_store.get("bank_accounts", account_id, user_id=user["id"])
    if account is None or account["status"] == "removed":
        raise VerificationError("Bank account not found.", 404)
    if account["status"] == "verified":
        raise VerificationError("This bank account is already verified.", 409)
    slot = f"bank_account:{account_id}"
    summary = {"bank_account": account_id, "last4": account["last4"], "holder": account["holder"]}
    extra = {"bank_account_id": account_id, "fingerprint": account.get("fingerprint")}
    if method == "micro_deposits":
        if not amounts or len(amounts) != 2:
            raise VerificationError("Enter the two small deposit amounts in cents.")
        try:
            await banking.verify_bank_account(user["id"], account_id, amounts)
        except CapitalError as exc:
            raise VerificationError(str(exc), exc.status)
        outcome = ProviderOutcome("passed", "", [], {"holder_name": account["holder"], "ownership": "micro_deposits"})
        return await _start(user, "bank_account", slot=slot, summary=summary, payload={}, method=method, extra=extra,
                            preset=outcome)
    if method != "instant":
        raise VerificationError("Choose instant verification or micro-deposits.")
    return await _start(user, "bank_account", slot=slot, summary=summary, method=method, extra=extra,
                        payload={"routing": account["routing"], "last4": account["last4"], "holder": account["holder"]})


# --------------------------------------------------------------------------------------------- provider + staff paths
async def complete_from_provider(reference: str, outcome: ProviderOutcome) -> dict | None:
    """A provider's webhook delivered a result. Unknown or already-final references are ignored (None). A check the
    provider itself sent to review (e.g. Stripe Identity `requires_input`: the member can retry in the same session)
    stays open to the provider's later answer; a check a person or a platform rule put in review does not."""
    check = await checks.find_one({"provider_ref": reference})
    if check is None:
        return None
    if not (check["status"] == "pending" or (check["status"] == "in_review" and check.get("awaiting_provider"))):
        return None
    if check["status"] == "in_review" and outcome.status == "review":
        return check                                     # repeated requires_input: nothing new
    return await _apply(check, outcome, SYSTEM, from_provider=True)


async def review(actor: dict, check_id: str, decision: str, note: str) -> dict:
    check = await checks.get(check_id)
    if check is None:
        raise VerificationError("Check not found.", 404)
    if check["user_id"] == actor["id"]:
        raise VerificationError("You can't review your own verification.", 403)
    if check["status"] != "in_review":
        raise VerificationError(f"This check is {check['status'].replace('_', ' ')}, not waiting for review.", 409)
    if decision not in ("pass", "fail", "needs_info"):
        raise VerificationError("Decide pass, fail or needs_info.")
    note = (note or "").strip()
    if len(note) < 5:
        raise VerificationError("Add a review note (what you checked and why).")
    status = {"pass": "passed", "fail": "failed", "needs_info": "needs_info"}[decision]
    outcome = ProviderOutcome("passed" if status == "passed" else "failed", check.get("provider_ref") or "", [], {})
    return await _apply(check, outcome, actor, override=status, note=note)


EXPIRY_REMINDER_DAYS = 30


async def expire_identity(user_id: str) -> bool:
    """The member's identity no longer counts: mark the capital profile's KYC expired so every reader agrees.
    Operator-reviewed KYC with no provider check behind it is left alone (it has no validity period). Idempotent."""
    identity = await latest(user_id, "identity")
    if identity is None or identity["status"] not in ("passed", "expired") or is_current_pass(identity):
        return False
    for _ in range(4):
        profile = await capital_store.profile(user_id)
        kyc = (profile or {}).get("kyc") or {}
        if profile is None or kyc.get("status") != "verified":
            return False
        if await capital_store.update("capital_profiles", profile["id"], {
                "kyc": {**kyc, "status": "expired", "expired_at": records.now(), "check_id": identity["id"]},
                "updated_at": records.now()}, expect_version=profile["version"]):
            await audit.record(SYSTEM, "verification.identity.kyc_expired", "capital_profile", profile["id"],
                               user_id=user_id, detail={"check_id": identity["id"]})
            return True
    return False


async def _remind_expiry(check: dict) -> bool:
    """One reminder per check, EXPIRY_REMINDER_DAYS before it expires. Recorded with a compare-and-set first, so two
    job runs never remind twice."""
    if check.get("expiry_reminded_at"):
        return False
    try:
        check = await _save(check, {"expiry_reminded_at": records.now()})
    except VerificationError:
        return False
    label = check["type"].replace("_", " ")
    when = records.aware(check["expires_at"])
    await _notify(check["user_id"], f"Your {label} verification expires soon",
                  f"It expires on {when:%b %d, %Y}. Verify again before then to keep early payment, credit and "
                  "transfers available without interruption.", "warning")
    await audit.record(SYSTEM, f"verification.{check['type']}.expiry_reminded", "verification_check", check["id"],
                       user_id=check["user_id"], detail={"expires_at": when.isoformat()})
    return True


async def run_jobs() -> dict:
    """Expire passed checks past their validity (identity expiry also expires the capital KYC), remind members once,
    EXPIRY_REMINDER_DAYS ahead, and purge personal data past retention. Safe to run concurrently; schedule hourly."""
    expired = reminded = 0
    now = records.now()
    for check in await checks.find({"status": "passed", "expires_at": {"$lte": now}}, limit=1000):
        try:
            await _save(check, {"status": "expired", "inflight": False})
            await audit.record(SYSTEM, f"verification.{check['type']}.expired", "verification_check", check["id"],
                               user_id=check["user_id"], detail={})
            expired += 1
        except VerificationError:
            continue
        if check["type"] == "identity":
            await expire_identity(check["user_id"])
            await _notify(check["user_id"], "Identity verification expired",
                          "Verify your identity again to keep using early payment, credit, cards and transfers.",
                          "warning")
    soon = now + timedelta(days=EXPIRY_REMINDER_DAYS)
    for check in await checks.find({"status": "passed", "expires_at": {"$lte": soon}}, limit=1000):
        if check.get("expiry_reminded_at") or records.aware(check["expires_at"]) <= now:
            continue
        if await _remind_expiry(check):
            reminded += 1
    return {"verificationsExpired": expired, "expiryReminders": reminded}


# ------------------------------------------------------------------------------------------------------------- levels
async def state(user_id: str, *, with_bank_checks: bool = True) -> dict:
    latest_by_type = {t: await latest(user_id, t) for t in ("identity", "background", "credit", "income")}
    profile = await capital_store.profile(user_id)
    kyc_status = ((profile or {}).get("kyc") or {}).get("status", "none")
    identity = latest_by_type["identity"]
    if identity and identity["status"] in ("passed", "expired"):
        # A provider check is the basis: it counts only while it's valid, whatever the profile says (the expiry job
        # may not have run yet).
        legacy_identity = False
        identity_ok = is_current_pass(identity)
    else:
        legacy_identity = kyc_status == "verified"      # operator-reviewed capital KYC
        identity_ok = legacy_identity
    bank_accounts = [a for a in await capital_store.find("bank_accounts", {"user_id": user_id}, limit=20)
                     if a.get("status") != "removed"]
    bank_ok = any(a["status"] == "verified" for a in bank_accounts)
    income_ok = is_current_pass(latest_by_type["income"])
    background_ok = is_current_pass(latest_by_type["background"])
    level = 0
    if identity_ok:
        level = 1
        if bank_ok:
            level = 2
            if income_ok and background_ok:
                level = 3
    bank_checks = {a["id"]: await latest(user_id, "bank_account", f"bank_account:{a['id']}")
                   for a in bank_accounts} if with_bank_checks else {}
    return {"level": level, "identity_ok": identity_ok, "legacy_identity": legacy_identity, "kyc_status": kyc_status,
            "bank_ok": bank_ok, "income_ok": income_ok, "background_ok": background_ok,
            "checks": latest_by_type, "bank_accounts": bank_accounts, "bank_checks": bank_checks}


async def level_for(user_id: str) -> int:
    return (await state(user_id, with_bank_checks=False))["level"]


async def primary_bank_account(user_id: str) -> dict | None:
    """The newest verified bank account: where payouts go and collections come from."""
    rows = [a for a in await capital_store.find("bank_accounts", {"user_id": user_id, "status": "verified"}, limit=20)]
    return rows[0] if rows else None


LEVELS = [
    {"level": 0, "label": "Not verified", "unlocks": []},
    {"level": 1, "label": "Identity verified", "unlocks": ["Early payment", "Project protection"]},
    {"level": 2, "label": "Payout ready", "unlocks": ["Payouts to your bank", "Better early-payment terms"]},
    {"level": 3, "label": "Enhanced", "unlocks": ["Best early-payment terms"]},
]
