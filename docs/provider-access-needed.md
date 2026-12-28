# Provider access needed (consolidated, 2026-12-19)

Everything below is built and tested against mocked provider APIs. It stays off, or runs in simulation, until the
access listed here is supplied. Nothing in this list is needed to deploy: without these values the app starts, shows
"not switched on yet" where relevant, and moves no real money.

**How to hand over secrets:** type them into Render (backend) or Vercel (website) yourself. Never paste them into
chat, email or the repository. Backend variables go on the API service; only `NEXT_PUBLIC_*` values belong on
Vercel, and none of the values below is `NEXT_PUBLIC_*`.

**Approvals that are not credentials.** Several switches are sign-offs, not keys. Production config refuses them in
this release, so approval in writing is followed by a code change:

| Switch | Who signs off | What it unlocks |
|---|---|---|
| `FINANCE_PROVIDERS_APPROVED=true` | Client + counsel, after partner contracts | Any live KYC, payout or card provider (Stripe Identity, Stripe Connect transfers, a bank or card partner) |
| `PROTECTION_LIVE_APPROVED=true`, `PROTECTION_CENTER` | Client + counsel + each partner's 12-item readiness list | Real insurance, legal, bank, retirement, identity-monitoring and payout partners |
| `PAYMENTS_CRYPTO_ENABLED`, live Circle keys, `TOKEN_MAINNET_ENABLED` | Client + counsel (securities, custody, money transmission) | Real crypto payments and mainnet |
| `JOB_SOURCES_APPROVED`, `REDDIT_COMMERCIAL_APPROVED`, `FREELANCER_API_APPROVED`, `OUTLOOK_INBOX_READ_APPROVED` | Client, after reading each source's terms | Extra job feeds, Freelancer.com live bids, Outlook inbox reading |
| Fee and protection rates, adverse-action notice wording, retention periods | Client + counsel | Final wording and numbers (today labelled draft or proposed) |

---

## 1. Stripe: payments, plans, payouts, identity (one Stripe account covers all four)

Start in **test mode** (`sk_test_…`); production refuses live keys in this release.

| What to provide | Variable | Unlocks |
|---|---|---|
| Secret key (or restricted key, permissions below) | `STRIPE_SECRET_KEY` | Pay links, plan checkout, credit packs, customer portal, plan switching, event replay |
| Signing secret of the platform webhook | `STRIPE_WEBHOOK_SECRET` | Payments and billing webhooks |
| Signing secret of the **Connect** webhook (a second endpoint) | `STRIPE_CONNECT_WEBHOOK_SECRET` | Payout-account status, payout paid/failed |
| Identity-enabled key, if different from the main key | `STRIPE_IDENTITY_SECRET_KEY` (falls back to `STRIPE_SECRET_KEY`) | Real ID-document + selfie checks |
| Identity webhook secret | `PROVIDER_WEBHOOK_SECRETS=stripe_identity:whsec_…` | Identity results |
| Where Stripe returns a member after the ID capture | `STRIPE_IDENTITY_RETURN_URL` | Return page |
| To route payouts through Connect | `PAYMENT_RAILS_PROVIDER=stripe_connect` | Freelancer payouts as Stripe transfers. **Blocked in production by this release** (see below) |
| To verify identity through Stripe | `VERIFICATION_PROVIDER=stripe_identity` | KYC through Stripe Identity. **Blocked in production by this release** |

**Do not set `FINANCE_PROVIDERS_APPROVED=true` or `PROTECTION_LIVE_APPROVED=true` on production:** this release refuses
to start with either one (`backend/app/config.py`). Lifting that is a code change to make after the written approvals,
so Connect payouts and Stripe Identity can be tried only outside production today.

Dashboard setup (done by the account owner):
1. **Webhook endpoint** `https://autogig.com/api/payments/stripe/webhook`, with the events listed by the owner's
   readiness check (Integrations → Stripe readiness). They include `checkout.session.completed`,
   `checkout.session.async_payment_succeeded|failed`, `checkout.session.expired`, `customer.subscription.updated|deleted`,
   `customer.subscription.trial_will_end`, `invoice.paid`, `invoice.payment_failed`, `invoice.payment_action_required`,
   `charge.refunded`, `charge.dispute.*`, and `transfer.reversed` once Connect payouts are on.
