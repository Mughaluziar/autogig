# Protection & Benefits Center

Status: built on branch `feat/protection-benefits-center`, **simulated end to end**. Sandbox partners answer every call, no
policy is issued and no money moves. Production refuses to start with any of the switches that would change that.

Source requirements: the client's 28-page Freelancer Safety Net blueprint (kept locally, not committed) and
[`safety-net-traceability-and-spec.md`](safety-net-traceability-and-spec.md), which maps every blueprint requirement.
This document describes what was built, how the money is kept apart, and what still needs partners or counsel.

## 1. What a member gets

One page for freelancers (`/freelancer/protection`) and agencies (`/dashboard/protection`), with nine sections as tabs
(`#insurance`, `#advances` and so on), plus an overview and a privacy and consents tab:

| Section | What it does | Partner type it would need |
|---|---|---|
| Insurance | Compare accident, health, disability, income protection, professional and general liability, equipment, commercial auto and more by where the member lives; quote, enroll, pay premiums, documents, renewals, cancellations, claims | Licensed broker, agency or carrier |
| Emergency assistance | Grants for medical, hardship, equipment, fraud recovery and bereavement, reviewed by people, paid once from a capped monthly budget | Grant administrator + payout processor |
| Savings | Pockets (emergency, long term, tax) held by a bank partner; a percentage of each new verified payment can be swept in | Bank-as-a-service + sponsor bank |
| Safety Net advances | Repayable funding for members with a verified earnings record during a slow period (the client's example: good rankings, verified income, two months without sales) | Licensed lender or bank program |
| Legal | Contract review and consultations through a legal network, templates, member pricing on paid plans | Legal network |
| Cybersecurity | Free scam message, link and client checks, incident recovery checklists; identity monitoring on paid plans | Identity monitoring vendor |
| Retirement | Contribution illustration from verified income and links to a retirement provider | Retirement provider |
| Family | Family-relevant cover and sponsored programs | (insurance partners) |
| Career | A plan that reacts to an income gap: profile, bids, specs, pool | none |

Plus a **Safety Score** (explainable components, shown to the member only, never used to rank, hide or gate work) and
**wallet cards that are never added together**: insurance cover (a count, not money), savings (member money at the bank
partner), advance owed (debt) and grants received.

### Free versus paid

Essentials are free on every plan, as the blueprint requires: scam and fraud checks, incident recovery, the insurance
marketplace, assistance applications, Safety Net advances, savings automation, retirement linking, career support, fraud
and new sign-in alerts, and income-gap alerts. Plus and Pro add legal member pricing and included consultations (1 and 3 a
year), identity monitoring and Safety Score history (`app/protection/entitlements.py`). Fraud alerts are never paywalled.

## 2. Money is kept apart by construction

| Money | Where it lives | Can it reach the others? |
|---|---|---|
| Insurance premiums (agency bill) and commissions | Protection ledger, `premiums` fund | No: fund purity is enforced on every entry |
| Assistance grants | Protection ledger, `assistance` fund, capped monthly budget | No |
| Member savings | Held by the bank partner; AutoGig keeps a memo ledger only (`savings` fund) | No, and AutoGig never holds it |
| Platform-paid cover (sponsored programs) and operations | Protection ledger, `operations` fund | No |
| Safety Net advances (lending) | Capital ledger, `bridge:*` book, funded only by the liquidity facility | No: separate ledger, separate accounts |
| Project Credit (lending) | Capital ledger, `credit:*` book | Never stacked with an advance |
| Investments (crypto pools) | Capital ledger, `cpool:*` | Only through an approved, capped liquidity draw |

The protection ledger (`app/protection/ledger.py`) is double entry, balanced per fund, idempotent by key and hash chained,
so editing a past entry breaks `verify()`. An entry that would mix funds or go below zero is refused. Tests assert that an
advance and a claim leave the protection ledger untouched.

Direct-bill insurance (the default) never passes through AutoGig: the member pays the insurer.

## 3. Backend layout (`backend/app/protection/`)

| Module | Responsibility |
|---|---|
| `catalog.py` | Categories, disclosures (versioned), the copy lint (`BANNED_PHRASES`), section catalogue |
| `consents.py` | Disclosure and per-partner data-sharing consents; no partner call without a live consent |
| `partners/` | Adapter contract (`base.py`), sandbox adapters (`simulated.py`), registry and the single `call()` path with timeouts, idempotency and a call log |
| `events.py` | Signed partner webhooks (`insurance.*`, `legal.*`, `identity.*`, `payout.*`, `bank.transfer.settled/returned`) through the shared receiver in `providers/webhooks.py` |
| `insurance.py` | Quotes, enrollment, premiums, documents, renewals (notice 30 days ahead), premium due/overdue reminders, cancellations, claims with documents, commissions |
| `products.py` | Product records staff manage, seeded from each insurance partner's adapter (hide, edit wording, add for that partner's adapter to quote); prices stay the partner's |
| `statements.py` | Partner statement import (CSV or JSON lines): policies, premiums, commissions and payouts matched both ways; issues feed reconciliation |
| `fieldcrypt.py` | Field-level encryption (TOKEN_ENCRYPTION_KEY) of assistance and claim documents, claim descriptions and incident notes; legacy plaintext still reads |
| `sponsored.py` | Platform-paid cover based on work activity (two approvers; refuses health-type cover that would make the platform a MEWA) |
| `earnings.py` | Verified earnings history (marketplace orders, card payments, pool milestones paid by established agencies) |
| `funding.py` | Safety Net advances: profile, reliability ranking, AI-assisted narrative over aggregates, limits, applications, approvals |
| `liquidity.py` | The lending facility drawn from a crypto pool program, exposure limits, reserves, audit |
| `assistance.py` | Grants: eligibility, documents, budget, review, payout |
| `savings.py`, `legal.py`, `cyber.py`, `retirement.py`, `career.py` | The other sections |
| `score.py`, `overview.py`, `entitlements.py` | Safety Score, the member dashboard and records export, plan benefits |
| `admin.py`, `jobs.py` | Staff dashboard, reconciliation (internal records and partner statements), partner status and readiness, enrollment and claim search, `manual_admin` status with a mandatory reason, manual commissions, scheduled work |
| `ledger.py`, `store.py` | The protection ledger and the record collections |

