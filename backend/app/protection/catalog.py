"""What the Protection & Benefits Center offers, in words a member reads, and the rules those words must follow.

Every customer-facing sentence about protection lives here or in a disclosure, so one test (tests/test_protection_*)
can lint it: no guaranteed payouts, no "insured" before an insurer confirms, no investment-return promises, and every
simulated feature says it is simulated.
"""
import hashlib
import re

SIMULATED = ("Simulated: AutoGig is testing this with sandbox partners. No policy is issued, no money moves and no "
             "decision here is real until a licensed partner is contracted.")

SECTIONS: tuple[dict, ...] = (
    {"id": "insurance", "title": "Insurance", "summary": "Compare and enroll in coverage from licensed partners: "
     "accident, health, disability, income protection, liability, cyber, equipment and commercial auto.",
     "phase": 1, "partner": "Licensed broker, agency or carrier"},
    {"id": "emergency", "title": "Emergency assistance", "summary": "Apply for a platform-funded grant after a "
     "qualifying hardship, medical expense, equipment loss or fraud. Grants are not loans.", "phase": 2,
     "partner": "Grant administrator and payout partner"},
    {"id": "savings", "title": "Savings and tax set-aside", "summary": "Send a share of each payment to emergency, "
     "long-term or tax pockets held by a bank partner in your name.", "phase": 2, "partner": "Bank partner"},
    {"id": "advances", "title": "Safety Net advances", "summary": "A repayable advance for a low-income stretch, based on "
     "your verified earnings history, for a small flat fee. Not insurance.", "phase": 2, "partner": "Lending partner"},
    {"id": "legal", "title": "Legal protection", "summary": "Contract reviews, nonpayment help, IP and business-formation "
     "consultations through a legal network.", "phase": 1, "partner": "Legal services network"},
    {"id": "cyber", "title": "Cybersecurity and fraud", "summary": "Scam checks, account security, client verification, "
     "identity monitoring and help after an incident.", "phase": 1, "partner": "Identity protection provider"},
    {"id": "retirement", "title": "Retirement", "summary": "Learn about and connect SEP IRA, Solo 401(k), Roth and "
     "Traditional IRA accounts at established providers.", "phase": 3, "partner": "Retirement provider"},
    {"id": "family", "title": "Family benefits", "summary": "Paid family leave options where available, dependent and "
     "family health coverage, and bereavement assistance.", "phase": 3, "partner": "Broker and benefits administrator"},
    {"id": "career", "title": "Career support", "summary": "Training credits, profile and portfolio help, job matching and "
     "mentorship when work slows down.", "phase": 1, "partner": "Training providers"},
)
SECTION_IDS = tuple(s["id"] for s in SECTIONS)

# Insurance categories. `sponsorable`: may be offered as platform-sponsored coverage. Health-type categories never are:
# a pooled health arrangement across independent workers can be a MEWA (docs/protection-benefits-center.md).
CATEGORIES: dict[str, dict] = {
    "accident": {"label": "Accident insurance", "protects": "Qualifying accidental injuries", "sponsorable": True,
                 "section": "insurance"},
    "health": {"label": "Health insurance", "protects": "Medical expenses", "sponsorable": False, "section": "insurance"},
    "dental": {"label": "Dental insurance", "protects": "Dental expenses", "sponsorable": False, "section": "insurance"},
    "vision": {"label": "Vision insurance", "protects": "Vision expenses", "sponsorable": False, "section": "insurance"},
    "disability_short": {"label": "Short-term disability", "protects": "Qualifying temporary inability to work",
                         "sponsorable": False, "section": "insurance"},
    "disability_long": {"label": "Long-term disability", "protects": "Extended inability to work", "sponsorable": False,
                        "section": "insurance"},
    "income_protection": {"label": "Income protection", "protects": "Part of your income during a covered illness or "
                          "injury, as the policy defines it", "sponsorable": False, "section": "insurance"},
    "life": {"label": "Life insurance", "protects": "Financial protection for your beneficiaries", "sponsorable": False,
             "section": "family"},
    "occupational_accident": {"label": "Occupational accident", "protects": "Injuries while working", "sponsorable": True,
                              "section": "insurance"},
    "professional_liability": {"label": "Professional liability (E&O)", "protects": "Claims about your professional "
                               "services", "sponsorable": True, "section": "insurance"},
    "general_liability": {"label": "General liability", "protects": "Qualifying third-party injury or property claims",
                          "sponsorable": True, "section": "insurance"},
    "cyber_liability": {"label": "Cyber liability", "protects": "Qualifying cyber-related losses", "sponsorable": True,
                        "section": "cyber"},
    "equipment": {"label": "Business equipment", "protects": "Laptops, monitors and work equipment", "sponsorable": True,
                  "section": "insurance"},
    "commercial_auto": {"label": "Commercial auto", "protects": "A vehicle used for work", "sponsorable": False,
                        "section": "insurance"},
    "business_interruption": {"label": "Business interruption", "protects": "Covered events that stop your business, "
                              "where a suitable policy exists", "sponsorable": False, "section": "insurance"},
    "paid_family_leave": {"label": "Paid family leave", "protects": "Income during qualifying family leave, where "
                          "available", "sponsorable": False, "section": "family"},
    "dependent": {"label": "Dependent coverage", "protects": "Coverage for your dependents", "sponsorable": False,
                  "section": "family"},
}
HEALTH_TYPE = ("health", "dental", "vision", "dependent", "paid_family_leave")

