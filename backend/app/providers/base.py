"""Interfaces a payment or card partner adapter implements.

Adapters are thin: they translate one outbox operation (or card request) into the partner's API call and the
partner's answer into a RailResult. They hold no state of their own and must be idempotent on the operation's
`idem_key` (send it as the partner's idempotency key), because the outbox retries after timeouts.
"""
from dataclasses import dataclass, field
from typing import Protocol

RESULT_STATUSES = ("submitted", "settled", "failed")


@dataclass
class RailResult:
    status: str                    # submitted (partner accepted; settlement comes by webhook) | settled | failed
    reference: str = ""            # the partner's id for the transfer
    error: str = ""
    retryable: bool = False        # a failed call that may succeed later (timeout, 5xx, rate limit)
    data: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.status not in RESULT_STATUSES:
            raise ValueError(f"Unknown rail result {self.status}")


class PaymentRails(Protocol):
    """Bank payouts (money out to a member's verified bank account) and collections (money in from it)."""
    name: str
    live: bool

    async def submit(self, operation: dict) -> RailResult: ...


@dataclass
class IssuedCard:
    reference: str                 # the issuer's card id
    last4: str


class CardIssuing(Protocol):
    """Virtual debit cards on the Autopilot USD balance. Authorizations arrive as `card.authorization.request`
    webhooks and are decided by capital/cards.py with the card's own controls and the ledger balance check."""
    name: str
    live: bool

    async def create_card(self, *, user_id: str, name_on_card: str, idem_key: str) -> IssuedCard: ...

    async def set_status(self, reference: str, status: str) -> None: ...
