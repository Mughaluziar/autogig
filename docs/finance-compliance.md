# Finance compliance: cash advance, project protection, verification, provider integration, compliance dashboard

_Built 2026-12-02. Status: **built and tested; every provider is simulated and every financial term is provisional.**
No money moves, no third party is contacted, and no term here is an approved financial term. Partner APIs and approved
terms replace the simulated pieces without changes to product code (see [Switching a partner on](#switching-a-partner-on))._

## What was added

| Capability | Where | Summary |
|---|---|---|
| Cash advance (early payment) | `backend/app/capital/service.py`, `capital/underwriting.py` | Order evidence captured at quote; explainable risk score and grade (A–E) set the advance rate and fee; automatic, one-approver or two-approver route; repayment tracking (stage, due date, grace, history) and repayment from the Autopilot balance. |
| Project protection | `capital/service.py`, `capital/disputes.py` | Basic (1–2%), Full (2.5–4%) and High-risk (4–6%) tiers with configurable bands, perils and waiting periods; risk-priced premiums; claims decided through the approval queue; disputes (appeals, payout shortfalls, client disputes). |
| Verification system | `backend/app/verification/` | Identity (KYC/ID), background, credit (soft pull), bank account (instant or micro-deposits) and income checks behind a provider adapter; FCRA-style consent; no raw identifiers stored; levels 0–3. |
| Payment integration readiness | `backend/app/providers/` | Payment-rails and card-issuing interfaces, an idempotent outbox with retries, signed and de-duplicated webhooks, issuer card authorizations, readiness report, fail-closed provider selection. |
| Compliance dashboard | `backend/app/compliance/`, `app/dashboard/compliance` | Verification statuses, risk flags, approval controls with separation of duties, disputes, fee configuration, hash-chained audit log, provider and ledger integrity views. |

Member-facing pages: **Verification** (`/dashboard/verification`, `/freelancer/verification`, `/investor/verification`),
and the existing **Capital** page (early payment tracker, protection tiers, appeals and disputes).
Staff page: **Compliance** (`/dashboard/compliance`, listed only for accounts with a compliance permission).

## Architecture

```mermaid
flowchart LR
  classDef member fill:#dbeafe,stroke:#1d4ed8,color:#0b1f4d
  classDef staff fill:#fef3c7,stroke:#b45309,color:#422006
  classDef core fill:#dcfce7,stroke:#15803d,color:#052e16
  classDef ext fill:#f3e8ff,stroke:#7e22ce,color:#2e1065

  M[Member: Capital and Verification pages]:::member --> CAP[capital: advances, protection, disputes]:::core
  M --> VER[verification: checks, consent, levels]:::core
  S[Staff: Compliance console]:::staff --> CMP[compliance: approvals, flags, config, audit]:::core
  CAP --> UW[underwriting: risk score, terms]:::core
  UW --> CMP
  VER --> CMP
  CAP --> LED[(capital ledger: double-entry, simulated)]:::core
  CAP --> OUT[providers/outbox: payouts and collections]:::core
  OUT --> ADP[adapters: simulated today]:::ext
  WH[providers/webhooks: signed, de-duplicated]:::ext --> OUT
  WH --> VER
  CMP --> AUD[(audit log: hash-chained)]:::core
```

Principles carried over from the capital program and applied everywhere new:

* **The ledger is the source of truth for money.** Every movement is a balanced, idempotent entry; records point at the
  entry that moved their money. Protection premiums go collection intent → confirmed settlement → idempotent ledger post
  → active cover; the scheduled reconcile finishes a settled premium if a worker crashes before activation.
* **Compare-and-set on every record update.** `backend/app/records.py` adds declared unique constraints that behave the
  same in memory mode and MongoDB (one live approval per subject, one in-flight check per type, one live dispute per claim…).
* **Integer money.** Cents and basis points only.
* **Fail closed.** Unknown providers, unapproved live providers, missing webhook secrets and production with dual control
  off are all refused.

## 1. Cash advance

**Order verification.** Only fixed-price USD orders the platform's API verified and re-confirmed in the last 24 hours
qualify (unchanged). The quote now stores `order_evidence`: what the API reported (status and its source, last sync,
platform ids, amount, client), which is what a reviewer sees.

**Eligibility and risk score** (`compliance/risk.py: score_advance`). Every point is a named factor shown to both the
member and the reviewer:

| Factor | Points |
|---|---|
| Starting point | +20 |
| Verification level 1 / 2 / 3 (0 is ineligible) | +10 / +5 / 0 |
| No early-payment history | +5 |
| Each early payment repaid | −5 (to −15) |
| Each late repayment | +10 (to +20) |
| A past default (later repaid) | +20 |
| Work already delivered | −5 |
| Order over $5,000 | +10 |
| Two or more earlier orders with this client | −5 |
| Open medium flags / high flags | +10 each (to +20) / +25 |

Grades: A ≤ 20, B ≤ 35, C ≤ 50, D ≤ 65, E > 65 (not eligible). An open **critical** flag blocks the request outright.

**Advance calculation.** The grade picks the advance rate and fee from the active configuration (provisional defaults:
A 80% / 2.5%, B 70% / 3%, C 60% / 3.5%, D 50% / 4.5%), then the existing caps apply: $50–$2,500 per advance, $5,000
outstanding per freelancer, and the pool's available capital after its 10% liquidity reserve. A freelancer verified by
the earlier operator review with a fresh order scores 35 (grade B), which reproduces the previous 70% / 3% terms.

**Approval workflow.** Accepting a quote takes one of three routes (`capital/underwriting.py: approval_route`):

* **Automatic**: grade A or B, at most $1,000, no open high or critical flags. Disburses at once (as before).
* **One approver**: anything else up to $2,000.
* **Two approvers**: over $2,000, grade D, or a critical flag.

A request waiting for approval holds the order and counts toward the freelancer's limit but moves no money. On final
approval the request is checked again against live data before anything is sent: identity, default, critical flags,
the order (still verified, fresh and active), the pool's liquidity and the freelancer's limit. The approved amount and
fee stand even if the risk grade has drifted since the request (a person approved them), unless the grade has fallen to
E. If a check fails, the request is cancelled, the member is told why, and the approval shows as failed with the reason.
Rejected requests are `declined` with the reviewer's note; unreviewed ones expire after 72 hours; the
member can withdraw a waiting request. Three accepted early payments within seven days raise an `advance.velocity` flag.

**Repayment tracking.** `GET /api/capital/advances/{id}` gives the stage (on track, due soon, grace, overdue, in default,
settled), due date and grace end, days to go or days late, principal and fee left, every repayment with its source,
the ledger entries, the approval and the audit history. Members can repay **from their Autopilot balance**: the
repayment is recorded first (the compare-and-set stops two repayments overpaying), then posted with a balance check
inside the ledger's serialised write; if the balance can't cover it, the recorded repayment is reverted and the member
is told. Overdue and default raise `advance.overdue` and `advance.default` flags.

## 2. Project protection

| Tier | Fee band (hard bound) | Max cover | Cap | Covers | Waiting period | Offered when |
|---|---|---|---|---|---|---|
| Basic | 1–2% | 50% of the order | $1,000 | Client cancellation | none | the order isn't high-risk |
| Full | 2.5–4% | 80% | $2,000 | Cancellation or refund | none | the order isn't high-risk |
| High-risk | 4–6% | 70% | $1,500 | Cancellation or refund | 3 days | the order is high-risk |

**Pricing.** The order's protection risk score (`score_protection`: verification level, claims in the last year,
order size, repeat client, delivered work, open flags) places the premium inside the tier's configured band:
`min + (max − min) × score / 100`, rounded down to 5 bps. A score at or above the high-risk threshold (default 50)
offers only the High-risk tier. Each cover records its tier, rate, perils, waiting period and configuration version.

**Configurable fees.** Staff with `finance.configure` propose a complete new configuration with a reason; a *different*
finance admin approves it in the approval queue and only then does it become the active version. Validation keeps
every value inside `HARD_BOUNDS` (the agreed bands above are code, not settings), keeps riskier grades on worse terms,
and keeps the automatic-approval limit below the two-approver threshold. Sold cover and agreed early payments are
never repriced.

**Claims management.** Claims still open automatically when the platform reports a covered loss; a tier only pays for
its perils, and only for losses after its waiting period. Every payable claim goes to the approval queue (two approvers
over $1,500 or for a claimant with a critical flag). Claims within seven days of cover starting raise
`protection.early_claim`; two or more claims in 90 days raise `protection.repeat_claims`. Payouts are limited to the
fund's balance, as before; a standalone cover's payout is queued to the provider as a payout to the member.

**Dispute handling** (`capital/disputes.py`):

* **Appeal** a denied or ineligible claim within 30 days of the decision.
* **Payout shortfall**: a claim the fund paid short can be topped up once the fund allows.
* **Client dispute**: opened automatically when the platform reports a covered order as disputed (or by the member),
  closed when the platform settles it; a loss the platform then reports opens a claim the normal way.

Reviewers and the member exchange messages on the dispute (members see "Autopilot reviewer", not staff emails); the
SLA is 10 days. Whoever decided the original claim can't decide its appeal. **Overturning** proposes a payout that goes
to the approval queue and needs a different approver; it needs two when the amount is over the claim threshold or the
payout overrides the platform's evidence (an ineligible claim).

## 3. Verification system

| Check | How (simulated provider today) | Kept | Valid for | Flags it can raise |
|---|---|---|---|---|
| Identity (KYC/ID) | Document + selfie at the provider | Legal name, country, document type, last 4, birth year, HMAC fingerprint | 2 years | `kyc.failed`, `kyc.underage`, `kyc.duplicate_identity` (critical) |
| Background | Needs identity + consent | Result (`clear`, or matches) | 1 year | `background.adverse`, `background.sanctions_hit` (critical) |
| Credit (soft pull, US only) | Needs identity + consent | Band only (excellent/good/fair/poor) | 90 days | `credit.low_band` |
| Bank account | Instant (provider confirms the holder name) or the existing micro-deposits | Last 4, routing (masked in responses), HMAC fingerprint | until changed | `bank.name_mismatch`, `bank.shared_account` |
| Income | Platform-verified completed orders (last 12 months), payroll provider, or document review | Declared and verified yearly income | 1 year | `income.overstated` (declared > 1.5× verified) |

* **Consent.** Background and credit checks need written authorization to the current disclosure version. The consent
  stores the version, the text's hash, time, IP and user agent, and authorizes exactly one check within 30 days.
* **Data minimization.** Document numbers and dates of birth go to the provider and are never stored. Fingerprints
  (HMAC-SHA256 with `VERIFICATION_FINGERPRINT_KEY`, or a key derived from `SECRET_KEY`) exist only to spot one document
  or bank account on two accounts. The audit log redacts identifier-looking keys defensively.
* **Lifecycle.** `pending` (provider working) → `in_review` (a person decides) → `passed` / `failed` / `needs_info`;
  `expired` after validity. One check per type (per bank account) in flight; five attempts per type per day.
* **Levels.** 1 = identity verified (a passed check, or the earlier operator-reviewed capital KYC); 2 = plus a verified
  payout bank account; 3 = plus verified income and a clear background check. Levels feed the risk scores. Once a live
  payments partner is approved, early payments require level 2 (the payout account).
* **Bridge to Capital.** An identity check that passes marks the capital profile verified, so cards, early payment,
  protection and investing all accept it.

Simulated provider test values: document number ending `0000` fails identity, `1111` goes to review; `2222` makes the
background check find records, `9999` a possible sanctions match; `3333` gives a poor credit band; payroll income over
$250,000 goes to review. `SimulatedVerificationProvider(async_mode=True)` answers `pending` and delivers results through
the signed webhook, which is how real providers behave.

## 4. Payment and card provider integration (readiness)

* **Interfaces** (`providers/base.py`): `PaymentRails.submit(operation) -> RailResult` (submitted, settled or failed,
  retryable or not) and `CardIssuing.create_card / set_status`. Verification has `VerificationProvider.submit`.
* **Selection** (`providers/registry.py`): `PAYMENT_RAILS_PROVIDER`, `CARD_ISSUING_PROVIDER`, `VERIFICATION_PROVIDER`.
  Only `simulated` exists. Any other name is refused unless its adapter exists **and** `FINANCE_PROVIDERS_APPROVED=true`;
  production config refuses `FINANCE_PROVIDERS_APPROVED=true` for this release.
* **Outbox** (`providers/outbox.py`): early-payment disbursements and standalone claim payouts queue a **payout**;
  protection premiums queue a **collection**. One operation per idempotency key (sent to the partner as its idempotency
  key). Dispatch claims each operation with a compare-and-set and a five-minute lease, retries retryable failures with
  backoff (1m, 5m, 30m, 2h, 12h), fails permanently after six attempts with a high flag, and recovers leases from dead
  workers. Taking an early payment into the Autopilot balance cancels its queued bank payout (or is refused once sent).
* **Returned premium policy pending approval.** A returned collection suspends its cover and raises a risk flag.
  Protection claim and dispute payouts pause platform-wide because the fund's recorded cash may include the returned
  premium. The system does not guess at a ledger reversal, re-collection, reinstatement, or treatment of claims already
  paid. Finance and legal reviewers must approve those rules and reconcile the fund before any live provider is enabled.
* **Webhooks** (`POST /api/providers/webhooks/{provider}`): header `X-Provider-Signature: t=<unix>,v1=<hex HMAC-SHA256
  of "<t>.<body>">` with the provider's secret from `PROVIDER_WEBHOOK_SECRETS`; five-minute window; constant-time
  comparison; each `(provider, event id)` processed once (a repeat answers `duplicate`). Invalid signatures raise a
  `provider.bad_signature` flag. Routed events: `operation.settled | failed | returned` (a bank return raises a high
  flag), `verification.completed`, and `card.authorization.request`, which is decided by the card's own controls and the
  ledger balance check and is idempotent on the authorization id.
* **Readiness** (Compliance → Providers & ledger): per capability, whether the adapter exists, terms are approved and a
  webhook secret is set.

### Switching a partner on

1. Write the adapter (`providers/<partner>.py` or `verification/providers.py`) against the interface; send the
   operation's `idem_key` as the partner's idempotency key; map errors to `retryable`.
2. Register it in `RAILS` / `CARD_ISSUERS` / `ADAPTERS`, and map the partner's webhook payloads in `providers/webhooks.py`
   (add a `verify_<partner>` if it signs differently).
3. Reconcile: Compliance → Providers & ledger → "Every disbursed early payment has a payout operation" must pass
   (disbursements made before the outbox existed show up there).
4. Get the partner contracts and financial terms approved; put the approved fees into the configuration (maker-checker).
5. Set the provider names, `PROVIDER_WEBHOOK_SECRETS`, and only then `FINANCE_PROVIDERS_APPROVED=true` (lift the
   production-config refusal in the same change, with review).

## 5. Compliance dashboard

Tabs: Overview (queues and KPIs), Approvals, Verifications, Risk flags, Disputes, Fees & policy, Audit log, Providers &
ledger, Staff. Any user id in the console opens that person's case: verification, flags, approvals, advances, cover,
claims, disputes, provider operations and audit trail.

**Permissions** (`compliance/permissions.py`). Owners (`OWNER_EMAILS`) hold all. Owners grant staff roles (audited):

| Role | compliance.view | compliance.review | compliance.approve | finance.configure | audit.export |
|---|---|---|---|---|---|
| Compliance analyst | ✓ | ✓ | | | |
| Compliance officer | ✓ | ✓ | ✓ | | ✓ |
| Finance admin | ✓ | | | ✓ | |
| Auditor (read-only) | ✓ | | | | ✓ |

**Separation of duties**, enforced on the server: nobody decides their own case, reviews their own verification or
triages a flag about themselves; whoever requested an approval (proposed a fee change, overturned a dispute) can't
approve it; a two-person approval needs two different people; whoever decided a claim can't decide its appeal.
Rejections, resolutions, flag closures and approvals over high or critical flags need a written note.
`FINANCE_DUAL_CONTROL=false` lets one person run a local demo and is refused in production; approvals made that way are
marked `dual_control: off`.

The approval queue also decides two crypto-pool kinds (added 2026-12-06, [`docs/crypto-pools.md`](crypto-pools.md)):

- `pool_withdrawal`: a withdrawal at or over the pool's threshold. Two people are needed at or over its dual threshold,
  and the investor can't decide their own.
- `pool_payout`: an investor payout declared from realised income. Whoever declared it can't approve it.

Both need `compliance.approve`. The ledger view adds three pool checks: each pool balances, declared payouts match what
the pool owes, and no pool owes more than its cash.

**Audit log** (`compliance/audit.py`). Append-only; each entry is hash-chained to the one before (SHA-256 over canonical
JSON). "Verify hash chain" recomputes every link and names the first entry that was edited, removed or reordered.
Exports are CSV with spreadsheet-formula neutralisation; verifying and exporting are themselves audited.

**Ledger integrity** (Providers & ledger). The treasury's journal checks (zero-sum, replay equals the cached head,
contiguous sequence, balanced entries, no negative balances) plus the early-payment sub-ledger: outstanding principal
on the advance records must equal `pool:advances`. A failure raises a critical `ledger.integrity` flag.

