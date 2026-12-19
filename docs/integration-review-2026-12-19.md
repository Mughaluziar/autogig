# Remaining backend work and provider readiness, December 19, 2026

Branch `feat/remaining-backend-and-provider-readiness`. Not merged to `main`, not deployed. Everything is simulated or
off until the access in [`provider-access-needed.md`](provider-access-needed.md) is supplied; production config still
refuses live money switches.

## Backend

| Area | What changed | Doc |
|---|---|---|
| Background jobs | Radar alerts, order and email sync, capital jobs, token sync, Stripe event replay, Circle polling, pay-link reminders and verification retention now run **inside the API** with a per-job MongoDB lease (`JOBS_RUNNER`). Before, they only ran in a worker that was never deployed. Owner status at `GET /api/system/jobs`. | `background-jobs.md` |
| Radars | Saved searches editable (alert on/off), dismissed listings and weekly goal kept on the server, Upwork lead status follows its bid (status only, nothing sent). Alerts skip investors and accounts pending deletion. | `radar-bids.md` |
| Account connections | Connection health on every account; `needs_reauth` no longer counts as connected; reconnect; Nango disconnect and failed-auth events. Account Keeper reports unhealthy connections. | `marketplace-accounts.md` |
| Stripe | Connect Express payout accounts and a `stripe_connect` payout rail; Connect webhook; missed-webhook replay; plan switching with proration; checkout status check; four more events; webhook fields read in both API versions; idempotency keys. | `payments.md` |
| Crypto | Circle transfers stored and polled, failed states recorded, per-member sandbox wallet; linking a wallet in Banking needs a signed ownership message. | `circle-sandbox.md` |
| KYC | One verification gate for credit, early pay, cards, transfers and withdrawals with a structured `requires` refusal; expired identity really expires (reminder 30 days before); Stripe Identity adapter; per-provider webhook table; retention purge. | `autogig-credit-workflow.md` |
| Credit advances | Limit from verification level, credit band and repayment history (explained factor by factor); decline reason codes, adverse-action notice (**draft wording, needs legal review**) and one reconsideration; disbursement into the AutoGig balance and repayment from it; monthly borrower statement (JSON and CSV). | `autogig-credit-workflow.md` |
| Banking | Deposits and withdrawals go through the payout outbox; failed or returned payouts are reversed and the member told; daily withdrawal limit; provider references on bank accounts. | `marketplace-and-banking.md` |
| Insurance marketplace and Safety Net | Partner statement import and two-way reconciliation; staff product, enrollment and claim consoles with an audited manual override (never "active" without the insurer's reference and date); manual commissions; claim documents; field-level encryption; renewal and premium notices; async bank settlement; free income-gap alerts; new-device sign-in alerts. | `protection-benefits-center.md`, `safety-net-traceability-and-spec.md` |
| Auth | Random 401 "Invalid session token" fixed: PyJWT refused tokens whose `iat` was a second ahead of the local clock (instances or a VM clock disagreeing). Our tokens skip only the `iat` check; `exp` stays strict. | — |

## Frontend (client's Mission Control design)

- `SectionHero` gives inner pages the Mission Control header at a smaller scale; title sizes are unified.
- Freelancers get the same Agent Fleet, Job Radar, Gig Radar and Banking as agencies (shared components, role-aware links).
- Card grids became list rows; rows of KPI tiles became one `SummaryBar` (fleet, protection, banking, crypto pools, treasury, money, accounts).
- Verification opens **in place** wherever the server asks for it (`useVerificationGate`) and the action retries once verified; credit applies, decline notices, statements and repayments are dialogs on the existing pages. The Insurance entry routes into Protection when that module is on.
- New in-place UI: payout account on Earnings/Money, plan switching, connection health with reconnect/disconnect, saved-search alerts, the benefits staff console (enrollments, claims, products, statements, ledger, partner calls), reviewer evidence in approvals, background jobs (owner, Integrations).

## Checks run

- Backend: full suite on the combined branch (see the PR for the final count). Pre-existing order-dependent failures were
  traced to the `iat` issue above.
- Frontend: `tsc --noEmit` clean, `next lint` clean, `npm run build` succeeds, deploy-guard tests 13/13, static QA 26 pass / 3 warn / 0 fail.
- **Not done:** no browser pass of the new pages, no e2e run (`scripts/qa/e2e.mjs` labels were updated for the new
  repay and verification text), nothing tried against real Stripe, Circle, Nango or partner sandboxes.

## Known limits

- Nango's delete-connection call (`DELETE /connection/{id}?provider_config_key=`) needs a check against the live API.
- Members can't download their own claim files yet (staff can, audited).
- Pay-link reminders go to the owner in the app only: pay links hold no client email consent.
- Investor attestation still opens on Capital; marketplace raise/invest are not verification-gated by the server.
- Pressing Escape in the verification dialog opened over another dialog closes both.
- If an arq worker is ever deployed, set `JOBS_RUNNER=false` on the API or jobs run twice.
