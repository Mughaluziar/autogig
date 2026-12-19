"""Verification providers.

A provider runs one check and answers with a ProviderOutcome. Real KYC, background-check and credit bureaus are
asynchronous: they answer `pending` with a reference (often with a hosted `session_url` where the person photographs
their document), then deliver the result to the signed webhook (routers/providers.py -> service.complete_from_provider).
The service handles both shapes, so adding a partner is: write an adapter here, register it in ADAPTERS, map its
webhook payload in providers/webhooks.py, and set VERIFICATION_PROVIDER once FINANCE_PROVIDERS_APPROVED is true.

Simulated provider test values (like a sandbox's magic numbers):
  identity      document number ending 0000 -> failed; 1111 -> review (selfie match too low); otherwise passed
  background    identity document ending 2222 -> review (records found); 9999 -> review with a sanctions match
  credit        identity document ending 3333 -> band "poor"; otherwise a band derived from the account id
  bank_account  "instant" returns the holder name the bank has on file (the name entered when linking)
  income        "payroll" passes when the declared income is at most $250,000; otherwise review
With async=True every check answers `pending` and the result comes later through complete_from_provider.
"""
import hashlib
from dataclasses import dataclass, field
from typing import Protocol
from uuid import uuid4

from ..config import get_settings

OUTCOMES = ("passed", "failed", "review", "pending")
CREDIT_BANDS = ("excellent", "good", "fair", "poor")


@dataclass
class ProviderOutcome:
    status: str                      # passed | failed | review | pending
    reference: str
    reasons: list[str] = field(default_factory=list)
    data: dict = field(default_factory=dict)  # non-sensitive results only: band, matches, holder name, amounts
    session_url: str | None = None

    def __post_init__(self):
        if self.status not in OUTCOMES:
            raise ValueError(f"Unknown provider outcome {self.status}")


class VerificationProvider(Protocol):
    name: str
    live: bool

    async def submit(self, check_type: str, payload: dict) -> ProviderOutcome: ...


class SimulatedVerificationProvider:
    name = "simulated"
    live = False

    def __init__(self, *, async_mode: bool = False):
        self.async_mode = async_mode

    def outcome(self, check_type: str, payload: dict) -> ProviderOutcome:
        """The result this provider gives (now, or later through the webhook in async mode)."""
        ref = f"sim_{check_type}_{uuid4().hex[:16]}"
        last4 = str(payload.get("id_last4") or "")
        if check_type == "identity":
            if last4 == "0000":
                return ProviderOutcome("failed", ref, ["The document couldn't be verified."])
            if last4 == "1111":
                return ProviderOutcome("review", ref, ["The selfie didn't match the document closely enough."],
                                       {"selfie_match": "low"})
            return ProviderOutcome("passed", ref, [], {"document": "authentic", "selfie_match": "high"})
        if check_type == "background":
            if last4 == "9999":
                return ProviderOutcome("review", ref, ["Possible match on a sanctions list."], {"matches": ["sanctions"]})
            if last4 == "2222":
                return ProviderOutcome("review", ref, ["Records found that need review."], {"matches": ["court_record"]})
            return ProviderOutcome("passed", ref, [], {"matches": [], "result": "clear"})
        if check_type == "credit":
            if last4 == "3333":
                band = "poor"
            else:
                band = CREDIT_BANDS[int(hashlib.sha256(str(payload.get("subject", "")).encode()).hexdigest(), 16) % 3]
            return ProviderOutcome("passed", ref, [], {"band": band, "pull": "soft"})
        if check_type == "bank_account":
            account_ref = "sim_ba_" + hashlib.sha256(f"{payload.get('subject')}:{payload.get('routing')}:"
                                                      f"{payload.get('last4')}".encode()).hexdigest()[:20]
            return ProviderOutcome("passed", ref, [], {"holder_name": payload.get("holder", ""), "ownership": "confirmed",
                                                       "account_reference": account_ref})
        if check_type == "income":
            declared = int(payload.get("declared_annual_cents") or 0)
            if declared > 250_000_00:
                return ProviderOutcome("review", ref, ["Declared income needs a document review."],
                                       {"verified_annual_cents": 0})
            return ProviderOutcome("passed", ref, [], {"verified_annual_cents": declared})
        raise ValueError(f"Unknown check type {check_type}")

    async def submit(self, check_type: str, payload: dict) -> ProviderOutcome:
        result = self.outcome(check_type, payload)
        if self.async_mode:
            _pending_results[result.reference] = result
            return ProviderOutcome("pending", result.reference, [], {}, session_url=None)
        return result


# Results the async simulated provider will "deliver" later (tests and staging drive them through the webhook).
_pending_results: dict[str, ProviderOutcome] = {}


def pending_result(reference: str) -> ProviderOutcome | None:
    return _pending_results.pop(reference, None)


ADAPTERS = {"simulated": SimulatedVerificationProvider}
_override: VerificationProvider | None = None


def use(provider: VerificationProvider | None) -> None:
    """Swap the provider (tests, or a staging harness). None restores the configured one."""
    global _override
    _override = provider


def current() -> VerificationProvider:
    if _override is not None:
        return _override
    name = (get_settings().verification_provider or "simulated").strip().lower()
    if name not in ADAPTERS:
        raise RuntimeError(f"VERIFICATION_PROVIDER={name!r} has no adapter; only {', '.join(ADAPTERS)} exists.")
    if name != "simulated" and not get_settings().finance_providers_approved:
        raise RuntimeError("A live verification provider needs FINANCE_PROVIDERS_APPROVED=true.")
    return ADAPTERS[name]()
