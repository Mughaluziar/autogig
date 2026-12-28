"""Simulated (sandbox) partners. Deterministic and stateless: every reference encodes what the partner "decided", so
polling gives the same answer after a restart in either storage mode. Clearly fictional names; nothing here is a real
company, product or price. Indicative premiums are illustrations, not offers.

Behaviour
  quote          premium = base for the option x region factor x age/setting factors, rounded to cents
  apply          "pending_provider" with an application reference; products marked manual stay pending until a signed
                 partner event decides them (as real underwriting would)
  policy_status  auto-underwritten applications are issued on the first poll, effective the application date, for a year
  cancel         confirmed immediately, effective today
  claims         stay under review until the insurer decides by event: AutoGig never decides or pays a claim

Tests inject failures with `inject(slug, op, kind)`: kind "timeout" or "garbled" raise PartnerUnavailable on that
partner's next `op` call; "refuse" raises PartnerRefused.
"""
import hashlib
from datetime import date, datetime, timedelta, timezone

from .base import ApplicationResult, ClaimResult, PartnerRefused, PartnerUnavailable, PolicyStatus, QuoteResult

US_STATES = "US-*"

# slug -> partner record defaults (stored in protection_partners on first use; operators can edit status and contacts).
DEFAULT_PARTNERS: tuple[dict, ...] = (
    {"slug": "sandbox_broker", "name": "Sandbox Benefits Broker (simulated)", "kind": "broker",
     "capabilities": ["insurance"], "jurisdictions": [US_STATES], "commission_bps": 1_000,
     "premium_collection": "direct"},
    {"slug": "sandbox_carrier", "name": "Sandbox Business Carrier (simulated)", "kind": "carrier",
     "capabilities": ["insurance"], "commission_bps": 1_250, "premium_collection": "agency_bill",
     "jurisdictions": ["US-CA", "US-NY", "US-TX", "US-FL", "US-WA", "US-IL", "CA", "GB"]},
    {"slug": "sandbox_global", "name": "Sandbox Global Freelancer Cover (simulated)", "kind": "mga",
     "capabilities": ["insurance"], "commission_bps": 800, "premium_collection": "direct",
     "jurisdictions": ["GB", "CA", "PK", "IN", "PH", "NG", "DE", "FR", "ES", "MX", "BR", "AU"]},
    {"slug": "sandbox_legal", "name": "Sandbox Legal Network (simulated)", "kind": "legal_network",
     "capabilities": ["legal"], "jurisdictions": [US_STATES, "GB", "CA"], "commission_bps": 0},
    {"slug": "sandbox_bank", "name": "Sandbox Bank Partner (simulated)", "kind": "bank",
     "capabilities": ["bank"], "jurisdictions": [US_STATES], "commission_bps": 0},
    {"slug": "sandbox_retirement", "name": "Sandbox Retirement Provider (simulated)", "kind": "retirement",
     "capabilities": ["retirement"], "jurisdictions": [US_STATES], "commission_bps": 0},
    {"slug": "sandbox_identity", "name": "Sandbox Identity Protection (simulated)", "kind": "identity",
     "capabilities": ["identity"], "jurisdictions": [US_STATES, "GB", "CA"], "commission_bps": 0},
    {"slug": "sandbox_payouts", "name": "Sandbox Payout Partner (simulated)", "kind": "payout",
     "capabilities": ["payout"], "jurisdictions": [US_STATES, "GB", "CA", "PK", "IN", "PH"], "commission_bps": 0},
)


def _p(code, category, name, options, *, manual=False, requires=None, jurisdictions=None, waiting_days=0,
       exclusions="Pre-existing conditions and intentional acts are excluded; see the policy wording."):
    return {"code": code, "category": category, "name": name, "options": options, "manual": manual,
            "requires": requires or {}, "jurisdictions": jurisdictions, "waiting_days": waiting_days,
            "exclusions": exclusions}


def _o(key, label, limit_cents, base_cents, deductible_cents=0):
    return {"key": key, "label": label, "limit_cents": limit_cents, "base_premium_cents": base_cents,
            "deductible_cents": deductible_cents}