API: `backend/app/routers/protection.py` (its docstring lists every route). Staff routes need `protection.view` to read and
`protection.manage` to act (new `benefits_admin` staff role). Every money decision (advance offers, grants, liquidity draws,
sponsored programs) goes through the existing compliance approvals queue with separation of duties; amounts at or above
the thresholds below need two different approvers.

| Decision | Two approvers from |
|---|---|
| Safety Net advance | $2,500, or any manual-review signal |
| Assistance grant | $750 |
| Liquidity draw | $25,000 |
| Sponsored program | always |

### Scheduled work

`jobs.run()` is the protection pass: resend and poll applications, finish grants, sweep savings, pay sponsored premiums,
liquidity checks, income-gap alerts, renewal notices and premium reminders. Each step is idempotent and one failing step
never stops the rest. It runs inside the capital jobs (`capital/service.run_jobs`, the `scheduled_capital_jobs` worker
cron at :12/:27/:42/:57) and on demand from `POST /api/protection/admin/run-jobs`.

Outside the protection pass: `app/payments_reminders.run_payment_reminders()` reminds pay-link owners 3 days before and
after a milestone's due date (one reminder each, recorded in `pay_link_reminders`). It is not yet on the worker schedule;
hourly is enough. New-device sign-in alerts run inline when a session is first recorded (`account_settings/devices.py`).

## 4. Safety Net advances (repayable funding)

Separate from income protection insurance in product, ledger, wording and data: an advance is repaid and never insurance.

* **Eligibility:** verification level 2 (identity and payout bank account), at least 6 months of verified income in the last 12, at
  least $3,600 verified in 12 months, last income no more than 4 months ago, no open advance or Project Credit.
* **Ranking** (pure, explainable, 7 components) gives a tier: A 75+ points (limit 1.5 × average active month, 2% fee,
  up to 6 installments), B 60+ (1.2 ×, 3.5%, 6), C 45+ (0.8 ×, 5%, 4), D not eligible.
* **Limit:** the lowest of the tier multiple, 30% of 12-month verified income (affordability), $5,000 and the facility's
  per-member cap, rounded down to $50. When the facility has no capital the member is told so instead of seeing $0.
* **Fees and repayment:** one flat fee, shown up front, no late fees, no early repayment cost; first payment in 30, 45 or 60
  days; one free 30-day extension; default after 60 days late, written off on the `bridge:*` book and flagged.
* **Fraud prevention:** income spikes, counterparty concentration, related-party income (same private email domain),
  income from new pool counterparties and velocity send an application to two reviewers with the reasons; risk flags
  are raised in the compliance risk register.
* **AI-assisted assessment:** the reviewer narrative is written from aggregates only (never raw records or identity
  details), falls back to a template, and passes the copy lint.

## 5. Crypto liquidity for future funding

