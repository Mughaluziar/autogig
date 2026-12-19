"""Record collections for the Protection & Benefits Center (app/records.py: string ids, versioned compare-and-set, unique
constraints enforced identically in MongoDB and in memory). Every collection is classified in datarights.DATA_MAP.

Money is integer cents. Statuses are closed sets declared next to each collection.
"""
from .. import records
from ..records import Unique

# Member's protection profile: only what product matching needs (no date of birth: an age band; no address: a region).
profiles = records.collection(
    "protection_profiles",
    uniques=[Unique(("user_id",), "one_protection_profile", "This profile already exists.")])

consents = records.collection(
    "protection_consents",
    uniques=[Unique(("user_id", "kind"), "one_live_consent_per_kind", "This permission is already recorded.",
                    partial={"live": True})],
    indexes=[[("user_id", 1), ("created_at", -1)]])

partners = records.collection(
    "protection_partners",
    uniques=[Unique(("slug",), "one_partner_per_slug", "A partner with this id already exists.")])

# Every call to a partner: what, when, how long, the outcome. Stores a hash of the payload, never the payload.
partner_calls = records.collection(
    "protection_partner_calls",
    uniques=[Unique(("partner", "idem"), "one_partner_call_per_key", "This partner request was already sent.",
                    partial={"idem": {"$type": "string"}})],
    indexes=[[("partner", 1), ("created_at", -1)], [("status", 1), ("created_at", -1)]])

QUOTE_STATUSES = ("received", "expired", "used")
quotes = records.collection(
    "insurance_quotes",
    uniques=[Unique(("user_id", "idem"), "one_quote_per_request", "This quote was already requested.")],
    indexes=[[("user_id", 1), ("created_at", -1)]])

# selected -> submitted -> pending_provider -> active -> cancel_requested -> cancelled | lapsed | expired
#                                          \-> rejected
ENROLLMENT_STATUSES = ("submitted", "pending_provider", "active", "cancel_requested", "cancelled", "lapsed",
                       "rejected", "expired")
OPEN_ENROLLMENT = ("submitted", "pending_provider", "active", "cancel_requested")
enrollments = records.collection(
    "insurance_enrollments",
    uniques=[Unique(("user_id", "idem"), "one_enrollment_per_request", "This enrollment was already submitted."),
             Unique(("user_id", "product_id", "kind"), "one_open_enrollment_per_product",
                    "You already have this plan or an application for it.", partial={"open": True}),
             Unique(("partner", "provider_ref"), "one_enrollment_per_policy", "This policy is already linked.",
                    partial={"provider_ref": {"$type": "string"}})],
    indexes=[[("user_id", 1), ("created_at", -1)], [("status", 1), ("updated_at", 1)], [("application_ref", 1)]])

premiums = records.collection(
    "insurance_premiums",
    uniques=[Unique(("enrollment_id", "period"), "one_premium_per_period", "This premium period is already recorded.")],
    indexes=[[("user_id", 1), ("created_at", -1)], [("partner", 1), ("remitted", 1)]])

CLAIM_STATUSES = ("submitted", "under_review", "decided", "closed", "unavailable")
claims = records.collection(
    "insurance_claims",
    uniques=[Unique(("user_id", "idem"), "one_claim_per_request", "This claim was already submitted.")],
    indexes=[[("user_id", 1), ("created_at", -1)], [("partner_claim_ref", 1)]])

documents = records.collection(
    "insurance_documents",
    uniques=[Unique(("enrollment_id", "partner_doc_ref"), "one_document_per_ref", "This document is already stored.")],
    indexes=[[("user_id", 1), ("created_at", -1)]])

commissions = records.collection(
    "insurance_commissions",
    uniques=[Unique(("partner", "reference"), "one_commission_per_reference", "This commission is already recorded.")],
    indexes=[[("partner", 1), ("status", 1)], [("created_at", -1)]])

# The product catalogue staff manage (products.py): seeded from each insurance partner's adapter, then edited or hidden.
products = records.collection(
    "protection_products",
    uniques=[Unique(("product_id",), "one_product_record_per_id", "This product already exists.")],
    indexes=[[("partner", 1)]])

# Statements a partner sends (policies, premiums, commissions, payouts), matched both ways against AutoGig's records
# (statements.py). One import per partner and file hash, and per partner and period.
partner_statements = records.collection(
    "protection_partner_statements",
    uniques=[Unique(("partner", "digest"), "one_statement_per_file", "This statement was already imported."),
             Unique(("partner", "period"), "one_statement_per_period", "A statement for this period is already imported.",
                    partial={"superseded": False})],
    indexes=[[("partner", 1), ("created_at", -1)]])

sponsored_programs = records.collection("sponsored_programs", indexes=[[("status", 1)]])

assistance_applications = records.collection(
    "assistance_applications",
    uniques=[Unique(("user_id", "kind"), "one_open_assistance_application",
                    "You already have an open request of this kind.", partial={"open": True})],
    indexes=[[("user_id", 1), ("created_at", -1)], [("status", 1), ("created_at", 1)]])

assistance_documents = records.collection("assistance_documents", indexes=[[("application_id", 1)]])

savings_accounts = records.collection(
    "savings_accounts",
    uniques=[Unique(("user_id",), "one_savings_link", "Your savings account is already linked.",
                    partial={"live": True})])

savings_transfers = records.collection(
    "savings_transfers",
    uniques=[Unique(("user_id", "source", "pocket"), "one_transfer_per_source_pocket",
                    "This contribution is already recorded.")],
    indexes=[[("user_id", 1), ("created_at", -1)], [("status", 1)]])

legal_requests = records.collection(
    "legal_requests",
    uniques=[Unique(("user_id", "idem"), "one_legal_request_per_key", "This request was already sent.")],
    indexes=[[("user_id", 1), ("created_at", -1)]])

cyber_incidents = records.collection("cyber_incidents", indexes=[[("user_id", 1), ("created_at", -1)],
                                                                 [("status", 1)]])

monitoring = records.collection(
    "identity_monitoring",
    uniques=[Unique(("user_id",), "one_monitoring_enrollment", "Identity monitoring is already on.",
                    partial={"live": True})])

retirement_links = records.collection(
    "retirement_links",
    uniques=[Unique(("user_id", "partner", "account_type"), "one_retirement_link", "This account is already linked.",
                    partial={"live": True})])

alerts = records.collection(
    "protection_alerts",
    uniques=[Unique(("user_id", "dedupe"), "one_alert_per_key", "This alert was already sent.")],
    indexes=[[("user_id", 1), ("created_at", -1)]])

settings = records.collection(
    "protection_settings",
    uniques=[Unique(("key",), "one_protection_setting_per_key", "This setting already exists.")])

scores = records.collection(
    "protection_scores",
    uniques=[Unique(("user_id", "month"), "one_safety_score_per_month", "This month's score is already saved.")],
    indexes=[[("user_id", 1), ("month", -1)]])

assessments = records.collection("funding_assessments", indexes=[[("user_id", 1), ("created_at", -1)]])

facilities = records.collection(
    "liquidity_facilities",
    uniques=[Unique(("pool", "program"), "one_facility_per_pool_program", "This facility already exists.")])

allocations = records.collection(
    "liquidity_allocations",
    indexes=[[("facility_id", 1), ("created_at", -1)], [("status", 1)]])


def all_names() -> list[str]:
    return sorted(c.name for c in records._REGISTRY.values()
                  if c.name.startswith(("protection_", "insurance_", "sponsored_", "assistance_", "savings_", "legal_",
                                        "cyber_", "identity_monitoring", "retirement_", "funding_", "liquidity_")))