PRODUCTS: dict[str, list[dict]] = {
    "sandbox_broker": [
        _p("accident", "accident", "Accident Plan", [_o("basic", "Basic", 10_000_00, 12_00), _o("plus", "Plus", 25_000_00, 24_00)]),
        _p("health_marketplace", "health", "Individual Health Plan finder",
           [_o("bronze", "Bronze tier", 0, 320_00, 7_000_00), _o("silver", "Silver tier", 0, 450_00, 4_500_00)],
           exclusions="Plans, networks and subsidies vary by state; the insurer's plan documents decide coverage."),
        _p("dental", "dental", "Dental Plan", [_o("basic", "Preventive", 1_000_00, 28_00), _o("plus", "Comprehensive", 2_000_00, 45_00)]),
        _p("vision", "vision", "Vision Plan", [_o("basic", "Basic", 300_00, 9_00), _o("plus", "Plus", 600_00, 15_00)]),
        _p("std", "disability_short", "Short-Term Disability", [_o("60", "60% of income, up to $3,000/mo", 3_000_00, 35_00),
                                                                _o("70", "70% of income, up to $4,000/mo", 4_000_00, 55_00)],
           waiting_days=14),
        _p("ltd", "disability_long", "Long-Term Disability", [_o("60", "60% of income, up to $5,000/mo", 5_000_00, 45_00)],
           manual=True, waiting_days=90),
        _p("income", "income_protection", "Income Protection", [_o("basic", "Up to $2,500/mo for 6 months", 2_500_00, 40_00),
                                                                _o("plus", "Up to $4,000/mo for 12 months", 4_000_00, 65_00)],
           waiting_days=30),
        _p("term_life", "life", "Term Life", [_o("250k", "$250,000", 250_000_00, 18_00), _o("500k", "$500,000", 500_000_00, 32_00)],
           manual=True),
        _p("pfl", "paid_family_leave", "Paid Family Leave Option", [_o("basic", "Up to 8 weeks", 0, 15_00)],
           jurisdictions=["US-CA", "US-NY", "US-WA", "US-NJ", "US-MA"]),
        _p("dependents", "dependent", "Dependent Health Add-on", [_o("basic", "Per dependent", 0, 60_00)]),
    ],
    "sandbox_carrier": [
        _p("eo", "professional_liability", "Professional Liability (E&O)",
           [_o("250k", "$250,000 per claim", 250_000_00, 29_00, 1_000_00), _o("1m", "$1,000,000 per claim", 1_000_000_00, 49_00, 1_000_00)]),
        _p("gl", "general_liability", "General Liability", [_o("1m", "$1,000,000 per occurrence", 1_000_000_00, 25_00, 500_00)]),
        _p("cyber", "cyber_liability", "Cyber Liability", [_o("100k", "$100,000", 100_000_00, 22_00, 1_000_00),
                                                          _o("250k", "$250,000", 250_000_00, 38_00, 1_000_00)]),
        _p("equipment", "equipment", "Business Equipment", [_o("3k", "Up to $3,000", 3_000_00, 9_00, 100_00),
                                                            _o("7k", "Up to $7,500", 7_500_00, 18_00, 250_00)]),
        _p("auto", "commercial_auto", "Commercial Auto", [_o("std", "State minimum plus", 0, 90_00, 500_00)],
           requires={"work_vehicle": True}, jurisdictions=["US-CA", "US-NY", "US-TX", "US-FL", "US-WA", "US-IL"]),
        _p("bi", "business_interruption", "Business Interruption", [_o("basic", "Up to $10,000", 10_000_00, 19_00, 500_00)]),
        _p("occ", "occupational_accident", "Occupational Accident", [_o("basic", "Up to $50,000", 50_000_00, 15_00),
                                                                     _o("plus", "Up to $100,000", 100_000_00, 26_00)]),
    ],
    "sandbox_global": [
        _p("accident", "accident", "Global Accident Cover", [_o("basic", "Basic", 10_000_00, 9_00), _o("plus", "Plus", 20_000_00, 18_00)]),
        _p("equipment", "equipment", "Global Equipment Cover", [_o("basic", "Up to $2,500", 2_500_00, 7_00, 100_00)]),
        _p("eo", "professional_liability", "Global Professional Indemnity", [_o("250k", "$250,000", 250_000_00, 24_00, 1_000_00)]),
        _p("health", "health", "International Health", [_o("core", "Core", 0, 90_00, 500_00), _o("full", "Full", 0, 150_00, 250_00)],
           manual=True),
        _p("income", "income_protection", "Global Income Protection", [_o("basic", "Up to $2,000/mo for 6 months", 2_000_00, 35_00)],
           waiting_days=30),
    ],
}

