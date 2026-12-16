# Frontend coordination: Project Credit, verification, pricing and the Protection Center

For Zubaid, from the backend side. Date: 2026-12-15, updated 2026-12-16. Branch: `feat/protection-benefits-center`,
which builds on `main` (the owner's `design/mission-control` is in `main` since the 2026-12-15 release).

## 1. Project Credit and verification inside the workflow

The client asked for Project Credit inside the workflows instead of a standalone page, and for verification inside the
user journey without weakening security. Three versions of this exist now:

| Where | What | State |
|---|---|---|
| `design/mission-control` (owner) | `components/dashboard/next-steps.tsx`, shown on both dashboards and freelancer earnings; nav entries for credit and verification removed; `ContractFunding` and `VerifyNudge` (from `useVerification()`) on contracts, money and onboarding | in `main` |
| `feat/ui-improvements-mascot` (yours, `09b6667`) | `components/shared/inline-credit-strip.tsx`, `components/shared/inline-verification.tsx` on billing, plan and onboarding | not merged |
| this branch | `NextSteps` reads real status from the server through `useJourney()` (`lib/journey.ts`) | ready |

When this branch merged `main`, `NextSteps` kept the server-driven version and took the owner's "Finish setting up"
title for while identity is still open. `ContractFunding` and `VerifyNudge` stay as the owner wrote them.

To avoid a fourth version, please use `NextSteps` or `useJourney()` and drop the two static strips. Same props as
before (`base`), plus `only` to show one step and `title`:

```tsx
<NextSteps base="/freelancer" only={["credit"]} title="Fund your next project" />   // contracts, earnings, billing
<NextSteps base="/dashboard" only={["verification"]} title="Verify your account" />  // onboarding, plan
```

Why the static strips can't ship as they are:

* **"Up to $10,000"** is wrong: Project Credit and Safety Net advances go up to **$5,000**, and only for accounts that pass
  the checks. The journey endpoint returns the real minimum, maximum and the member's reasons.
* **A static link can lead to a refusal page.** Credit and verification follow `SIMULATED_MODULES` (open to everyone in
  production today, invite-only or off on other deployments), and platform owners can't take credit at all.
  `NextSteps` shows a step only when the server says this account can open it, and renders nothing otherwise.
* **"Account & payout verification active" / "Manage 2FA"**: email confirmation is not payout or identity verification,
  and there is no two-factor authentication in the app yet. Email prompts are handled by the owner's
  `VerifyEmailPrompt` in the account gate.

What the server sends (`GET /api/journey/verification`, `GET /api/journey/credit`): status only, never names, ID numbers,
documents or bank details. Starting a check or an application still happens on its own page, behind its access rules
and consent. Please don't infer verification from `user.emailVerified`.

```jsonc
// /api/journey/verification
{ "emailVerified": true, "level": 1, "label": "Identity verified", "next": { "step": "bank", "label": "Verify a payout bank account" },
  "unlocks": ["…"], "identity": true, "bank": false, "income": false, "background": false,
  "moduleAvailable": true, "href": "/freelancer/verification" }
// /api/journey/credit  ({"available": false} when the module isn't open to this account)
{ "available": true, "eligible": false, "reasons": ["…"], "minCents": 10000, "maxCents": 500000, "maxInstallments": 6,
  "application": null, "agreement": { "status": "active", "openCents": 52000, "nextDueAt": "…", "nextDueCents": 17250 },
  "href": "/freelancer/credit", "settlement": "simulated", "notice": "…" }
```

Mission Control's Action Queue also gets a credit offer waiting, a credit payment due within a week and unread protection
alerts from `useJourneyQueue(base)` (`components/dashboard/journey-queue.ts`).

## 2. Pricing

The client's rule: every subscription price ends in .99 (Plus $9.99, Pro $19.99). This branch sets prices in one place:
`backend/app/pricing.py` (cents) mirrored by `lib/pricing.ts`, with a test that they agree. Please read prices from
`lib/pricing.ts` instead of literals.

What to expect when you rebase on this branch:

* **Bids pack:** $9.99 on both branches now, so every price ends in .99.
* **Yearly toggle:** removed here, because there is no yearly Stripe price, so a yearly figure couldn't be bought. `main`
  shows it again ($7.99 and $15.99 "billed yearly", page only); this branch removes it when it merges `main`, pending the
  owner's confirmation. If the client wants yearly billing it needs a Stripe price first, and that price must end in .99 too.
* `PRO_PLAN` in `backend/app/routers/billing.py` is gone (the Pro price comes from the plan list).
* Files both branches change: `app/(marketing)/pricing/page.tsx`, `app/dashboard/money/plan/page.tsx`,
  `app/freelancer/billing/page.tsx`, `components/checkout/billing.ts`, `lib/landing.ts`, `lib/mock-data.ts`,
  `lib/utils.ts` (your `formatCurrency` change is identical), `backend/app/routers/billing.py`, `backend/app/seed.py`.

## 3. Protection & Benefits Center pages

`/freelancer/protection` and `/dashboard/protection` (one component for both roles), and `/dashboard/protection/admin`
for staff with `protection.view`. The nav entry uses the new `module: "protection"` field in `nav-config.ts` and is shown
only when the session's `user.modules.protection` is true: with `PROTECTION_CENTER=off` every `/api/protection/*`
route answers 404 and the entry disappears (acceptance test AT-13). API and rules: `docs/protection-benefits-center.md`.

Rules the pages follow, worth keeping in any restyle:

* The wallet cards (insurance cover, savings, advance owed, grants) are never added together (AT-12).
* Never say "covered" until the insurer confirms (`coverageState.covered`).
* Safety Net advances are repaid and are not insurance; assistance grants are not repaid.
* Every money figure carries a "Demo" tag while the center is simulated.

## 4. Mission Control

The owner's `components/dashboard/mission-control.tsx` is the shared layout for both roles. The original Command Center
source is recovered byte for byte in `docs/mission-control/original-command-center.tsx.txt` (see the README there).
