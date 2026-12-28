"""Record collections for the insurance partner portal (app/records.py)."""
from .. import records
from ..records import Unique

PROVIDER_STATUSES = ("pending", "approved", "rejected", "suspended")
providers = records.collection(
    "insurer_providers",
    uniques=[Unique(("user_id",), "one_provider_per_account", "This account already has a provider profile.")],
    indexes=[[("status", 1), ("created_at", 1)]])

DOC_KINDS = ("license", "registration", "authority_letter", "other")
documents = records.collection("insurer_documents", indexes=[[("provider_id", 1), ("created_at", -1)]])

PRODUCT_STATUSES = ("draft", "in_review", "approved", "rejected", "suspended")
products = records.collection("insurer_products", indexes=[[("provider_id", 1)], [("status", 1), ("published", 1)]])

APPLICATION_STATUSES = ("submitted", "under_review", "info_requested", "approved", "declined", "withdrawn")
OPEN_APPLICATION = ("submitted", "under_review", "info_requested", "approved")
applications = records.collection(
    "insurer_applications",
    uniques=[Unique(("user_id", "product_id"), "one_open_application_per_product",
                    "You already have an open application or interest for this product.", partial={"open": True})],
    indexes=[[("provider_id", 1), ("created_at", -1)], [("user_id", 1), ("created_at", -1)]])

messages = records.collection("insurer_messages", indexes=[[("application_id", 1), ("created_at", 1)]])

views = records.collection(
    "insurer_views",
    uniques=[Unique(("product_id", "user_id", "day"), "one_view_per_day", "Already counted.")])

entitlements = records.collection(
    "insurer_entitlements",
    uniques=[Unique(("plan",), "one_entitlement_per_plan", "This plan is already configured.")])