`liquidity.py` draws capital from the `early_pay_usdc` crypto pool's new `safety_net_lending` program into the `bridge:*`
book through an approved allocation. Limits (bounded, editable by `protection.manage`): at most 25% of pool NAV and
$250,000 deployed, 20% of the pool kept liquid, 5% of the facility per member. Returning capital keeps the loss reserve.
Every draw and return is posted on both ledgers and audited, and the admin status reports integrity, headroom and alerts.
**Real transfers are refused**: `LIQUIDITY_LIVE_TRANSFERS=true` makes every draw answer 503, and production refuses to start
with it.

## 6. Switches

| Setting | Default | Effect |
|---|---|---|
| `PROTECTION_CENTER` | blank (follows `SIMULATED_MODULES`); `render.yaml` pins it to `off` | `off`: every `/api/protection/*` route answers 404 and the nav entry is hidden (the session's `modules.protection` is false). `invited`: owners and accounts with `simulated_access` or `protection_access`. `all`: everyone (production also needs `ALLOW_PUBLIC_SIMULATED_MODULES`) |
| `PROTECTION_LIVE_APPROVED` | false | Production refuses `true` in this release |
| `LIQUIDITY_LIVE_TRANSFERS` | false | Production refuses `true` in this release |

The free safety tools (`/api/safety-tools/*`) work for every signed-in account whatever the switch says.

## 7. Partners and webhooks

A partner is a record naming its adapter. Only the sandbox adapter exists; any other adapter fails closed, and even a real
one would be refused until `PROTECTION_LIVE_APPROVED` is set and the partner's readiness checklist (API docs, sandbox,
fee schedule, eligibility rules, enrollment and cancellation, webhooks, claims procedure, data sharing agreement, SLA,
compliance documents, production approval, counsel sign-off) is complete. Credentials are never stored in the database.

Webhooks use the shared receiver: HMAC-SHA256 over `timestamp.body` in `X-Provider-Signature: t=…,v1=…`, a freshness
window, and de-duplication by `(provider, event_id)`. Out-of-order events resolve to the latest effective state. A plan
the member picked never becomes cover: only a signed insurer event with a policy reference and a past effective date does.
Staff can record what an insurer confirmed outside its API (`POST /admin/enrollments/{id}/status`, source `manual_admin`),
with a mandatory reason, audited, and never to `active` without the insurer's policy reference and effective date.

A bank partner that settles later answers a transfer with `pending`: the transfer is `processing`, the savings memo
ledger doesn't move, and pending withdrawals are held against the pocket until `bank.transfer.settled` (booked) or
`bank.transfer.returned` (nothing moved, member told). The sandbox bank does this when its partner record has
`async_transfers: true`. Transfers processing for more than 5 days appear in reconciliation.

Partner statements: `POST /admin/statements {partner, period, format: csv|jsonl, content, replace?}`. The same file is
the same import; a different file for an imported period needs `replace`, which supersedes the earlier one. Lines
AutoGig can't match, amounts that differ and records missing from the statement become reconcile issues
(`source: partner_statement`). A statement never changes a member's record.

## 8. Records and privacy

Every collection is classified in `datarights.DATA_MAP` and listed in [`data-lifecycle.md`](data-lifecycle.md): records with
legal retention (enrollments, premiums, claims, commissions, savings transfers, assessments, consents, the ledger) are
kept; working data (profiles, quotes, scores, alerts, monitoring) is deleted on account deletion; assistance applications,
savings accounts and legal requests are scrubbed. `GET /api/protection/export` returns everything a member has, ledger
entries included.

Assistance and claim documents, claim descriptions and incident notes are encrypted field by field with
TOKEN_ENCRYPTION_KEY (`fieldcrypt.py`); member views, staff views (audited) and both exports decrypt. Without a key the
values are stored as before. Credit documents (`credit/service.py`, owned by the credit module) still store raw bytes.

## 9. Acceptance tests

All in `backend/tests/test_protection_*.py` (68 tests with `test_pricing.py`).