2. **Connect**: turn on Connect with **Express** accounts, complete the platform profile, choose who carries
   losses on connected accounts, set the payout schedule. Add a second webhook endpoint
   `https://autogig.com/api/payments/stripe/connect-webhook` for **events on connected accounts**: `account.updated`,
   `account.application.deauthorized`, `payout.paid`, `payout.failed`.
3. **Customer portal**: save a portal configuration (card update, invoices, cancel).
4. **Identity**: request access to Stripe Identity, add a webhook for `identity.verification_session.verified`,
   `requires_input`, `canceled` pointing at `https://autogig.com/api/providers/webhooks/stripe_identity`.
5. **Crypto (optional, later)**: enable stablecoin payments on the account before `PAYMENTS_CRYPTO_ENABLED`.
6. A **restricted key** needs write access to Checkout Sessions, Customers, Subscriptions, Billing Portal, Products,
   Prices, Accounts, Account Links, Login Links, Transfers, Identity Verification Sessions; read access to Events,
   Webhook Endpoints, Payment Intents, Charges.

## 2. Banking, cards, bank linking, background and credit checks (vendor not chosen yet)

The adapters plug into one interface each (`backend/app/providers/`, `backend/app/verification/providers.py`). The
client chooses vendors; each needs a contract, sandbox keys and a webhook secret. Once chosen, we write the adapter
(as was done for Stripe Identity) and test it in the vendor's sandbox.

| Capability | Example vendors | Selected with | Also needs |
|---|---|---|---|
| Bank payouts and collections (ACH), member balances | Stripe Treasury, Unit, Treasury Prime | `PAYMENT_RAILS_PROVIDER` (Stripe Connect already covers freelancer payouts) | Sponsor bank, `PROVIDER_WEBHOOK_SECRETS` entry |
| Debit card issuing | Stripe Issuing, Lithic, Marqeta | `CARD_ISSUING_PROVIDER` | Program manager approval, card-network approval |
| Bank account linking and income | Plaid, Argyle | bank-account and income checks | Plaid: client id, secret, `processor token` for the payout partner |
| Background checks | Checkr | `VERIFICATION_PROVIDER` (per-check split is a small change) | FCRA permissible-purpose setup |
| Credit bureau (soft pull) | Experian, Equifax, TransUnion | `VERIFICATION_PROVIDER` | Bureau membership, counsel-approved adverse-action notice |
| Sanctions / PEP screening | Included with most KYC vendors | identity check | — |
| Lending (credit advances with real money) | Bank partner or licensed lender | — | Lending licence or partner; counsel |

## 3. Protection & Benefits Center partners

Each partner is a record with a 12-item readiness checklist (API docs, sandbox, fee schedule, eligibility, enrolment and
cancellation, webhooks, claims procedure, data-sharing agreement, SLA, compliance documents, production approval,
counsel sign-off). Webhooks arrive at `POST /api/providers/webhooks/{slug}` signed with the secret in
`PROVIDER_WEBHOOK_SECRETS`. Each partner record names the variable that will hold its API key.

| Partner type | Needed for | Provides |
|---|---|---|
| Licensed insurance broker/agency (pilot), carriers or MGA | Quotes, enrolment, policy status, claims hand-off, renewals | API or file feeds, monthly **statements** (the new statement import reconciles them) |
| Legal services network | Contract review, nonpayment help, referrals | Referral API or intake form |
| Bank-as-a-service + sponsor bank | Emergency and tax savings pockets | Account opening, transfers, settlement webhooks (`bank.transfer.settled|returned`) |
| Retirement provider | SEP IRA / Solo 401(k) links | Referral links or API |
| Identity-monitoring vendor | Identity-theft monitoring | Enrolment API, alert webhooks |
| Payout processor | Assistance grant payouts | Payout API (Stripe Connect can serve this) |

## 4. Crypto: Circle sandbox and the token program (testnet only)

