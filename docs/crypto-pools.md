# Crypto investment pools (simulated USDC)

_Built 2026-12-06 for the 2026-12-07 demonstration. Status: **built and tested in simulation mode only.**_
No USDC is held, received or sent, no blockchain is contacted, and nothing here is an offer of an investment. Transaction
hashes and confirmations are simulated and labelled that way on every screen. Real pools are a legal decision first
(see [Before anything is real](#before-anything-is-real)).

## What it does

Investors put USDC into a pool and get pool shares priced at the pool's value (NAV). The operator deploys pool cash into
the platform's own programs (early payments, the protection backstop, marketplace raises) and records what comes back.
Anything returned above the principal is **realised income**; anything below is a loss every holder shares. Payouts are
declared only from realised income and need a second person's approval. Withdrawals go through a queue.

| | USDC Early-Payment Pool (`early_pay_usdc`) | USDC Marketplace Pool (`marketplace_usdc`) |
|---|---|---|
| Programs | Early payments on verified orders, protection fund backstop | Platform Index (A and B raises), project-funding agreements |
| Risk label | Moderate | Higher |
| Deposit | 100 to 250,000 USDC | 500 to 100,000 USDC |
| Withdrawal notice | None | 72 hours |
| Reviewed withdrawals | 10,000 USDC or more (two people from 50,000) | 5,000 USDC or more (two people from 25,000) |
| Payouts | Monthly, from realised income | Quarterly, from realised income |

The terms live in `CATALOGUE` in `backend/app/capital/crypto_pools.py`. They are placeholders for the demo, not approved terms.

## The four workflows

**Deposit.** Requires the existing simulated identity check with the investor role. The first deposit in each pool needs the
pool's risk disclosure ticked. Two sources:

- **Autopilot USDC balance:** credited at once.
- **Linked wallet** (Banking → Crypto wallet): shows a simulated transaction id and 3 simulated confirmations, one every
  4 seconds, then mints shares.

Shares are bought at the current NAV, rounded down, so rounding favours the pool. Every deposit carries an idempotency key.

**Withdrawal.** Ask for an amount or "Everything", paid to the USDC balance or a linked wallet. A wallet payout shows
"Sending" until its simulated confirmations arrive.

- Amounts over the pool's threshold go to **Compliance → Approvals** first. Nobody approves their own withdrawal.
- After approval, or straight away for small amounts, the request waits out the pool's notice period, then joins a
  **first-in, first-out queue**.
- The queue pays only from **liquid USDC**: cash minus declared, unpaid payouts. A request that doesn't fit waits for
  liquidity, and so does everyone behind it. Recording a return or a new deposit lets the queue move.
- Shares are redeemed at the NAV **when paid**, so the payout is an estimate until then.
- One open withdrawal per investor per pool. It can be cancelled until it's paid.

**Investor payout.** The operator previews an amount, then declares it for a period such as "December 2026".

- Declaring snapshots the holders and splits the amount pro rata to their shares (largest remainder, every cent
  allocated). The amount is set aside at once, so withdrawals can't spend it.
- The payout then needs a **different person's** approval (two people at or above the pool's dual threshold).
- Each holder chooses **USDC balance** or **Reinvest**. A reinvested share buys new shares at NAV.
- If the payout is rejected or expires, the set-aside amount returns to the pool.
- Only one payout can be in progress per pool.

**Operator allocations.** **Deploy** moves liquid cash into a program. **Record return** brings it back as income or a loss.
These are the only source of income or loss: nothing accrues, and no rate is assumed.

### Rules that keep it honest

- **Payouts only from realised income that still belongs to today's holders.** A withdrawal at NAV carries the holder's
  share of undistributed income (or of net losses) out with it, recorded in `retained_out`. A later payout can't hand the
  remaining holders their own capital labelled as income, so the share price never drops below what holders paid
  because of a payout. Tests: `test_a_withdrawal_takes_its_share_of_*`.
- **No forecasts.**
  - No APY, projected return, yield chart or "earn" wording.
  - Past payouts are listed as "what this pool has paid, not a forecast".
  - `scripts/qa/gapcheck.mjs` fails the build if the pool screens use return-promising words or wallet-signing calls.
- **Money steps survive a crash.** Every step records its intent, posts one idempotent ledger entry, then marks itself done.
  The scheduled capital job (`run_jobs`, also the "Run jobs now" button) finishes anything interrupted. Reads also process
  due queue items, so a notice period that has passed pays on the next page load.
- **Each pool's books balance on their own.** Money crossing a pool's boundary goes through `clearing:cpool_funding`.
  The compliance console's ledger view and the operator console run three checks: each pool balances, declared payouts
  match what the pool owes, and no pool owes more than its cash.

## Ledger accounts

| Account | Meaning |
|---|---|
| `cpool:<pool>:cash` | Liquid USDC (simulated) |
| `cpool:<pool>:deployed` | Capital out in programs |
| `cpool:<pool>:payable` | Declared, unpaid payouts (a liability) |
| `cpool:<pool>:capital` | Holders' contributed capital |
| `cpool:<pool>:income` / `losses` | Realised income and losses from recorded returns |
| `cpool:<pool>:distributed` | Payouts declared |
| `cpool:<pool>:retained_out` | Holders' share of undistributed income (or net losses) that left with withdrawals |
| `cpshares:<pool>:issued` / `cpshares:<pool>:<user>` | Pool shares (unit `CPSHARE`; 1,000,000 units = one share, worth 1.00 USDC at launch) |

- NAV = cash + deployed + payable.
- Payout limit = income − losses − distributed − retained_out.
- Entry kinds: `cpool_deposit`, `cpool_withdrawal`, `cpool_payout_declared`, `cpool_payout`, `cpool_reinvest`,
  `cpool_payout_cancelled`, `cpool_deploy`, `cpool_settle`. All carry settlement `simulated`.
- The treasury lists the pool accounts by name and keeps holder accounts aggregated.

## API

Investor routes sit behind the simulated-modules gate (`SIMULATED_MODULES`). Operator routes need `compliance.view` to
read and `finance.configure` to act. Approvals are decided with the existing
`POST /api/compliance/approvals/{id}/decision`. Approval kinds are `pool_withdrawal` and `pool_payout`, both needing
`compliance.approve`.

| Method and path | Who | What |
|---|---|---|
| `GET /api/crypto-pools` | Investor | Pools, positions, USDC balance, linked wallets, what blocks investing |
| `GET /api/crypto-pools/{pool}` | Investor | One pool, the position and its activity |
| `GET /api/crypto-pools/activity?pool=` | Investor | Deposits, withdrawals and payouts received |
| `POST /api/crypto-pools/{pool}/deposits` | Investor | `{amountCents, source, walletId, acceptTerms, idempotencyKey}` |
| `POST /api/crypto-pools/{pool}/withdrawals` | Investor | `{amountCents` or `all, destination, walletId, idempotencyKey}` |
| `POST /api/crypto-pools/withdrawals/{id}/cancel` | Investor | Cancel before it's paid |
| `PUT /api/crypto-pools/{pool}/preference` | Investor | `{payoutPreference: "usdc_balance" or "reinvest"}` |
| `GET /api/crypto-pools/admin/overview` | Staff | Every pool with allocations, queue, payouts, holders and the checks |
| `POST /api/crypto-pools/admin/{pool}/allocations` | Finance | Deploy `{amountCents, program, note}` |
| `POST /api/crypto-pools/admin/allocations/{id}/settle` | Finance | Record the return `{returnedCents, note}` |
| `POST /api/crypto-pools/admin/{pool}/payouts/preview` | Finance | What a payout would pay, and any problems |
| `POST /api/crypto-pools/admin/{pool}/payouts` | Finance | Declare `{amountCents, period, note}` |
| `POST /api/crypto-pools/admin/{pool}/status` | Finance | `open` or `paused` (pausing stops deposits only) |
| `POST /api/crypto-pools/admin/run` | Finance | Run the pool jobs now |

Error codes:

- 403: identity not verified.
- 409: pool paused, not enough liquidity or realised income, or a payout already in progress.
- 422: risk disclosure not accepted, or amount out of range.

## Screens and files

- **Investor:**
  - `/investor/pools`: pool cards and the investor's totals.
  - `/investor/pools/{pool}`: position, payout preference, deposit and withdraw, step trackers, history, past payouts and
    risks.
  - Listed in the investor navigation and on the investor home.
- **Operator:** `/dashboard/crypto-pools` (Finance section, `compliance.view`): checks, pause and reopen, figures,
  allocations, payouts, the withdrawal queue and holders.
- **Approvals:** `/dashboard/compliance?tab=approvals`, shown as "Pool withdrawal" and "Investor payout".
- Backend:
  - `backend/app/capital/crypto_pools.py`
  - `backend/app/routers/crypto_pools.py`
- Frontend:
  - `lib/crypto-pools.ts`
  - `components/crypto-pools/`
  - `app/investor/pools/`
  - `app/dashboard/crypto-pools/`
- Data rights: the six `crypto_pool*` collections are in the data map (`docs/data-lifecycle.md`). Holding pool shares
  blocks account deletion until they're withdrawn.

## Tests

- **Automated pool tests.** `cd backend && pytest tests/test_crypto_pools.py` runs 15 tests in about 25 seconds in memory
  mode. They cover:
  - deposits from the balance and from a wallet
  - idempotency and the risk disclosure
  - small, reviewed, notice-period and liquidity-limited withdrawals, in queue order
  - finishing an interrupted withdrawal
  - pro-rata payouts with reinvestment, the second-person rule and rejection
  - cash set aside for a payout
  - shared losses
  - income and losses leaving with withdrawals
  - treasury listing
  - deletion blocking

  After each scenario the books must balance, each pool must sum to zero, and every integrity check must pass.
- **Full backend suite.** It passes with the pools in place (899 passed, 10 skipped).
- **Browser walkthrough.** On 2026-12-06 the walkthrough below was run end to end in headless Chromium against the seeded
  stack: 22 checks across investor, officer and operator screens at desktop and phone sizes. It found no console errors
  and no sideways scrolling. That run was a one-off and is not checked into the repository.

## Monday demo

### Setup (about 15 minutes)

1. Start the local stack exactly as in [`docs/client-demo-recordings.md`](client-demo-recordings.md) section 1:
   - a throwaway loopback MongoDB
   - `scripts/qa/local-api.py` with `SIMULATED_MODULES=all` and `OWNER_EMAILS=owner@example.test`
   - the production frontend on port 3100
2. Seed the pools. The script refuses any server that isn't the local test runner, and running it twice does nothing:

   ```bash
   BASE=http://localhost:3100 API=http://127.0.0.1:8010 node scripts/qa/crypto-pools-seed.mjs
   ```

3. Open two browser profiles side by side, for example a normal window and a private one. The two-person rule needs a
   second person: sign the officer into one, and the operator and investors into the other. For a single presenter you
   can instead start the API with `FINANCE_DUAL_CONTROL=false`. The console then shows "Dual control OFF" and marks those
   approvals, which is weaker on screen, so prefer two windows.

Password for every account: `Demo-Synthetic-Pass-2026`.

| Account | Role | Seeded state |
|---|---|---|
| `owner@example.test` | Platform owner and pool operator | Ran the history below |
| `carla.compliance@demo.example.test` (Carla Reyes) | Compliance officer | Approved the November payout |
| `ava.investor@demo.example.test` (Ava Thompson) | Investor | 10,000 in the Early-Payment Pool, 1,500 in the Marketplace Pool, 593.75 USDC on balance |
| `ben.investor@demo.example.test` (Ben Okafor) | Investor, reinvests payouts | 6,000 in Early-Payment, 2,500 in Marketplace |
| `iris.investor@demo.example.test` (Iris Novak) | Investor | No position; 5,000 USDC and a linked wallet |

Seeded history:

- Early-Payment Pool:
  - Batch 1: 8,000 deployed and returned as 8,240, giving 240 of income.
  - Batch 2: 9,000 deployed and still out.
  - A 150 USDC "November 2026" payout, declared by the owner and approved by Carla.
- Marketplace Pool: 2,500 deployed.

The seed prints the resulting figures: Early-Payment Pool value 16,146.25 USDC with 7,146.25 liquid.

### Walkthrough (10 to 12 minutes)

The figures below are what the rehearsal produced. Dates and exact cents can differ slightly if you change the order.

1. **Iris: the pools** (`/investor/pools`).
   - Point out the two pools with their risk labels, the "Simulated" badges and the disclosure.
   - Point out that there is no APY anywhere and that past payouts are labelled "not a forecast".
2. **Iris: deposit from a wallet.** Open the Early-Payment Pool. Choose Deposit, Pay from "Linked wallet", enter 1,000,
   tick the risk disclosure and press Deposit.
   - The tracker shows Sent, then Confirming 0/3 with a "simulated tx" id.
   - After about 12 seconds the shares are issued and the position shows 999.99 USDC (rounding favours the pool).
3. **Ava: withdraw everything** (about 10,056 USDC). Choose Withdraw, Everything, then Withdraw. It's over the
   10,000 review threshold, so it shows "Waiting for approval".
4. **Carla: approve it** (Compliance → Approvals).
   - The card reads "Pool withdrawal" with a plain-language reason under "Evidence and context".
   - Approve it. The toast reads "Approved and carried out".
   - Back with Ava, the withdrawal is **in the queue, waiting for liquidity**: the pool has 8,146.25 liquid because
     9,000 is still deployed.
5. **Owner: record the return** (Crypto pools → Early-Payment).
   - On batch 2, enter 9,180 and press Record return. That is +180 of income.
   - The queue pays Ava straight away: **10,161.81 USDC**. Her shares earned their part of batch 2 while she waited.
   - Point out "Undistributed 111.64 USDC, 158.36 USDC of income left with withdrawals": Ava took her share of the
     income with her.
6. **Owner: declare the December payout.** Enter 100 with the period "December 2026", press Preview (2 holders, from
   14.10 to 85.90 each), then Declare.
   - The status is "Waiting for approval".
   - In Compliance the owner can't approve their own payout: the button is disabled with "someone else decides it".
7. **Carla: approve the payout.**
   - Ben's 85.90 is reinvested in new shares.
   - Iris's 14.10 goes to her USDC balance. Show it in her activity as "December 2026 payout".
   - The operator console's three checks stay green.
8. **Ben: notice period** (Marketplace Pool, on a phone if you like). Withdraw 1,000. It shows "In the queue, notice
   until" 72 hours from now and can be cancelled.

What to say about live and simulated:

- The pool logic, queue, approvals, ledger and audit trail are real application logic.
- USDC, wallets, transaction ids, confirmations and the bank are simulated.
- The terms are placeholders.

To start over, restart the API with a new `MONGODB_DB` name and run the seed again.

## Before anything is real

Real crypto pools are **blocked** on decisions outside the code (`docs/autogig-funding-requirements.md` #4 and #8):

- **Securities and fund law.** Pooled USDC with pro-rata payouts is very likely a security or collective investment scheme.
  It needs counsel's opinion, an exemption (for example accredited investors only) or a licensed partner, offering
  documents and investor limits.
- **Custody and money transmission.** A qualified custodian or licensed partner to hold USDC, plus state money-transmitter
  analysis. No platform-held keys.
- **KYC/AML.** Real identity checks, sanctions screening of investors and wallet addresses, chain monitoring of incoming
  funds, and the Travel Rule for transfers.
- **Chain integration.** Confirmations come from a node or indexer and not a timer, along with reorg handling, address
  ownership proof and gas policy. The simulated `tx_hash` is replaced by the real one.
- **Approved terms.** Thresholds, notice periods, limits, payout policy, the operator's fees (none today) and how program
  income is attributed to pools.
- **Tax and reporting.** Investor statements and tax forms for payouts and redemptions.
- **Operations.** Named staff for both approval roles, an incident plan for a USDC de-peg or freeze, and an external audit
  of the ledger.
