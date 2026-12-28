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

Adapters: simulated (default) and stripe_identity (StripeIdentityProvider below; credential-gated).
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


class StripeIdentityProvider:
    """Stripe Identity (document + matching selfie), over the REST API with httpx (no SDK), like payments/stripe_api.py.

    identity   creates a VerificationSession (POST /v1/identity/verification_sessions, type=document,
               options[document][require_matching_selfie]=true, metadata user_id/check_id, Idempotency-Key
               `autogig-identity-<check id>`) and answers `pending` with the hosted `session_url`. The member completes
               the capture there; the result arrives as a signed webhook (providers/webhooks.py, Stripe-Signature):
               identity.verification_session.verified -> passed, requires_input -> review, canceled -> failed.
    others     Stripe Identity only verifies documents: background, credit, bank-account and income checks answer
               `review` (a person decides) until a partner for them is added. Nothing is simulated in this mode.

    Key: STRIPE_IDENTITY_SECRET_KEY, else STRIPE_SECRET_KEY. Selected only when VERIFICATION_PROVIDER=stripe_identity
    AND FINANCE_PROVIDERS_APPROVED=true (current() refuses otherwise); a live key (sk_live_/rk_live_) is also refused
    here unless that approval is set. Only the session id and status are kept, never the verified outputs.
    """
    name = "stripe_identity"
    API_BASE = "https://api.stripe.com/v1"
    STRIPE_VERSION = "2024-06-20"

    def __init__(self):
        settings = get_settings()
        self.key = (settings.stripe_identity_secret_key or settings.stripe_secret_key or "").strip()
        self.return_url = (settings.stripe_identity_return_url or "").strip()
        if not self.key:
            raise RuntimeError("Stripe Identity needs STRIPE_IDENTITY_SECRET_KEY (or STRIPE_SECRET_KEY).")
        self.live = self.key.startswith(("sk_live_", "rk_live_"))
        if self.live and not settings.finance_providers_approved:
            raise RuntimeError("A live Stripe Identity key needs FINANCE_PROVIDERS_APPROVED=true.")

    async def _post(self, path: str, form: dict, idempotency_key: str) -> tuple[int, dict]:
        import httpx
        headers = {"Authorization": f"Bearer {self.key}", "Stripe-Version": self.STRIPE_VERSION,
                   "Idempotency-Key": idempotency_key}
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0)) as client:
            res = await client.post(f"{self.API_BASE}{path}", data=form, headers=headers)
        try:
            body = res.json()
        except ValueError:
            body = {}
        return res.status_code, body

    async def submit(self, check_type: str, payload: dict) -> ProviderOutcome:
        if check_type != "identity":
            return ProviderOutcome("review", "", [f"No automated provider runs {check_type.replace('_', ' ')} checks yet; "
                                                  "a reviewer will decide."], {"provider_scope": "identity_only"})
        check_id = str(payload.get("check_id") or "")
        form = {"type": "document", "options[document][require_matching_selfie]": "true",
                "metadata[user_id]": str(payload.get("subject") or ""), "metadata[check_id]": check_id}
        if self.return_url:
            form["return_url"] = self.return_url
        try:
            status, body = await self._post("/identity/verification_sessions", form, f"autogig-identity-{check_id}")
        except Exception as exc:  # network failure: nothing was created (or the idempotency key replays it later)
            raise RuntimeError(f"Stripe Identity couldn't be reached ({type(exc).__name__}).") from exc
        if status >= 400 or not str(body.get("id") or "").startswith("vs_"):
            message = ((body.get("error") or {}).get("message") or f"HTTP {status}")[:200]
            raise RuntimeError(f"Stripe Identity refused the session: {message}")
        return ProviderOutcome("pending", body["id"], [], {"session_status": str(body.get("status") or "")[:40]},
                               session_url=body.get("url"))


ADAPTERS = {"simulated": SimulatedVerificationProvider, "stripe_identity": StripeIdentityProvider}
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