| What | Variable | Notes |
|---|---|---|
| Circle sandbox API key | `CIRCLE_API_KEY` (`TEST_API_KEY:…`) | Live keys are refused |
| Entity secret | `CIRCLE_ENTITY_SECRET` | 64 hex characters we generate, registered once in the Circle console; keep the recovery file offline |
| Wallet set | `CIRCLE_WALLET_SET_ID` | Created by `POST /api/circle/wallet-sets` once the two above are set |
| Webhook | Circle console subscription to `https://autogig.com/api/circle/webhook` | No secret: Circle's public key is fetched |
| Token deploy (Base Sepolia) | `contracts/.env`: `DEPLOYER_PRIVATE_KEY`, `BASE_SEPOLIA_RPC_URL`, `BASESCAN_API_KEY`, `SAFE_ADDRESS`, `ALLOWED_COUNTRIES` | A real Safe on Base Sepolia, test ETH, USDC from Circle's faucet |
| After deploy (backend) | `TOKEN_RPC_URL`, `TOKEN_ADDRESS`, `TOKEN_IDENTITY_REGISTRY`, `TOKEN_ID_FACTORY`, `TOKEN_SAFE_ADDRESS`, `TOKEN_USDC_ADDRESS`, `TOKEN_START_BLOCK`, then `TOKEN_PROGRAM_ENABLED=true` | A paid RPC is recommended |

## 5. Account connections, sign-in and job sources

| Provider | Variables | Unlocks |
|---|---|---|
| Google, Microsoft, Apple, GitHub sign-in | `GOOGLE_CLIENT_ID/SECRET`, `MICROSOFT_CLIENT_ID/SECRET`, `APPLE_CLIENT_ID`, `APPLE_TEAM_ID`, `APPLE_KEY_ID`, `APPLE_PRIVATE_KEY`, `GITHUB_CLIENT_ID/SECRET`, plus `PUBLIC_API_URL=https://autogig.com` | Social sign-in (buttons are hidden in production until set). Redirect URIs: `https://autogig.com/api/auth/oauth/{provider}/callback` |
| Nango | `NANGO_SECRET_KEY`, `NANGO_WEBHOOK_SIGNING_KEY`, `NANGO_INTEGRATIONS` | OAuth connections, connection-health events, disconnect. The disconnect call (`DELETE /connection/{id}`) needs a check against the live API |
| Microsoft Outlook (through Nango) | `microsoft-outlook` integration in Nango with `Mail.Read`, then `OUTLOOK_INBOX_READ_APPROVED=true` | Read-only inbox sync |
| Freelancer.com | `FREELANCER_OAUTH_TOKEN` (sandbox works with only this), `FREELANCER_API_APPROVED=true` for live | Search, order sync and bids placed through their API |
| Inbound email (Upwork alerts) | `INBOUND_EMAIL_DOMAIN`, `INBOUND_EMAIL_WEBHOOK_SECRET`, `INBOUND_EMAIL_PLATFORMS`, MX records | Alert emails turned into Radar leads |
| Job feeds needing keys | `ADZUNA_APP_ID/KEY`, `JOOBLE_API_KEY`, `REED_API_KEY`, `USAJOBS_API_KEY` + `USAJOBS_USER_AGENT`, `FINDWORK_API_TOKEN`, `WEB3_CAREER_TOKEN`, `THE_MUSE_API_KEY`, `REDDIT_ACCESS_TOKEN` | More Radar sources (each also needs its terms approved in `JOB_SOURCES_APPROVED`) |
| Composio, Activepieces (optional) | `COMPOSIO_API_KEY`, `ACTIVEPIECES_WEBHOOK_URL/SECRET` | Optional automation connectors |
| Browser worker (optional) | `WORKER_URL` | Real sends of approved bids where the platform allows it (never Upwork) |

## 6. Platform services

| Service | Variables | Unlocks |
|---|---|---|
| Email sender + verified domain. Use Resend: Render's free plan blocks SMTP ports 25, 465 and 587 | `RESEND_API_KEY`, `RESEND_FROM` | Password reset, verification codes, new sign-in alerts, reminders by email |
| AI drafting (Groq) | `GROQ_API_KEY` | AI proposal and reply drafts, Copilot (a template is used without it) |
| Error reporting | `SENTRY_DSN` | Error alerts |
| Encryption key (we generate it) | `TOKEN_ENCRYPTION_KEY` (Fernet) | Field-level encryption of claim, assistance and incident documents; stored OAuth tokens |
| MongoDB Atlas backup policy | Atlas project access | Verified backups and restore drills |
| Render deploy access | Dashboard or API key | Deploying this release (auto-deploy is off) |

Background jobs now run inside the API (`JOBS_RUNNER=true`, see `docs/background-jobs.md`), so a paid Render worker or
Redis is **not** needed. If a separate worker is ever added, set `JOBS_RUNNER=false` on the API.
