"""What a protection partner adapter implements. Adapters are thin translators between AutoGig's records and one
partner's API; they keep no state, and every mutating call carries an idempotency key the partner must honour, because
the call wrapper retries after a timeout.

Hard rules for every adapter (enforced again by the services that call them)
  * an adapter never reports coverage as active by itself: `apply` returns "pending_provider" at best, and only a
    `policy_status` (or a signed webhook) carrying the insurer's policy reference and effective date activates it;
  * timeouts, 5xx answers and unreadable replies raise PartnerUnavailable, which callers treat as "unknown, try again",
    never as a confirmation;
  * business refusals (declined, not eligible in that state) raise PartnerRefused with a reason the member can read.
"""
from dataclasses import asdict, dataclass, field
from typing import Protocol

CAPABILITIES = ("insurance", "legal", "bank", "retirement", "identity", "payout")


class PartnerUnavailable(Exception):
    """The partner could not be reached or answered unreadably. Nothing is known; retry later."""


class PartnerRefused(Exception):
    """The partner answered and said no (declined, not available, invalid request)."""


@dataclass
class QuoteResult:
    reference: str
    premium_cents: int
    period: str = "month"
    coverage: dict = field(default_factory=dict)
    expires_in_days: int = 7

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class ApplicationResult:
    status: str                     # pending_provider | rejected
    application_ref: str
    reason: str = ""

    def __post_init__(self):
        if self.status not in ("pending_provider", "rejected"):
            raise ValueError("An application is pending with the provider or rejected; never active on submission.")


POLICY_STATES = ("pending", "issued", "rejected", "cancelled", "lapsed")


@dataclass
class PolicyStatus:
    state: str                      # pending | issued | rejected | cancelled | lapsed
    provider_ref: str = ""
    effective_date: str = ""        # YYYY-MM-DD, the insurer's
    expires_on: str = ""
    renewal_date: str = ""
    reason: str = ""
    documents: list = field(default_factory=list)   # [{ref, name, kind}]

    def __post_init__(self):
        if self.state not in POLICY_STATES:
            raise ValueError(f"Unknown policy state {self.state}")


@dataclass
class ClaimResult:
    reference: str
    status: str                     # submitted | under_review | decided | closed
    decision: str = ""              # approved | partially_approved | denied (the insurer's, copied)
    insurer_paid_cents: int = 0
    note: str = ""


class InsurancePartner(Protocol):
    slug: str
    live: bool

    def products(self) -> list[dict]: ...
    async def quote(self, product: dict, profile: dict, option: str, answers: dict, idem: str) -> QuoteResult: ...
    async def apply(self, quote_ref: str, applicant: dict, idem: str) -> ApplicationResult: ...
    async def policy_status(self, application_ref: str) -> PolicyStatus: ...
    async def cancel(self, provider_ref: str, idem: str) -> dict: ...
    async def submit_claim(self, provider_ref: str, claim: dict, idem: str) -> ClaimResult: ...
    async def claim_status(self, claim_ref: str) -> ClaimResult: ...
    async def document(self, provider_ref: str, doc_ref: str) -> tuple[str, bytes]: ...


class LegalPartner(Protocol):
    def services(self) -> list[dict]: ...
    async def request(self, service: str, member: dict, summary: str, idem: str) -> dict: ...


class BankPartner(Protocol):
    async def open_account(self, member: dict, idem: str) -> dict: ...
    async def transfer(self, account_ref: str, pocket: str, amount_cents: int, direction: str, idem: str) -> dict: ...


class RetirementPartner(Protocol):
    def account_types(self) -> list[dict]: ...
    async def link(self, member: dict, account_type: str, idem: str) -> dict: ...


class IdentityPartner(Protocol):
    async def enroll(self, member: dict, idem: str) -> dict: ...
    async def cancel(self, reference: str, idem: str) -> dict: ...


class PayoutPartner(Protocol):
    async def pay(self, recipient: dict, amount_cents: int, memo: str, idem: str) -> dict: ...
