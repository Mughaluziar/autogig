"""Retention of verification and credit personal data.

After a decision plus VERIFICATION_RETENTION_YEARS (default 5):
  verification checks   the personal summary (legal name, country, birth year, document type and last four), the
                        provider's results, the document fingerprint and any hosted-session link are removed; the
                        check keeps its type, status, dates and provider reference. A pass that is still valid is kept.
  consents              the IP address and user agent are removed; the disclosure version and its hash stay.
  credit documents      deleted (the files themselves), once the application was decided and any agreement on it
                        is repaid or defaulted.
Audit records (compliance/audit.py and the credit audit) are never purged: each purge adds one.

`run_verification_retention()` is idempotent and safe to run concurrently; schedule it daily.
"""
from datetime import timedelta

from .. import records
from ..capital import store as capital_store
from ..compliance import audit
from ..compliance.permissions import SYSTEM
from ..config import get_settings
from . import service

BATCH = 1000
CLOSED_APPLICATION = ("declined", "rejected", "withdrawn", "expired")
CLOSED_AGREEMENT = ("repaid", "defaulted", "cancelled")


def cutoff():
    years = max(1, int(get_settings().verification_retention_years))
    return records.now() - timedelta(days=365 * years)


async def _purge_checks(before) -> int:
    purged = 0
    for check in await service.checks.find({"completed_at": {"$lte": before}, "purged_at": {"$exists": False}},
                                           limit=BATCH):
        if check["status"] not in service.FINAL or service.is_current_pass(check):
            continue
        reasons = (check.get("result") or {}).get("reasons", [])
        updated = await service.checks.update(check["id"], {
            "input": {"purged": True}, "result": {"purged": True, "reasons": reasons[:3]}, "fingerprint": None,
            "session_url": None, "review": None, "purged_at": records.now()}, expect_version=check["version"])
        if updated:
            purged += 1
            await audit.record(SYSTEM, "verification.data_purged", "verification_check", check["id"],
                               user_id=check["user_id"], detail={"type": check["type"], "retention": "verification"})
    return purged


async def _purge_consents(before) -> int:
    purged = 0
    for consent in await service.consents.find({"created_at": {"$lte": before}, "purged_at": {"$exists": False}},
                                               limit=BATCH):
        if await service.consents.update(consent["id"], {"ip": "", "user_agent": "", "purged_at": records.now()},
                                         expect_version=consent["version"]):
            purged += 1
    return purged


async def _decided_at(app: dict):
    """When the application's outcome became final (None while it, or its agreement, is still open)."""
    if app["status"] in CLOSED_APPLICATION:
        return capital_store.aware((app.get("decision") or {}).get("at") or app.get("accepted_at") or app["created_at"])
    if app["status"] == "accepted":
        rows = await capital_store.find("credit_agreements", {"application_id": app["id"]}, limit=1)
        if rows and rows[0]["status"] in CLOSED_AGREEMENT:
            agr = rows[0]
            last = max((capital_store.aware(r["at"]) for r in agr.get("repayments") or []), default=None)
            return capital_store.aware(agr.get("closed_at")) or last or capital_store.aware(agr["created_at"])
    return None


async def _purge_credit_documents(before) -> int:
    from ..credit import service as credit
    purged, apps = 0, {}
    for doc in await capital_store.find("credit_documents", {}, limit=5000):
        app_id = doc["application_id"]
        if app_id not in apps:
            app = await capital_store.get("credit_applications", app_id)
            apps[app_id] = await _decided_at(app) if app else capital_store.aware(doc["created_at"])
        decided = apps[app_id]
        if decided is None or decided > before:
            continue
        await capital_store.delete("credit_documents", doc["id"])
        await credit.audit({"id": "system", "role": "system"}, "document_purged", "credit_document", doc["id"],
                           {"application_id": app_id, "retention": "verification"})
        purged += 1
    return purged


async def run_verification_retention() -> dict:
    before = cutoff()
    return {"checksPurged": await _purge_checks(before), "consentsPurged": await _purge_consents(before),
            "creditDocumentsPurged": await _purge_credit_documents(before),
            "retentionYears": max(1, int(get_settings().verification_retention_years))}
