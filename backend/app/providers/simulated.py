"""Simulated adapters. Nothing leaves the server.

SimulatedRails settles every operation at once (or, with async_mode=True, answers `submitted` and expects an
`operation.settled` webhook, which lets staging exercise the signed webhook path end to end).
SimulatedCardIssuer hands out a reference and random last four digits; no card number exists.
"""
import hashlib
import secrets

from .base import IssuedCard, RailResult


class SimulatedRails:
    name = "simulated"
    live = False

    def __init__(self, *, async_mode: bool = False):
        self.async_mode = async_mode

    async def submit(self, operation: dict) -> RailResult:
        reference = "sim_tr_" + hashlib.sha256(operation["idem_key"].encode()).hexdigest()[:20]
        return RailResult("submitted" if self.async_mode else "settled", reference)


class SimulatedCardIssuer:
    name = "simulated"
    live = False

    async def create_card(self, *, user_id: str, name_on_card: str, idem_key: str) -> IssuedCard:
        return IssuedCard(reference="sim_card_" + hashlib.sha256(idem_key.encode()).hexdigest()[:20],
                          last4=f"{secrets.randbelow(10_000):04d}")

    async def set_status(self, reference: str, status: str) -> None:
        return None
