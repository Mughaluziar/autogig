"""Versioned disclosures and consents.

A consent records which disclosure version (and its hash) the member accepted, when, and a hash of the network address,
so it proves what they saw without keeping the address. Kinds:
  disclosure:<doc_id>        the member accepted a product disclosure (insurance_marketplace, income_bridge, ...)
  data_sharing:<partner>     the member allows AutoGig to send that partner what a request needs

No partner call happens without a live data-sharing consent for that partner (`require`), and a revoked one blocks new
calls straight away. A disclosure whose text changed (new version) needs accepting again. Every grant and revoke is
written to the compliance audit log.
"""
import hashlib

from .. import records
from ..compliance import audit
from . import catalog
from .store import consents


class ConsentRequired(Exception):
    def __init__(self, message: str, kind: str):
        super().__init__(message)
        self.kind = kind
        self.status = 428


def _ip_hash(ip: str) -> str:
    return hashlib.sha256(f"protection-consent|{ip}".encode()).hexdigest()[:24] if ip else ""


def _doc_for(kind: str) -> tuple[str, dict]:
    doc_id = "data_sharing" if kind.startswith("data_sharing:") else kind.removeprefix("disclosure:")
    if doc_id not in catalog.DISCLOSURES:
        raise ValueError(f"Unknown consent kind {kind}")
    return doc_id, catalog.DISCLOSURES[doc_id]


async def live(user_id: str, kind: str) -> dict | None:
    row = await consents.find_one({"user_id": user_id, "kind": kind, "live": True})
    if not row:
        return None
    doc_id, doc = _doc_for(kind)
    return row if row.get("doc_version") == doc["version"] else None


async def grant(user: dict, kind: str, *, version: str, ip: str = "") -> dict:
    doc_id, doc = _doc_for(kind)
    if kind.startswith("data_sharing:"):
        from .partners import registry
        from .partners.base import PartnerRefused
        try:
            await registry.get(kind.split(":", 1)[1])
        except PartnerRefused:
            raise ValueError("Unknown partner.")
    if version != doc["version"]:
        raise ConsentRequired("This disclosure was updated. Read the current version and accept it again.", kind)
    current = await consents.find_one({"user_id": user["id"], "kind": kind, "live": True})
    if current and current.get("doc_version") == version:
        return current
    if current:
        await consents.update(current["id"], {"live": False, "revoked_at": records.now(), "superseded": True},
                              expect_version=current["version"])
    try:
        row = await consents.insert({"user_id": user["id"], "kind": kind, "doc_id": doc_id, "doc_version": version,
                                     "hash": catalog.disclosure_hash(doc_id), "live": True, "granted_at": records.now(),
                                     "ip_hash": _ip_hash(ip)})
    except records.Conflict:
        row = await consents.find_one({"user_id": user["id"], "kind": kind, "live": True})
    await audit.record({"id": user["id"], "email": user.get("email", ""), "kind": "user"}, "protection.consent_granted",
                       "protection_consent", row["id"], user_id=user["id"], detail={"kind": kind, "version": version})
    return row


async def revoke(user: dict, kind: str) -> dict | None:
    current = await consents.find_one({"user_id": user["id"], "kind": kind, "live": True})
    if not current:
        return None
    out = await consents.update(current["id"], {"live": False, "revoked_at": records.now()},
                                expect_version=current["version"])
    await audit.record({"id": user["id"], "email": user.get("email", ""), "kind": "user"}, "protection.consent_revoked",
                       "protection_consent", current["id"], user_id=user["id"], detail={"kind": kind})
    return out


async def require(user_id: str, *kinds: str) -> None:
    for kind in kinds:
        if not await live(user_id, kind):
            doc_id, doc = _doc_for(kind)
            raise ConsentRequired(f"Accept \"{doc['title']}\" (version {doc['version']}) first.", kind)


async def listing(user_id: str) -> list[dict]:
    return await consents.find({"user_id": user_id}, limit=500)