LEGAL_SERVICES = (
    {"id": "contract_review", "label": "Contract review", "minutes": 45, "list_price_cents": 149_00},
    {"id": "nonpayment", "label": "Client nonpayment guidance", "minutes": 30, "list_price_cents": 99_00},
    {"id": "ip", "label": "Copyright and IP consultation", "minutes": 45, "list_price_cents": 149_00},
    {"id": "formation", "label": "Business formation consultation", "minutes": 45, "list_price_cents": 149_00},
    {"id": "tax", "label": "Tax consultation", "minutes": 30, "list_price_cents": 99_00},
    {"id": "dispute_referral", "label": "Dispute resolution referral", "minutes": 20, "list_price_cents": 0},
)

RETIREMENT_TYPES = (
    {"id": "sep_ira", "label": "SEP IRA", "about": "An IRA a self-employed person funds as their own employer."},
    {"id": "solo_401k", "label": "Solo 401(k)", "about": "A one-participant 401(k) for a business owner with no employees "
     "other than a spouse."},
    {"id": "roth_ira", "label": "Roth IRA", "about": "After-tax contributions; income limits apply."},
    {"id": "traditional_ira", "label": "Traditional IRA", "about": "Contributions may be deductible depending on your "
     "situation."},
)

_faults: dict[tuple[str, str], list[str]] = {}


def inject(slug: str, op: str, kind: str) -> None:
    _faults.setdefault((slug, op), []).append(kind)


def clear_faults() -> None:
    _faults.clear()


def _fault(slug: str, op: str) -> None:
    queue = _faults.get((slug, op))
    if not queue:
        return
    kind = queue.pop(0)
    if kind == "refuse":
        raise PartnerRefused("The partner declined this request (simulated).")
    raise PartnerUnavailable("The partner timed out." if kind == "timeout" else "The partner's reply could not be read.")


def _digest(*parts: str, n: int = 10) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:n].upper()


def _factor(text: str, low: int = 90, high: int = 120) -> int:
    """A deterministic percentage between low and high, from text (stands in for a partner's rating tables)."""
    return low + int(hashlib.sha256(text.encode()).hexdigest()[:4], 16) % (high - low + 1)


AGE_FACTOR = {"18-29": 80, "30-39": 100, "40-49": 130, "50-59": 175, "60+": 240}
AGE_RATED = ("health", "life", "disability_short", "disability_long", "income_protection", "dependent")