OCCUPATIONS = ("developer", "designer", "writer", "marketer", "consultant", "video", "virtual_assistant", "other")
AGE_BANDS = ("18-29", "30-39", "40-49", "50-59", "60+")
POCKETS = ("emergency", "long_term", "tax")
ASSISTANCE_KINDS = {
    "medical": {"label": "Emergency medical expense", "max_cents": 1_000_00},
    "hardship": {"label": "Temporary hardship", "max_cents": 750_00},
    "equipment": {"label": "Emergency equipment replacement", "max_cents": 1_000_00},
    "fraud_recovery": {"label": "Support after account compromise or fraud", "max_cents": 500_00},
    "bereavement": {"label": "Bereavement assistance", "max_cents": 750_00},
}

DISCLOSURES: dict[str, dict] = {
    "insurance_marketplace": {
        "version": "2026-12-15", "title": "Insurance marketplace disclosure",
        "text": ("AutoGig is not an insurance company. Quotes, policies and claims decisions come from the licensed "
                 "insurance partner named on each plan. Choosing or applying for a plan does not mean you are covered: "
                 "coverage starts only when the insurer issues the policy and its effective date arrives, as shown on "
                 "your coverage page. The insurer decides and pays claims. AutoGig may receive a commission from the "
                 "partner; it does not change your premium. " + SIMULATED)},
    "data_sharing": {
        "version": "2026-12-15", "title": "Sharing your details with a partner",
        "text": ("To give you a quote, enroll you, open an account or arrange a consultation, AutoGig sends the partner "
                 "the details that request needs (for example your country, region, occupation and age band, and for "
                 "enrollment your name and email). Nothing is sent to a partner you have not agreed to, and you can "
                 "withdraw this permission at any time; requests already sent are not recalled. " + SIMULATED)},
    "income_bridge": {
        "version": "2026-12-15", "title": "Safety Net advance terms",
        "text": ("A Safety Net advance is money you repay. It is not insurance, not a grant and not income replacement. "
                 "The fee is a flat amount shown before you accept, not a percentage that grows; there is no interest "
                 "and no late fee in this pilot. Missed installments make the agreement late, and 60 days after a missed "
                 "installment it is in default, which ends access to new advances. Your limit is based on verified "
                 "earnings and repayment history and can change. " + SIMULATED)},
    "assistance_program": {
        "version": "2026-12-15", "title": "Emergency assistance program rules",
        "text": ("Emergency assistance grants come from a limited budget AutoGig sets aside. They are not insurance, not "
                 "a loan and not an entitlement: each request is checked against published rules and decided by an "
                 "authorised reviewer, and the program can run out of budget. You do not repay a grant. Grants may "
                 "have tax consequences for you. " + SIMULATED)},
    "savings": {
        "version": "2026-12-15", "title": "Savings pockets disclosure",
        "text": ("Savings pockets are accounts at AutoGig's bank partner, in your name. AutoGig does not hold your money. "
                 "Deposit insurance applies only if and as the bank partner's account terms say. Tax set-aside is a "
                 "saving tool, not tax advice. " + SIMULATED)},
    "legal_referral": {
        "version": "2026-12-15", "title": "Legal network referral",
        "text": ("Consultations are provided by independent lawyers in a partner network, not by AutoGig. AutoGig does "
                 "not give legal advice and is not a party to your matter. " + SIMULATED)},
    "identity_monitoring": {
        "version": "2026-12-15", "title": "Identity monitoring",
        "text": ("Identity monitoring is provided by a partner that watches for signs your details are misused and alerts "
                 "you. It cannot prevent every misuse. " + SIMULATED)},
    "retirement": {
        "version": "2026-12-15", "title": "Retirement accounts",
        "text": ("Retirement accounts are opened and held at an established provider, not at AutoGig. Eligibility and "
                 "contribution limits depend on your situation and current tax rules; check them with the provider or "
                 "a tax professional. Nothing here is investment or tax advice. " + SIMULATED)},
    "sponsored_coverage": {
        "version": "2026-12-15", "title": "Platform-sponsored coverage",
        "text": ("While you meet the activity rule shown, AutoGig may pay for the coverage named, through the insurer "
                 "named. It is active only after the insurer confirms your certificate, and it ends when the activity "
                 "rule stops being met or the program ends. " + SIMULATED)},
}


