# Freelancer Safety Net: requirements traceability matrix and technical specification

Source: client blueprint `docs/freelancer safety system.pdf` (29 pages, read in full). Supersedes the Safety Net section of `safety-net-plan-and-automation-audit.md`.
Date: 2026-12-10. **Nothing in this document is deployed.** The Safety Net is separate from the current production verification and ships behind a feature flag, simulated, with real money off.

Status key: **DONE** exists and tested · **PART** partly exists · **MISSING** not built · **PROV** needs an external licensed provider (cannot be completed by us alone) · **LEGAL** blocked on counsel/licensing even after code exists.
Owner key: **F** Fahim (backend), **Z** Zubaid (frontend), **C** this workstream (QA, security, contracts, scripts, adapters' test harness).

## 0. Decisions the blueprint leaves open (client must answer)

| # | Question (blueprint p.~8) | Our default until answered |
|---|---|---|
| D1 | Marketplace only / AutoPilot-funded / both | **Both**, as the blueprint recommends. Grants are a separate program with a budget cap |
| D2 | Who qualifies: digital freelancers / contractors / all independent workers | Digital freelancers (existing user base) |
| D3 | Licensed broker/agency partner (Option 1) vs own license | Option 1; nothing sold until a partner signs |
| D4 | Plus $9.99 and Premium $19.99 price points | Config values only, flagged "proposed" |
| D5 | Protection budget policy (blueprint example 10 % of revenue) | Config value, board-approved, never a per-user promise |
| D6 | Relationship to the existing **protection tiers** in `capital/` | See §4: keep, but relabel. They are a platform fee product on advances, not insurance |

## 1. Traceability matrix

### 1.1 Seven essential feature groups (p.1-3)

| Req | Blueprint item | Status | Existing code / gap | Owner | Phase |
|---|---|---|---|---|---|
| R1.1 | Insurance marketplace: accident, disability, life, health+dental, vision, occupational accident, general + professional liability | MISSING / PROV | No insurance catalogue, quotes or enrollment. Needs broker partner | F | P1 proto, P2 real |
| R1.2 | Emergency cash assistance, emergency expense advances | PART | Advances exist (`capital/`, `/advances*`, simulated). Assistance grants missing | F | P2 |
| R1.3 | Temporary income replacement via insurance partner | PROV | Partner product (short-term disability). We only hand off the claim | F | P3 |
| R1.4 | Savings / emergency funds, hardship programs | MISSING / PROV | Savings need a bank partner (BaaS). Hardship = grant program (R3.x) | F | P2 |
| R1.5 | Credit-building, small-business credit, invoice financing, emergency loans, overdraft, automated savings | PART / PROV / LEGAL | `credit/` + `capital/` simulate advances and credit. Real lending needs partner + licences | F | P2-P4 |
| R1.6 | Legal protection: consultations, contract review, payment-dispute help, nonpayment support, IP, tax/formation | PART | `disputes.py` handles platform disputes. No legal marketplace or library | F+Z | P1 |
| R1.7 | Cyber/fraud: identity theft, account takeover, scam detection, payment-fraud monitoring, cyber liability, secure comms, suspicious-client verification | PART | Alerts/flags in compliance (`/flags`), KYC `verifications`, rate limits, audit chain. MFA absent. No identity monitoring, scam detection, client risk score | F+C | P1 |
| R1.8 | Retirement: SEP IRA, Solo 401(k), Roth, automated contributions | PROV / LEGAL | Provider links only; no custody | F | P4 |
| R1.9 | Family: paid family leave, maternity, bereavement, dependent coverage, family health | PROV | Catalogue entries via broker | F | P3-4 |

### 1.2 Differentiators (p.3-4)

| Req | Feature | Status | Gap | Owner |
|---|---|---|---|---|
| R2.1 | Freelancer Safety Score (coverage + stability, "not worthiness") | MISSING | Pure computation over profile + coverage + savings habit. Needs explainability and a rule that it never gates access to work | F (calc) + Z |
| R2.2 | Automatic benefit contributions (% of earnings) | MISSING | Needs contribution rules + ledger. Real transfer = PROV | F |
| R2.3 | Income interruption alerts | MISSING | Earnings are in orders/payments: z-score of rolling earnings, suggest assistance. Must not promise payout | F |
| R2.4 | Emergency assistance center | MISSING | = R3.x application flow | F+Z |
| R2.5 | Benefits portability (records survive leaving) | PART | Data export exists (`/me/export`, `datarights.py`). Needs policy/receipt records in the export and retention after account closure | F |
| R2.6 | Protection wallet (insurance, savings, credits, assistance) | MISSING | UI aggregate. **Must not present them as one fungible balance** (blueprint p.4 note) | Z + F |
| R2.7 | Tax protection (auto set-aside %) | MISSING | Set-aside rule + ledger sub-account. Not tax advice | F |
| R2.8 | Verified client protection | PART | Client verification + milestones exist; no client risk score | F |

### 1.3 Funding wallet and legal separation (p.4-5, 13, 15)

| Req | Item | Status | Notes |
|---|---|---|---|
| R3.1 | Separate balances: emergency contributions, personal savings, benefit credits | MISSING | Separate ledger accounts per fund type; compile-time ban on cross-fund transfers |
| R3.2 | Promotional/platform-funded credits | MISSING | `benefit_credit` ledger account, expiry, non-withdrawable |
| R3.3 | Keep insurance, savings, lending, pooled assistance legally separate. No guaranteed payouts. No insurance risk pool | **DONE (by policy)** | Enforced as a design rule; add a test that no code path pays a claim from the protection reserve of `capital/` |
| R3.4 | Three financial structures: Protection Operations, Assistance Program, External Partners | MISSING | Three ledger namespaces; partner funds are references only, never balances we hold |
| R3.5 | Never use emergency contributions or premiums as investment capital | PART | Crypto pools are separate and simulated. Add a ledger invariant test |

### 1.4 Seven modules and navigation (p.5, 7)

Six sections of the benefits center (Insurance, Financial security, Legal, Fraud, Retirement, Emergency assistance) plus Career support:

| Req | Module | Status | Gap |
|---|---|---|---|
| R4.1 | Unified Protection Dashboard (coverage, eligibility, benefits, contributions, claims) | MISSING | New `/dashboard/protection` |
| R4.2 | Insurance | MISSING | see §1.1 |
| R4.3 | Financial security | PART | `/dashboard/credit`, `/dashboard/capital`, `/dashboard/banking` exist |
| R4.4 | Legal protection | MISSING | |
| R4.5 | Cyber protection | PART | `/dashboard/security` exists (sessions, keys); extend |
| R4.6 | Retirement | MISSING / PROV | |
| R4.7 | Hardship / emergency assistance | MISSING | |
| R4.8 | Career support (training credits, certifications, portfolio, AI job matching, client acquisition, profile optimisation, mentorship) | PART | Job Radar, AI proposals, portfolio, personas, Agent Fleet exist. Training credits + mentorship missing |

### 1.5 Insurance marketplace behaviour (p.8-9)

| Req | Item | Status |
|---|---|---|
| R5.1 | Profile completion drives relevant categories | MISSING |
| R5.2 | Compare plans; licensed partner provides quotes | MISSING / PROV |
| R5.3 | Enroll and pay the provider (or approved arrangement) | PROV / LEGAL |
| R5.4 | Provider issues policy documents; we show status and renewals | MISSING |
| R5.5 | Claims submitted to insurer/administrator; **insurer decides** | MISSING / PROV |
| R5.6 | **Never show "insured" because a plan was selected**; active only on provider confirmation + effective date | MISSING (acceptance test AT-1) |
| R5.7 | Digital-freelancer extras: E&O, cyber, equipment, business interruption | MISSING / PROV |

### 1.6 Financial security detail (p.9-10)

| Req | Item | Status |
|---|---|---|
| R6.1 | Emergency savings: % of earnings to the user's own account at a regulated bank; AutoPilot holds no deposits | MISSING / PROV / LEGAL |
| R6.2 | Income-interruption protection is insurance-backed; insurer decides; not unemployment-style | MISSING / PROV |
| R6.3 | Assistance program: grants (not loans) with transparent flow: request -> identity/activity check -> documents -> rules -> authorised reviewer -> payout via payment partner -> decision + payment recorded | MISSING. Reuse `approval-requests` two-person approval, `compliance/audit.py` hash-chained audit |
| R6.4 | Grant limits and eligibility set before advertising | MISSING (config + test) |

### 1.7 Legal and client-payment protection (p.10)

| Req | Item | Status |
|---|---|---|
| R7.1 | Legal marketplace: contract review, templates, IP, nonpayment guidance, formation, tax, referrals | MISSING / PROV |
| R7.2 | Milestone payments | **DONE** (`/milestones`, `/pool/.../milestones`, client approve) |
| R7.3 | Escrow through licensed provider | PART (simulated funding; Circle sandbox pending; real = PROV/LEGAL) |
| R7.4 | Automatic payment reminders | MISSING |
| R7.5 | Contract and delivery records | PART (contracts, deliver endpoints) |
| R7.6 | Dispute documentation | **DONE** (`disputes.py`, messages, status, resolve) |
| R7.7 | Fraudulent-client detection, payment verification | PART / MISSING |
| R7.8 | Escrow is not insurance; initial approach = funded milestones + provider dispute mechanisms | **DONE (by policy)** |

### 1.8 Cybersecurity (p.11)

| Req | Item | Status |
|---|---|---|
| R8.1 | Identity monitoring | MISSING / PROV |
| R8.2 | Account security: MFA, suspicious-login detection | PART. Session management and rate limits exist; **MFA missing**; no new-device/IP alert |
| R8.3 | Payment-fraud monitoring | PART (compliance flags, velocity limits in `capital/limits.py`) |
| R8.4 | Client verification | PART |
| R8.5 | Device protection offers | MISSING / PROV |
| R8.6 | Cyber insurance access | PROV |
| R8.7 | Incident-assistance workflow | MISSING |

### 1.9 Retirement, career, funding, membership (p.11-14)

| Req | Item | Status |
|---|---|---|
| R9.1 | Compare/connect retirement accounts, no implied eligibility | MISSING / PROV |
| R9.2 | Five funding sources incl. voluntary contributions, partner revenue, sponsors | MISSING (accounting only) |
| R9.3 | Protection allocation is a board-approved budget policy, not a promise | MISSING (config + disclosure text) |
| R9.4 | Membership Essential free / Plus $9.99 / Premium $19.99 (proposed) | PART. `billing` has plans/credits; tiers and entitlements missing |
| R9.5 | Essential fraud alerts and basic safety resources never paywalled | MISSING (test AT-9) |

### 1.10 Partners, architecture, compliance, roadmap, MVP (p.14-24)

| Req | Item | Status | Owner |
|---|---|---|---|
| R10.1 | Partner abstraction layer (no single-insurer dependency) | MISSING | F designs, C test-harness |
| R10.2 | Partner requirements: API docs, sandbox, fees, eligibility, webhooks, claims procedures, DSAs, SLAs | PROV (checklist, §6) | Client/partnership manager |
| R10.3 | Authenticated, **idempotent** webhooks | PART. Pattern exists (`orders/webhooks/nango`, Stripe, `repo.add_unique` dedupe); generic partner webhook missing | F |
| R10.4 | Immutable audit trail for every financial transaction | **DONE** for existing ledger (`/audit/verify`, hash chain). Extend to protection ledger | F |
| R10.5 | Policy has provider reference + verified status | MISSING (AT-1) |
| R10.6 | Partner outage never creates false coverage confirmation | MISSING (AT-2) |
| R10.7 | Traceable assistance decisions | MISSING |
| R10.8 | Download policy and transaction records | PART (`/me/export`, `/audit/export.csv`) |
| R10.9 | Reconcile against partner statements | PART (ledger reconcile exists; partner statement import missing) |
| R10.10 | RBAC for admin | **DONE** (`access/`, `compliance/staff`, role matrix tests) |
| R10.11 | Encryption in transit/at rest | PART (TLS, Atlas at rest, token encryption). Field-level for sensitive protection docs missing |
| R10.12 | Compliance engine: consents, disclosures, privacy (CCPA/CPRA), data minimisation, retention, breach procedure, MFA, vendor reviews | PART. `/consents`, `datarights.py`, `data-lifecycle.md`, `security-review.md` exist. Disclosure versioning, vendor reviews, breach runbook, MFA missing |
| R10.13 | Legal review a prerequisite per product launch; MEWA caution (no pooled health); no insurer role; no investment-capital use | LEGAL | Client counsel |
| R10.14 | MVP of 10 items (p.22) | see §2 |
| R10.15 | Launch conditions (p.22) | see §5 acceptance tests |

## 2. MVP checklist (blueprint p.22) against current state

| # | MVP item | Status | Build in |
|---|---|---|---|
| 1 | Freelancer Protection dashboard | MISSING | P1 |
| 2 | Insurance marketplace with **real** partner quotes | MISSING / PROV | P1 mock partner, P2 real |
| 3 | Policy enrollment + coverage tracking | MISSING | P1 mock, P2 real |
| 4 | Legal assistance marketplace | MISSING | P1 directory, P2 partner |
| 5 | Emergency assistance application system | MISSING | P2 |
| 6 | Fraud and account-security monitoring | PART | P1 |
| 7 | Partner API and webhook infrastructure | MISSING (pattern exists) | P1 |
| 8 | Financial transaction ledger and audit logs | PART (reuse) | P1 |
| 9 | Admin dashboard for benefits | MISSING (operator console exists to extend) | P1-P2 |
| 10 | Consent, disclosures, privacy controls | PART | P1 |

## 3. Reconciliation of the earlier plan

| Earlier plan | Blueprint reality | Change |
|---|---|---|
| "Claims against funded orders paid from the protection reserve" | The blueprint says insurance claims are decided and paid **by the insurer**; nonpayment reimbursement is explicitly *not* initially offered | **Dropped** the reserve-pays-claim idea. We only hand claims off and track status |
| Coverage-ratio floor to block policies | No AutoPilot-underwritten policies | Replaced by a **grant budget cap** (monthly) for the assistance program |
| `protection_policies` collection | Blueprint collection list is authoritative | Use `insurance_enrollments` + `coverage_records` (§4) |
| `/api/protection/*` sketch | Larger surface | Replaced by §4.2 |
| Treat existing "protection tiers" as the Safety Net | They are a fee tier on advances | Keep, relabel "Advance protection fee" so it is not mistaken for insurance (decision D6) |

## 4. Technical specification

### 4.1 Database (MongoDB; all docs carry `_id`, `user_id` unless platform-level, `created_at`, `updated_at`; money = integer cents + currency)

| Collection | Key fields | Indexes / invariants |
|---|---|---|
| `protection_profiles` | `user_id`, `eligibility{status,reasons[],evaluated_at,rules_version}`, `region`, `employment_type`, `safety_score{value,components,computed_at,version}`, `preferences{contribution_rules[],alerts}` | unique `user_id` |
| `protection_programs` | `code`, `kind` insurance/legal/savings/assistance/retirement, `title`, `status` draft/live/retired, `disclosure_id`, `partner_id`, `simulated` | unique `code` |
| `benefit_products` | `program`, `carrier/provider`, `category`, `terms_ref`, `eligibility_rules`, `price_model`, `partner_product_ref`, `jurisdictions[]`, `version` | unique `(partner_id, partner_product_ref, version)` |
| `insurance_quotes` | `user_id`, `product_id`, `request_hash`, `partner_quote_ref`, `premium_cents`, `period`, `expires_at`, `status` requested/received/expired/failed | unique `(user_id, request_hash)` for idempotency |
| `insurance_enrollments` | `user_id`, `quote_id`, `status` **selected → submitted → pending_provider → active → lapsed/cancelled/rejected**, `provider_ref`, `effective_date`, `renewal_date`, `consent_ids[]`, `status_source` `provider_webhook`/`provider_poll`/`manual_admin` | `active` requires non-null `provider_ref`, `effective_date <= now`, `status_source != user` (enforced in code and a test). Unique `(user_id, provider_ref)` |
| `coverage_records` | `enrollment_id`, `documents[]{name, storage_ref, sha256}`, `history[]` of provider status events | append-only |
| `claims_handoffs` | `user_id`, `enrollment_id`, `partner_claim_ref`, `status` submitted/under_review/decided_by_insurer, `insurer_decision` (copied, never ours), `documents[]` | unique `(enrollment_id, partner_claim_ref)` |
| `assistance_applications` | `user_id`, `program`, `kind` medical/hardship/equipment/fraud_recovery, `requested_cents`, `documents[]`, `identity_check_ref`, `activity_snapshot`, `status` submitted/in_review/approved/rejected/paid/withdrawn | one open application per `(user, program)` |
| `assistance_decisions` | `application_id`, `rules_version`, `rule_results[]`, `reviewer_id`, `second_reviewer_id`, `decision`, `reason`, `decided_at` | immutable; two-person approval above threshold |
| `assistance_disbursements` | `application_id`, `amount_cents`, `payment_partner_ref`, `ledger_entry_id`, `status` | unique `application_id` (no double pay); monthly program cap check |
| `partner_accounts` | `partner_id`, `kind`, `status`, `credentials_ref` (secret manager, **never** in DB), `sandbox` bool, `webhook_secret_ref`, `sla`, `data_sharing_agreement_ref` | |
| `partner_transactions` | `partner_id`, `direction`, `request_id`, `idempotency_key`, `payload_hash`, `status`, `latency_ms`, `error` | unique `(partner_id, idempotency_key)`; stores hash, not PII |
| `partner_webhook_events` | `partner_id`, `event_id`, `signature_ok`, `received_at`, `processed_at`, `result` | unique `(partner_id, event_id)` (idempotency) |
| `contribution_records` | `user_id`, `fund` emergency_assistance/emergency_savings/long_term_savings/tax/benefit, `percent_bps`, `amount_cents`, `source_ref`, `ledger_entry_id` | fund is a closed enum |
| `protection_ledger` | double-entry lines: `account` (`ops`, `assistance_program`, `user_tax_setaside`, `benefit_credit`, `partner_pass_through`…), `debit/credit`, `entry_id`, `prev_hash`, `hash` | Σdebits = Σcredits per entry; hash-chained like `compliance/audit.py`; **no transfer between fund types** |
| `user_consents` | `user_id`, `type`, `disclosure_id`, `version`, `granted_at`, `revoked_at`, `ip` hash, `data_sharing_partners[]` | partner receives data only with a live consent |
| `compliance_events` | `kind` disclosure_shown/licence_check/partner_review, `subject`, `by`, `at` | |
| `audit_logs` | reuse existing hash-chained audit | |

### 4.2 API (FastAPI router `routers/protection.py`, prefix `/api/protection`; every response includes `simulated: bool`; all behind feature flag `PROTECTION_ENABLED`)

User:
`GET /dashboard` · `GET /eligibility` · `GET /programs` · `GET /products?category=` · `POST /quotes` (idempotent, `Idempotency-Key`) · `GET /quotes/{id}` · `POST /enrollments` · `GET /enrollments` · `POST /enrollments/{id}/cancel` · `GET /coverage` · `POST /claims` (handoff only) · `GET /claims` · `GET /legal/providers` · `POST /legal/requests` · `POST /assistance/applications` · `GET /assistance/applications` · `POST /assistance/applications/{id}/withdraw` · `GET /contributions` · `PUT /contributions/rules` · `GET /safety-score` · `GET /alerts` · `POST /incidents` · `GET /wallet` · `GET /records/export` (policies, contributions, decisions) · `GET/POST /consents`.
Admin (operator roles via `access/`): `GET /admin/applications` · `POST /admin/applications/{id}/decision` (two-person above threshold) · `GET/POST /admin/products` · `GET /admin/partners` · `POST /admin/partners/{id}/sandbox-toggle` · `GET /admin/reconciliation` · `GET /admin/program-budget`.
Partner inbound: `POST /api/partners/{partner_id}/webhook` (HMAC signature + timestamp window + event-id dedupe, **no user auth**, excluded from edge-proof like other provider webhooks, rate-limited).

### 4.3 Partner adapter contract (`app/protection/partners/base.py`)

```
class InsuranceAdapter(Protocol):
    async def quote(self, profile, product, idempotency_key) -> QuoteResult
    async def enroll(self, quote_ref, applicant, consents, idempotency_key) -> EnrollmentResult   # status is "pending_provider" at best
    async def status(self, provider_ref) -> CoverageStatus
    async def cancel(self, provider_ref) -> CancelResult
    async def submit_claim(self, provider_ref, claim) -> ClaimRef
    def verify_webhook(self, headers, body) -> VerifiedEvent
```
Same shape for `LegalAdapter`, `BankAdapter` (open account link, contribution transfer, balance read), `RetirementAdapter`, `GrantPayoutAdapter` (payment partner), `IdentityMonitoringAdapter`. Rules: adapters never return "active" on their own; timeouts and 5xx map to `unavailable` (never a confirmation); every call writes a `partner_transactions` row; a **MockInsuranceAdapter** (deterministic, labelled SIMULATED) ships first so the whole flow is testable without a partner.

### 4.4 Frontend (Zubaid; Next.js under `app/dashboard/protection/*`)

Pages: `protection` (dashboard + safety score + alerts) · `protection/insurance` (browse, compare, quote, enroll, coverage) · `protection/legal` · `protection/security` (extends existing security page; incident report) · `protection/savings` (contribution rules, tax set-aside) · `protection/assistance` (apply, status, decisions) · `protection/wallet` (**separate cards per fund; no combined total unless labelled illustrative**) · `protection/retirement` (provider links) · `protection/records` (downloads, consents, disclosures) · admin: `dashboard/compliance/benefits`.
Requirements: "Simulated" badge on anything not provider-confirmed; status wording from the enum (never "Insured" before `active`); disclosures shown and versioned before enroll/apply; mobile 390 px and desktop 1440 px; keep existing `data-testid` conventions; no real-money wording while the flag is simulated.

## 5. Acceptance tests (launch gates from p.22 + safety rules)

| ID | Test | Layer |
|---|---|---|
| AT-1 | Selecting a plan never yields `active`; only a verified provider event with `provider_ref` and past effective date does | API + e2e |
| AT-2 | Adapter timeout/5xx/garbled response leaves enrollment `pending_provider`/`unavailable`, never `active` | API |
| AT-3 | Webhook: bad signature 401; stale timestamp 401; duplicate `event_id` processed once; out-of-order events resolve to latest `effective` state | API + concurrency |
| AT-4 | Quote/enroll with the same `Idempotency-Key` twice creates one record under 20 concurrent calls | concurrency |
| AT-5 | Assistance: one open application per program; decision needs configured reviewers; the same reviewer cannot approve twice; disbursement exactly once; monthly cap enforced under concurrent approvals | API + concurrency |
| AT-6 | Protection ledger balances; fund types cannot transfer into each other; assistance cap never exceeded; ledger hash chain verifies | unit + audit |
| AT-7 | Cross-user isolation on every read/write endpoint (role matrix extended) | API |
| AT-8 | Consent: no partner call without a live consent; revoke blocks new calls; export contains consents | API |
| AT-9 | Fraud alerts and basic safety resources are available on the free plan | API |
| AT-10 | Reconciliation job flags any enrollment/disbursement without a matching partner statement line | unit |
| AT-11 | Records export (policies, contributions, decisions) downloadable and survives account deactivation for the retention period | API |
| AT-12 | Wallet UI never sums insurance, savings and credits into one balance | e2e desktop + mobile |
| AT-13 | With `PROTECTION_ENABLED=false` every `/api/protection/*` returns 404 and no nav entry shows | API + e2e |
| AT-14 | Disclosures and consent screens render and are versioned; copy contains no guaranteed-payout language (string lint) | unit + e2e |
| AT-15 | Real-money guard: production startup refuses any non-sandbox/live partner credential unless an explicit `PROTECTION_LIVE_APPROVED` flag with counsel sign-off reference is set | unit |
| AT-16 | Safety-score is explainable (components returned) and is never used to gate job access | unit |

## 6. Partner readiness checklist (client side, per blueprint p.14-15)

For each partner (broker/agency, benefits administrator, BaaS + sponsor bank, payment processor, lender, legal network, cyber vendor, retirement provider, grant administrator, tax professionals): API docs, sandbox, fee schedule, eligibility rules, enrollment/cancellation flows, webhooks, claims procedure, DSA, SLA, compliance documents, production approval steps. Start with **one broker pilot**. Nothing in this repo should be built against a partner's undocumented API.

## 7. Work split (no duplication)

| Area | Fahim | Zubaid | This workstream |
|---|---|---|---|
| Schemas §4.1, ledger, `routers/protection.py`, adapters + Mock adapter, webhook receiver | **owns** | — | reviews, owns test fixtures |
| Eligibility, safety score, assistance rules engine | **owns** | consumes | acceptance tests AT-5/6/16 |
| Pages §4.4 | API contract | **owns** | e2e (desktop+mobile) AT-12/13/14 |
| Consents/disclosures content | schema | UI | string lint, legal review hand-off |
| Security: MFA, new-login alerts, SSRF/webhook hardening, rate limits | consult | MFA UI | **owns** MFA + login alerts proposal, webhook verification library, security tests |
| Atlas, backups, deploy | **owns** | — | production verification (separate track) |
| Automation, Job Radar, Agent Fleet improvements | — | UI | **owns** |

Process rules: contract first. F publishes `docs/api-contract-protection.md` generated from §4.2 before coding; Z builds against the Mock adapter; PRs go to `integration/crypto-pools-demo`, small and daily; nobody edits `capital/ledger.py` or `compliance/audit.py` without a shared review; the feature flag stays off in production until D1-D6 and legal sign-off.

## 8. Phased backlog

**P1 Foundation (≈30 d)**: flag + router skeleton; `protection_profiles`, `user_consents`, `compliance_events`; partner framework + Mock adapter + webhook receiver (AT-3/4); insurance catalogue/quote/enroll/coverage on mock (AT-1/2); legal directory; fraud alerts + MFA + new-login alerts; dashboard; protection ledger (AT-6); admin console v1.
**P2 Pilot (days 31-60)**: first real broker adapter in sandbox; assistance application + decisions + budget cap (AT-5); savings via bank adapter in sandbox; reconciliation (AT-10); records export (AT-11).
**P3 Controlled launch (61-90)**: only if partner production approval + counsel sign-off (AT-15).
**P4 Expansion**: disability/family products, retirement links, credit-building, sponsors.

## 9. Retention and growth (kept after the blueprint is mapped)

Free: safety score with a 3-step "improve it" checklist, tax set-aside calculator, legal resource library, scam checker for job posts, earnings-dip alerts. Paid (blueprint tiers): legal consultation allowance, premium identity protection, partner discounts, priority support. Loops: weekly "income + protection" digest, contribution streaks, referral credits as bid credits (not cash), shareable verified-client badge. Rule from the blueprint: essential fraud alerts are never paywalled.

## 10. Reconciliation update (2026-12-13)

* Re-checked against the client's blueprint (kept locally, deliberately not committed). Requirements above are unchanged.
* **Naming:** the blueprint calls the product "AutoPilot"; the platform is now branded **AutoGig** everywhere. Read
  "AutoPilot Safety Net" as "AutoGig Safety Net" and confirm the legal entity name for disclosures (decision D7).
* **AutoBot** (help chat) is not a blueprint requirement and gives no advice on coverage, claims or eligibility. Before
  it may answer Safety Net questions, the disclosures in R10.12 and counsel review must cover it.
* None of the Safety Net is implemented or deployed by this release; advances, protection tiers and disputes remain
  simulated features of the existing platform.

## 11. Implementation update (2026-12-15)

Built on branch `feat/protection-benefits-center`, simulated end to end and off in production. What was built, how the
money is kept apart and which test covers each acceptance test (AT-1 to AT-16): [`protection-benefits-center.md`](protection-benefits-center.md).

Differences from the specification above:

* **Switch name:** `PROTECTION_CENTER` (off | invited | all; blank follows `SIMULATED_MODULES`), not `PROTECTION_ENABLED`.
  Off answers 404 on every `/api/protection/*` route and hides the nav entry. `PROTECTION_LIVE_APPROVED` and
  `LIQUIDITY_LIVE_TRANSFERS` are refused by production config in this release (AT-15).
* **Pages (§4.4):** one member page per role (`/freelancer/protection`, `/dashboard/protection`) with the nine sections as
  tabs addressed by `#insurance`, `#advances` and so on, plus `/dashboard/protection/admin` for staff (`protection.view`, new `benefits_admin` role), instead of
  one route per section. Money decisions use the existing compliance approvals queue.
* **Ledger (§4.1):** a separate protection ledger with four funds (premiums, assistance, savings memo, operations).
  Safety Net advances run on their own `bridge:*` book in the capital ledger, funded by a capped, approved draw from a
  crypto pool program (`safety_net_lending`), never from the protection funds.
* **Decision D6:** the existing order protection tiers in `capital/` are unchanged. Their visible copy already says
  "protection fund" and "not a licensed insurer" and never calls them insurance; it still uses "premium", "claim" and
  "cover", which counsel should review before launch.
* **Decisions D1 to D7:** the branch is built on the defaults in §0 (both marketplace and AutoGig-funded help with a
  capped grant budget, digital freelancers first, a licensed broker partner, Plus $9.99 and Pro $19.99, a configured
  protection budget, order protection kept and labelled as a protection fund, "AutoGig" as the name in disclosures). The client
  can still change any of them.
* **Still open:** MFA and new-login alerts (§7 security row), partner agreements and counsel sign-off before any switch
  is turned on.