| ID | Covered by |
|---|---|
| AT-1 plan never means cover | `test_choosing_a_plan_never_means_covered_only_the_insurer_does`, `test_manual_underwriting_stays_pending_until_the_insurer_event` |
| AT-2 outages never create cover | `test_partner_outages_never_create_cover` |
| AT-3 signed, fresh, de-duplicated, ordered webhooks | `test_webhooks_are_signed_fresh_deduplicated_and_ordered` |
| AT-4 idempotency under concurrency | `test_quote_and_enroll_are_idempotent_under_concurrency` |
| AT-5 grants reviewed, paid once, budget under concurrency | `test_grant_is_reviewed_reserved_and_paid_once_from_the_assistance_fund`, `test_large_grants_need_two_different_reviewers`, `test_monthly_budget_holds_under_concurrent_approvals` |
| AT-6 segregated, balanced, tamper-evident ledger | `test_protection_ledger_keeps_funds_apart_balanced_idempotent_and_tamper_evident`, `test_agency_bill_premiums_and_commissions_live_in_separate_funds` |
| AT-7 member isolation | `test_members_cannot_touch_each_others_records`, `test_members_cannot_see_each_others_insurance` |
| AT-8 consent before partner calls | `test_no_partner_call_without_live_consent_and_revoking_blocks` |
| AT-9 free essentials | `test_essential_safety_tools_are_free_on_the_basic_plan`, `test_income_gap_alerts_are_free_deduplicated_and_never_promise_a_payment`, `test_first_session_is_silent_and_a_new_device_alerts_once` |
| AT-10 reconciliation | `test_reconciliation_flags_cover_without_an_insurer_reference`, `test_partner_statements_match_both_ways_and_unresolved_lines_reach_reconcile`, `test_a_missing_premium_and_an_unknown_payout_are_reported` |
| AT-11 records export | `test_overview_keeps_wallet_cards_separate_and_export_has_everything`, `test_every_record_collection_is_classified_for_export_and_deletion`, `test_insurance_records_survive_account_deletion_for_the_retention_period` |
| AT-12 wallet never summed | `test_overview_keeps_wallet_cards_separate_and_export_has_everything` (API); the page shows separate cards |
| AT-13 off means 404 and no nav | `test_center_off_answers_404_everywhere_but_safety_tools_stay` |
| AT-14 copy lint | `test_disclosures_and_copy_pass_the_promise_lint` |
| AT-15 production guard | `test_production_refuses_live_protection_and_liquidity`, `test_live_transfers_are_refused` |
| AT-16 explainable score, never gates work | `test_safety_score_is_explainable_and_never_used_for_job_access` |

Safety Net advances: `test_protection_funding.py` (the client's two-months-without-sales example, lifecycle, extension,
default, no stacking, fraud signals, ranking). Liquidity: `test_protection_liquidity.py`. Operations (encryption, claim
documents, statements, products, search, manual status and commissions, renewals and premium notices, async bank
transfers, legal events, staff views and the role matrix over every admin route): `test_protection_operations.py`.
New sign-in alerts: `test_new_sign_in_alerts.py`.

## 10. What existed before and how it relates

* **Order protection tiers** in `capital/` (`test_protection_tiers.py`) are a platform protection fund on orders, not licensed
  insurance, and 20% of advance fees flow into that fund. They are unchanged. They should be called "order protection"
  in copy, never insurance (decision D6 in the traceability doc).
* **The crypto pool program `protection_backstop`** backs those tiers with investment capital. Safety Net lending uses its
  own program (`safety_net_lending`) so investment risk and lending stay visible separately.
* **Project Credit** (`credit/service.py`) now runs on per-product books. Project Credit (`credit:*`) and Safety Net advances
  (`bridge:*`) share the workflow code but never the money, and a member can't hold both at once.
* **Verification** (`verification/service.py`) levels gate advances (level 2) and assistance (level 1). The center only reads
  levels; starting a check stays in the verification module.

## 11. Why members stay

The client's aim is to win and keep free and paying members with automation that is genuinely useful, an advantage money
can't copy. What the center adds to that, all of it automatic once a member opts in:

* **Underwriting from work AutoGig already sees.** Advance limits come from verified earnings (marketplace orders, card
  payments, pool milestones paid by established agencies), not a credit bureau. A competitor can fund advances; it can't
  see this record. Income from new or related accounts is excluded, so the record can't be manufactured.
* **It notices a slow month before the member asks.** An income-gap alert (free on every plan; no income, or a month at
  less than half the six-month average) links the career plan (refresh the profile,
  bid on open specs, pool work), the savings pocket and, if eligible, an advance, in that order.
* **Savings without effort.** A percentage of each new verified payment is swept to the bank partner's pockets, including
  a tax set-aside.
* **Free protection that works on day one.** Scam message, link and client checks and incident recovery are free on every
  plan, which keeps Basic members safe and gives them a reason to come back.
* **Paid plans add services, not access to safety.** Legal consultations, identity monitoring and score history are the
  Plus and Pro extras; nothing essential is paywalled.
* **One explainable Safety Score** with a next step per component, shown to the member only.

## 12. Before anything goes live

Partner agreements per section, counsel sign-off on every disclosure and on the lending and grant programs (licensing by
state and country), the client's answers to the open decisions in the traceability doc (D1 to D7), and a security review of
the first real adapter. Until then the switches above stay off in production.
