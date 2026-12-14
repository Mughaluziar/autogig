# Investor and partner demonstration, Monday 2026-12-14

## Before anything else: check whether live registration is open
The full release `d2274f3` is live (deployed 2026-12-14 00:31 local). Registration on it opens only once
`EMAIL_VERIFICATION_REQUIRED` = `false` is set in Render (take an Atlas backup first, then Save and deploy). Check:

```
curl -s https://autogig-pi.vercel.app/api/auth/providers     # open when it shows "enforced":false
```

* **`"enforced":true`:** nobody can register on the live site. Run the signed-in demo on the local stack (below).
* **`"enforced":false`:** make one test signup of each type before promising it. New accounts are unverified, so money
  modules refuse their changes, and password reset stays unavailable.
* Live sign-in otherwise works only for an account that already exists and is verified.
* Verified live demo accounts: `scripts/ops/seed-demo-accounts.py` creates them (accounts only, random passwords in a
  private file). It writes to the production database, so it needs a backup, the connection string and your approval.
  It has not been run.
* When an email sender exists: turn `EMAIL_VERIFICATION_REQUIRED` back to `true` first, then set the sender.

## Say this up front
"AutoGig is in beta. No real money moves. Protection, early pay, investing, pools, tokens and crypto are simulations.
Cards and lending are not available, and online payments are off."

## What is what
| Status | Features |
|---|---|
| **Operational** (the software really does it) | Public site; accounts, roles and access control (locally); agency and freelancer dashboards; freelancer profile, specs/bids pool, messages, contracts, earnings records; agency orders and pool; agent fleet setup, guardrails and approvals queue; analytics on your own data; invoices and pay links as records; referral links; data export |
| **Simulated** (ledger entries only, no money, no contract) | Order protection and claims, early pay, project funding and capital, banking balances and transfers, virtual debit card, investor marketplace, pools, token, crypto, identity verification |
| **Needs a provider, not switched on** | Email delivery (signup codes, reset, notifications); AI drafting and AutoBot chat (model key and, for chat, a backend deployment); card and crypto payments (Stripe, Circle); card issuing and lending (licensed partners); Google/Apple/GitHub/Microsoft sign-in; job sources that need an API key or approval; automatic sending to Upwork, Fiverr and similar (people send proposals themselves) |

**Do not open (they say "Coming soon"):** Calendar and the freelancer "QA & Submissions" menu items, and the addresses
`/dashboard/clients`, `/contracts`, `/milestones`, `/freelancers`, `/bidding`.

## Protection & Benefits Center: not built
There is no such module. What can be shown is **simulated order protection** (Capital page and the home page
calculator). Insurance, benefits, retirement, legal and emergency assistance are designed only
(`docs/safety-net-traceability-and-spec.md`). If asked, say "planned, needs licensed partners".

## Start the local demo
Once: follow the setup lines at the top of `scripts/demo/local-demo.sh` (Docker, Node, Python, Chromium).
Then run `scripts/demo/local-demo.sh` and wait for "Demo ready". Password for every account: `Demo-Synthetic-Pass-2026`.
Every name and figure is invented; say so.

**AI replies in this local stack are canned.** Proposal drafts and AutoBot chat answers come from a stand-in, not a
model. Say "sample response" when you show them. Do not present them as AI quality.

## Running order (about 15 minutes)
1. **Public site** (live): home page, freelancer/agency/investor switch, job radar preview, pricing, transparency.
2. **Freelancer automation** (local, `maya.freelancer@demo.example.test`): profile, Specs, submit a bid, messages,
   contracts, earnings. Point out that a person reviews and sends every proposal.
3. **Agency dashboard** (local, `hana.agency@demo.example.test`): command view, pool, accept a bid, orders, agent
   fleet and its approval queue.
4. **AutoBot** (local): guided tour, then one chat question, introduced as a sample response. On the live site show the
   guided tour only.
5. **Financial simulations** (local, `owner@example.test`): crypto pools; investor view with
   `ava.investor@demo.example.test` at `/investor/pools`. Point at the simulation labels.
6. **Protection** (local): order protection on the Capital page, with the sentence above about what is not built.

## Do not promise
Insurance cover or payouts, benefits, returns, a card or loan date, platform counts, live payments, bank partners.

## If something fails
Refresh once; then continue with screenshots. Do not deploy new code on the day. Open the live site a few minutes early:
the API host can take a while to answer the first request after being idle.