def disclosure_hash(doc_id: str) -> str:
    d = DISCLOSURES[doc_id]
    return hashlib.sha256(f"{doc_id}|{d['version']}|{d['text']}".encode()).hexdigest()


# Wording a member must never read about protection (lint target). Case-insensitive.
BANNED_PHRASES = (
    r"\bguarantee(d|s)?\b(?![- ]free)", r"\brisk[- ]free\b", r"\bfully covered\b", r"\byou are insured\b",
    r"\binstant(ly)? (approved|covered)\b", r"\bfree money\b", r"\bearn(s|ing)? \d", r"\bAPY\b", r"\byield\b",
    r"\bno credit check\b", r"\bunemployment (insurance|benefits?)\b",
)
_BANNED = [re.compile(p, re.I) for p in BANNED_PHRASES]


def lint(text: str) -> list[str]:
    """Banned phrases found in `text` (the copy rule from the blueprint: no guaranteed payouts or returns)."""
    return [m.group(0) for rx in _BANNED for m in [rx.search(text)] if m]


def all_copy() -> list[tuple[str, str]]:
    out = [(f"section:{s['id']}", s["summary"]) for s in SECTIONS]
    out += [(f"category:{k}", f"{v['label']}. {v['protects']}") for k, v in CATEGORIES.items()]
    out += [(f"disclosure:{k}", d["text"]) for k, d in DISCLOSURES.items()]
    out += [(f"assistance:{k}", v["label"]) for k, v in ASSISTANCE_KINDS.items()]
    return out


# ------------------------------------------------------------------------------------------------- jurisdictions
def region_key(country: str, region: str = "") -> str:
    country = (country or "").strip().upper()[:2]
    region = (region or "").strip().upper()[:3]
    return f"{country}-{region}" if region else country


def available_in(jurisdictions: list[str], country: str, region: str = "") -> bool:
    """Product jurisdictions are "US-CA" (one state), "US-*" (every state) or "GB" (whole country)."""
    country = (country or "").strip().upper()[:2]
    region = (region or "").strip().upper()[:3]
    if not country:
        return False
    for j in jurisdictions:
        j = j.upper()
        if j == country or j == f"{country}-*" or (region and j == f"{country}-{region}"):
            return True
    return False


def recommended_categories(profile: dict) -> list[str]:
    """Which categories to show first, from the protection profile (never a judgement of the person)."""
    occ = profile.get("occupation") or "other"
    rec = ["accident", "health", "disability_short", "professional_liability", "equipment", "cyber_liability"]
    if occ in ("developer", "consultant", "marketer"):
        rec.insert(3, "cyber_liability")
    if profile.get("work_vehicle"):
        rec.append("commercial_auto")
    if int(profile.get("dependents") or 0) > 0:
        rec += ["life", "dependent", "paid_family_leave"]
    if profile.get("work_setting") == "onsite":
        rec.insert(1, "occupational_accident")
        rec.append("general_liability")
    seen: list[str] = []
    for c in rec:
        if c not in seen:
            seen.append(c)
    return seen