class SimulatedPartner:
    live = False

    def __init__(self, partner: dict):
        self.partner = partner
        self.slug = partner["slug"]

    # ------------------------------------------------------------------------------------------------- insurance
    def products(self) -> list[dict]:
        out = []
        for p in PRODUCTS.get(self.slug, []):
            out.append({**p, "id": f"{self.slug}:{p['code']}", "partner": self.slug,
                        "jurisdictions": p["jurisdictions"] or self.partner.get("jurisdictions") or []})
        return out

    async def quote(self, product: dict, profile: dict, option: str, answers: dict, idem: str) -> QuoteResult:
        _fault(self.slug, "quote")
        opt = next((o for o in product["options"] if o["key"] == option), None)
        if opt is None:
            raise PartnerRefused("That coverage option isn't offered on this plan.")
        if int(answers.get("prior_claims") or 0) > 2 and product["category"].endswith("liability"):
            raise PartnerRefused("This insurer can't quote with more than two claims in the last three years.")
        pct = _factor(f"{self.slug}|{profile.get('country')}|{profile.get('region')}")
        if product["category"] in AGE_RATED:
            pct = pct * AGE_FACTOR.get(profile.get("age_band") or "30-39", 100) // 100
        if product["category"] in ("accident", "occupational_accident") and profile.get("work_setting") == "onsite":
            pct = pct * 125 // 100
        premium = max(1_00, opt["base_premium_cents"] * pct // 100)
        return QuoteResult(reference=f"SIMQ-{_digest(self.slug, idem)}", premium_cents=premium,
                           coverage={"option": opt["key"], "label": opt["label"], "limit_cents": opt["limit_cents"],
                                     "deductible_cents": opt["deductible_cents"]})

    async def apply(self, quote_ref: str, applicant: dict, idem: str) -> ApplicationResult:
        _fault(self.slug, "apply")
        if not quote_ref.startswith("SIMQ-"):
            raise PartnerRefused("Unknown quote.")
        flag = "M" if applicant.get("manual") else "A"
        day = datetime.now(timezone.utc).strftime("%Y%m%d")
        return ApplicationResult("pending_provider", f"SIMAPP-{_digest(self.slug, idem)}-{day}-{flag}")

    async def policy_status(self, application_ref: str) -> PolicyStatus:
        _fault(self.slug, "policy_status")
        try:
            _, digest, day, flag = application_ref.split("-")
            applied = datetime.strptime(day, "%Y%m%d").date()
        except ValueError:
            raise PartnerUnavailable("Unreadable application reference.")
        if flag == "M":
            return PolicyStatus("pending", reason="With an underwriter.")
        expires = applied.replace(year=applied.year + 1) if not (applied.month == 2 and applied.day == 29) \
            else applied + timedelta(days=365)
        provider_ref = f"SIMPOL-{_digest(self.slug, application_ref)}"
        return PolicyStatus("issued", provider_ref=provider_ref, effective_date=applied.isoformat(),
                            expires_on=expires.isoformat(), renewal_date=expires.isoformat(),
                            documents=[{"ref": f"{provider_ref}-SUMMARY", "name": "Policy summary", "kind": "summary"},
                                       {"ref": f"{provider_ref}-CERT", "name": "Certificate of insurance",
                                        "kind": "certificate"}])

    async def cancel(self, provider_ref: str, idem: str) -> dict:
        _fault(self.slug, "cancel")
        return {"status": "cancelled", "effective_date": date.today().isoformat(),
                "reference": f"SIMCXL-{_digest(provider_ref, idem)}"}

    async def submit_claim(self, provider_ref: str, claim: dict, idem: str) -> ClaimResult:
        _fault(self.slug, "submit_claim")
        return ClaimResult(reference=f"SIMCLM-{_digest(provider_ref, idem)}", status="submitted")

    async def claim_status(self, claim_ref: str) -> ClaimResult:
        _fault(self.slug, "claim_status")
        return ClaimResult(reference=claim_ref, status="under_review")

    async def document(self, provider_ref: str, doc_ref: str) -> tuple[str, bytes]:
        _fault(self.slug, "document")
        if not doc_ref.startswith(provider_ref):
            raise PartnerRefused("Unknown document.")
        kind = "certificate" if doc_ref.endswith("CERT") else "summary"
        text = (f"SIMULATED {kind.upper()} - NOT A REAL INSURANCE DOCUMENT\n\nPartner: {self.partner['name']}\n"
                f"Policy reference: {provider_ref}\nDocument: {doc_ref}\n\nThis document was produced by a sandbox "
                "partner for testing. No coverage exists.\n")
        return f"{kind}-{provider_ref.lower()}.txt", text.encode()

    # ------------------------------------------------------------------------------------------------- other partners
    def services(self) -> list[dict]:
        return list(LEGAL_SERVICES)

    async def request(self, service: str, member: dict, summary: str, idem: str) -> dict:
        _fault(self.slug, "request")
        return {"reference": f"SIMLEG-{_digest(self.slug, idem)}", "status": "scheduling",
                "next_step": "The network will email you to book a time (simulated: no email is sent)."}

    async def open_account(self, member: dict, idem: str) -> dict:
        _fault(self.slug, "open_account")
        return {"reference": f"SIMACCT-{_digest(self.slug, idem)}", "status": "open"}

    async def transfer(self, account_ref: str, pocket: str, amount_cents: int, direction: str, idem: str) -> dict:
        _fault(self.slug, "transfer")
        if amount_cents <= 0:
            raise PartnerRefused("Amount must be positive.")
        # A partner record with `async_transfers` behaves like a real bank rail: the transfer is accepted now and settles
        # (or is returned) later by a signed bank.transfer.settled / bank.transfer.returned event.
        status = "pending" if self.partner.get("async_transfers") else "settled"
        return {"reference": f"SIMTX-{_digest(account_ref, pocket, idem)}", "status": status}

    def account_types(self) -> list[dict]:
        return list(RETIREMENT_TYPES)

    async def link(self, member: dict, account_type: str, idem: str) -> dict:
        _fault(self.slug, "link")
        return {"reference": f"SIMRET-{_digest(self.slug, account_type, idem)}", "status": "linked"}

    async def enroll(self, member: dict, idem: str) -> dict:
        _fault(self.slug, "enroll")
        return {"reference": f"SIMIDM-{_digest(self.slug, idem)}", "status": "monitoring"}

    async def pay(self, recipient: dict, amount_cents: int, memo: str, idem: str) -> dict:
        _fault(self.slug, "pay")
        return {"reference": f"SIMPAY-{_digest(self.slug, idem)}", "status": "settled"}
