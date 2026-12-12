# Freelancer automation audit, Safety Net technical plan, retention features

Date: 2026-12-10. Scope: AutoGig only. Nothing here is live money; everything stays SIMULATED until legal/licensing sign-off.

**Source caveat.** The client's Freelancer Safety Net blueprint is not in the repository or reachable from this session. The plan below is built from the existing protection/advance code (`capital/`, `compliance/finance_config.py`, `docs/finance-compliance.md`) and must be reconciled against the blueprint once it is shared (drop it in `docs/` or paste it). Anything marked **[confirm]** depends on it.

## 1. Automation audit (`routers/automation.py`, `radar.py`, `fleet.py`)

| Finding | Severity | Status |
|---|---|---|
| `JobBody` had no length limits, no `kind` allow-list, no URL scheme check. A `file://` or internal URL could be queued for the browser worker; very large `instructions`/`fields` bloat the DB | Medium | **Fixed**, with a test (`test_automation_job_input_is_validated`) |
| Upwork automation is refused server-side (human-in-the-loop) | OK | Covered by test |
| Approval is an atomic claim (`expect={"status": "needs_approval"}`), bid credit refunded on failure | OK | |
| Worker only runs for platform owners; everyone else is simulation and labelled so | OK | |
| No per-user cap on queued jobs | Low | Proposed: max 20 `needs_approval` jobs per user |
| `fields` echoed into the worker payload unfiltered | Low | Proposed: allow-list per `kind` |
| Jobs stuck in `running` if the process dies mid-call | Low | Proposed: sweeper marks `running` older than 10 min as `failed` and refunds the credit |
| Usability: no bulk approve, no "why was this paused" text | Low | Proposed |

## 2. Freelancer Safety Net: technical plan

Principle: protection is built on the existing ledger (`capital/ledger.py`, double-entry, integer cents), the versioned finance config (tiers, fee bands, cover limits) and the dispute module. No new money-movement path.

**Likely components [confirm each against the blueprint]**
1. **Cover plans.** Tiered protection (Basic / Full / High-risk) already exist as configuration. Add a `safety_net_plans` view: what is covered (client non-payment, late payment, scope dispute), limit, waiting period, exclusions. Data: new `protection_policies` collection keyed by user + order, status `quoted -> active -> claimed -> paid/denied -> expired`.
2. **Claims workflow.** Freelancer files a claim against a funded order; evidence upload (reuse the messaging attachments); operator reviews in the existing operator queue (`admin.py`, `disputes.py`); decision is an approval request (`approval-requests.md`), so two-person approval for payouts above a threshold.
3. **Reserve and solvency.** The protection share (20 % of fees) already goes to a reserve account. Add a read-only coverage ratio (`reserve / outstanding cover`) to the treasury report and block new policies when below a configured floor. This is the key risk control.
4. **Pricing.** Fee bands stay in `finance_config` (versioned). Needs written client sign-off; no rate is final.
5. **Early-payment/advance link.** An advance on an order automatically attaches protection (already modelled), so a claim can offset the outstanding advance first.
6. **Fraud / abuse.** Claims need KYC-verified status, velocity limits, one open claim per order, evidence required, operator review. Reuse `limits.py`.
7. **Regulatory.** Offering "insurance" may be a regulated activity. Until counsel signs off, wording must be "protection plan (simulated)" and no premium may be collected. The separate Insurance Marketplace work stays out of this deployment.

**API sketch** (all `/api/protection/...`, auth required, flagged `simulated: true` in every response while real money is off):
`GET plans`, `POST quote`, `POST policies`, `GET policies`, `POST claims`, `GET claims`, `POST admin/claims/{id}/decide`.

**Tests required before merge:** ledger balances after premium/claim/denial, idempotent claim submit, cross-user isolation, coverage-floor refusal, role matrix entries, e2e desktop + mobile.

## 3. Coordination (avoid duplication)

| Owner | Area | Rule |
|---|---|---|
| Fahim (backend) | Insurance Marketplace, Safety Net backend | Claim new routes under `/api/protection` and `/api/insurance`; do not edit `capital/ledger.py` without a shared review. Atlas/backup/ops |
| Zubaid (frontend) | UI redesign | Safety Net screens consume the API above; keep existing `data-testid`s so `scripts/qa/*.mjs` keeps passing |
| This workstream | Security, QA, deploy, validation, scripts | Will not build marketplace or Safety Net screens; will provide contract tests |

Suggested: one shared contract file (`docs/api-contract-protection.md`) agreed before either side codes; PRs target `integration/crypto-pools-demo`, small and rebased daily.

## 4. Features that attract and retain users

Free tier hooks: proposal templates and a win-rate tracker; Job Radar saved searches with email/push digest; invoice and "get paid" tracker; client reliability score (public signal built from payment history).
Subscription hooks: unlimited AI proposals and bid credits; Safety Net discount and higher cover limits; early-payment advances at lower fees; priority Agent Fleet runs; team seats; tax/expense export.
Retention loops: weekly earnings summary; streaks for on-time delivery; referral credit paid in bid credits (not cash); reputation that ports to a shareable profile.
Trust: every simulated feature carries a visible "Simulated" label; do not advertise real payouts until live.

## 5. Production verification still pending Atlas access

Backup evidence, read-only financial audits, five demo accounts, live authenticated desktop/mobile E2E. Tracked in `deployment-record-2026-12-10.md`.
