"""The member's Protection & Benefits Center in one read, and their records export.

The wallet view keeps every kind of value on its own card and never adds them up (acceptance test AT-12): insurance is
cover, not money; savings belong to the member and sit at a bank partner; an advance is money owed; a grant is money
received. A single "total" would mix things that are legally and financially different.
"""
from .. import records
from ..capital import store as capital_store
from ..credit import service as credit
from . import (assistance, career, catalog, consents, cyber, entitlements, fieldcrypt, funding, insurance, ledger,
               legal, savings, score, sponsored, store)


async def dashboard(user: dict) -> dict:
    uid = user["id"]
    rights = await entitlements.for_user(uid)
    safety = await score.score(uid)
    adv = await funding.assess(user)
    bridge = await funding.mine(uid)
    open_agr = next((a for a in bridge["agreements"] if a["status"] in credit.OPEN_AGREEMENT), None)
    enr = await store.enrollments.find({"user_id": uid}, limit=100)
    active = [e for e in enr if insurance.coverage_state(e)["covered"]]
    pending = [e for e in enr if e["status"] in ("submitted", "pending_provider")]
    sav = await savings.summary(uid)
    assist = await assistance.mine(uid)
    paid_grants = [a for a in assist if a["status"] == "paid"]
    legal_left = rights["legalConsultsPerYear"] - await legal.used_this_year(uid)
    incidents = [i for i in await cyber.incidents(uid) if i["status"] == "open"]
    plan = await career.plan(user)
    family_products = [p for p in await insurance.all_products() if p["category"] in ("paid_family_leave", "dependent", "life")]
    sections = [
        {"id": "insurance", "title": "Insurance", "status": f"{len(active)} active, {len(pending)} waiting for the insurer",
         "tone": "good" if active else "neutral"},
        {"id": "emergency", "title": "Emergency assistance",
         "status": f"{sum(a['status'] in assistance.OPEN for a in assist)} open request(s)", "tone": "neutral"},
        {"id": "savings", "title": "Savings", "status": "Linked" if sav["linked"] else "Not set up",
         "tone": "good" if sav["linked"] else "neutral"},
        {"id": "advances", "title": "Safety Net advances",
         "status": ("Repaying" if open_agr else f"Up to ${adv['limitCents'] / 100:,.0f} available" if adv["eligible"]
                    else "Not available yet"), "tone": "warn" if open_agr and open_agr["status"] == "late" else "neutral"},
        {"id": "legal", "title": "Legal protection", "status": f"{max(0, legal_left)} included consultation(s) left this year",
         "tone": "neutral"},
        {"id": "cyber", "title": "Cybersecurity", "status": f"{len(incidents)} open incident(s)" if incidents else "Free checks ready",
         "tone": "warn" if incidents else "good"},
        {"id": "retirement", "title": "Retirement", "status": "Planner ready", "tone": "neutral"},
        {"id": "family", "title": "Family benefits", "status": f"{len(family_products)} plan(s) to compare", "tone": "neutral"},
        {"id": "career", "title": "Career support", "status": {"steady": "Income steady", "gap": "Income gap: plan ready",
                                                              "long_gap": "Long gap: plan ready",
                                                              "starting": "Getting started"}[plan["stage"]],
         "tone": "warn" if plan["stage"] in ("gap", "long_gap") else "neutral"},
    ]
    wallet = [
        {"id": "coverage", "label": "Insurance cover", "kind": "coverage", "count": len(active),
         "note": "Cover, not money. Confirmed by the insurer."},
        {"id": "savings", "label": "Savings at the bank partner", "kind": "member_money", "cents": sav["totalCents"],
         "note": "Yours, held by the bank partner, not by AutoGig."},
        {"id": "advance", "label": "Safety Net advance owed", "kind": "debt",
         "cents": credit.total_open(open_agr["schedule"]) if open_agr else 0, "note": "Money you repay."},
        {"id": "grants", "label": "Assistance grants received", "kind": "grant",
         "cents": sum(a["amount_cents"] for a in paid_grants), "note": "Grants are not repaid."},
    ]
    return {
        "membership": {"plan": rights["plan"], "tier": rights["tier"], "benefits": rights["benefits"]},
        "sections": sections, "wallet": wallet, "walletNote": "These are different kinds of value, so they are never added together.",
        "safetyScore": safety, "advance": {"eligible": adv["eligible"], "limitCents": adv["limitCents"],
                                           "tier": adv["ranking"]["tier"], "reasons": adv["reasons"][:3]},
        "alerts": [a for a in await score.alerts(uid) if not a.get("read")][:10],
        "sponsored": [p for p in await sponsored.for_member(uid) if p["qualifies"] or p["enrollment"]],
        "settlement": "simulated", "notice": catalog.SIMULATED, "sectionsCatalog": catalog.SECTIONS,
    }


def _strip(rows: list[dict], *drop: str) -> list[dict]:
    return [{k: v for k, v in r.items() if k not in ("data", "version", *drop)} for r in rows]


async def export(user_id: str) -> dict:
    """Everything the center holds about the member (AT-11). Document bodies are listed, not inlined."""
    journal = [e async for e in ledger.journal(user_id=user_id)]
    apps = [a for a in await capital_store.find("credit_applications", {"user_id": user_id}, limit=200)
            if credit.product_of(a) == funding.PRODUCT]
    agrs = [a for a in await capital_store.find("credit_agreements", {"user_id": user_id}, limit=200)
            if credit.product_of(a) == funding.PRODUCT]
    return {
        "exportedAt": records.now(), "settlement": "simulated",
        "profile": await insurance.get_profile(user_id),
        "consents": _strip(await consents.listing(user_id)),
        "insurance": {
            "quotes": _strip(await store.quotes.find({"user_id": user_id}, limit=500)),
            "enrollments": _strip(await store.enrollments.find({"user_id": user_id}, limit=500)),
            "premiums": _strip(await store.premiums.find({"user_id": user_id}, limit=2000)),
            "claims": _strip(fieldcrypt.open_rows(await store.claims.find({"user_id": user_id}, limit=500), "description")),
            "documents": _strip(await store.documents.find({"user_id": user_id}, limit=500), "body"),
        },
        "assistance": {"applications": _strip(await store.assistance_applications.find({"user_id": user_id}, limit=200)),
                       "documents": _strip(await store.assistance_documents.find({"user_id": user_id}, limit=200))},
        "advances": {"applications": _strip(apps, "applicant_email"), "agreements": _strip(agrs),
                     "assessments": _strip(await store.assessments.find({"user_id": user_id}, limit=100))},
        "savings": {"accounts": _strip(await store.savings_accounts.find({"user_id": user_id}, limit=10), "baseline_refs"),
                    "transfers": _strip(await store.savings_transfers.find({"user_id": user_id}, limit=5000))},
        "legal": _strip(await legal.mine(user_id)),
        "cyber": {"incidents": _strip(await cyber.incidents(user_id)),
                  "monitoring": _strip(await store.monitoring.find({"user_id": user_id}, limit=10))},
        "retirement": _strip(await store.retirement_links.find({"user_id": user_id}, limit=20)),
        "alerts": _strip(await store.alerts.find({"user_id": user_id}, limit=500)),
        "safetyScores": _strip(await store.scores.find({"user_id": user_id}, limit=60)),
        "ledgerEntries": journal,
    }


__all__ = ["dashboard", "export"]