## Settings

| Setting | Default | Notes |
|---|---|---|
| `VERIFICATION_PROVIDER`, `PAYMENT_RAILS_PROVIDER`, `CARD_ISSUING_PROVIDER` | `simulated` | Anything else needs an adapter and approval. |
| `FINANCE_PROVIDERS_APPROVED` | `false` | Production refuses `true` for this release. |
| `PROVIDER_WEBHOOK_SECRETS` | empty | `provider:secret` pairs; a provider without one has its webhooks rejected. |
| `FINANCE_DUAL_CONTROL` | `true` | Production refuses `false`. |
| `VERIFICATION_FINGERPRINT_KEY` | derived from `SECRET_KEY` | Set explicitly before production so a `SECRET_KEY` rotation doesn't orphan fingerprints. |

The scheduled capital job (`queue.scheduled_capital_jobs`, every 15 minutes) now also expires and finishes approvals,
expires verifications, opens and closes client disputes from platform status, and dispatches provider operations.

## Tests

`cd backend && pytest tests/test_compliance_core.py tests/test_verification.py tests/test_providers.py
tests/test_advance_workflow.py tests/test_protection_tiers.py tests/test_compliance_dashboard.py` (63 tests, about a
minute in memory mode). They cover the record store's constraints, audit-chain tamper detection, every staff role,
separation of duties, configuration bounds and maker-checker, the risk scores and pricing, each verification check and
its flags, consent, the async webhook path, the outbox's retries/leases/returns, signature and replay checks, issuer
card authorizations, all three advance routes, repayment from the balance (including a crash between intent and post),
repayment tracking through default, tier perils and waiting periods, claims and disputes end to end, and ledger
integrity after every money-moving scenario. The full backend suite passes (884 passed, 10 skipped).

## Decisions still needed before anything is live

* Partner selection for payments/cards and for KYC, background and credit checks; their contracts and webhook formats.
* **Approved financial terms**: advance rates and fees by grade, protection bands, cover limits and thresholds. Today's
  values are placeholders inside the agreed bands.
* Legal review: whether protection must be structured as insurance in the target states, lending/advance licensing,
  FCRA permissible purpose and adverse-action notices for background and credit checks, and retention periods for
  verification records.
* Who holds the staff roles (two-person approval needs at least two compliance officers and two finance admins).
