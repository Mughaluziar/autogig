# Requirements gap report (client requirements vs. what is implemented)

Classes: **DONE** completed and tested · **UNTESTED** implemented, not tested · **SIM** simulated only · **PARTIAL** ·
**NONE** not implemented · **CRED** blocked by external credentials · **APPROVAL** blocked by provider/regulatory approval.
"Tested" means an automated test or browser check ran against it; a UI alone is never counted. Test evidence is in
`backend/tests/` (names given) and `scripts/qa/`; the latest run totals are in `docs/integration-verification.md`.
Sources: `docs/requirements-checklist.md`, `autogig-funding-requirements.md`, `finance-compliance.md`, `crypto-pools.md`,
`approval-requests.md`, and the owner's written rules. Original client chat messages are not in the repository, so rates
and scope below are taken from those documents, not from the chat.

## 1. Core freelancer platform
| Requirement | Class | Evidence / gap |
|---|---|---|
| Accounts, roles, sessions, tenant isolation | DONE | `test_role_matrix`, `test_route_auth_sweep`, `test_session_cookies` |
| Job Radar, saved searches, Upwork alert import, dedup | DONE (synthetic emails) / CRED | `test_upwork_*`; real alert samples + inbound mail provider needed |
| AI proposal generation | DONE with mock / CRED | Groq key needed; drafts are editable, AI-disclosed (`test_ai_disclosure`) |
| Upwork automation (auto-apply, login, scraping) | NONE **by owner rule** | Upwork has no permitted API; the server refuses it (422/403). Manual submission only |
| Gigs / freelancer pool: specs, blind bids, awards, milestones, earnings | DONE | `test_pool`; payouts are records, not transfers |
| Unified messaging (marketplace inbox + freelancer-agency threads) | DONE | `test_pool_messages`, inbox tests, e2e; real inbound mail CRED |
| Agent Fleet customization | PARTIAL | Opened to live agency accounts (commit 28c37fe, e2e); agents are configuration + simulated execution, no unattended marketplace actions (owner rule) |
| First-sale workflow | DONE as a demo path | `scripts/qa/demo-seed.mjs`, `docs/client-demo-recordings.md` video 1 |
| Notifications, integrations | PARTIAL / CRED | In-app notifications tested; email needs Resend + domain; Nango/Outlook optional |
| Calendar, some agency views | NONE | Shown "Coming soon" by prior owner decision |

## 2. Financial and banking
| Requirement | Class | Evidence / gap |
|---|---|---|
| Wallets, balances, transfers, limits, idempotency | SIM | `test_wallet_limits_history`, `test_payments`; one ledger, no real rail |
| Debit cards | SIM | `test_wallet_cards`; issuer webhook path exists, no issuer contract |
| Banking provider integration | APPROVAL / CRED | Provider adapter + signed webhooks, simulated provider only |
| Treasury management and reports | SIM | `test_treasury`; reconciles the simulated ledger |
| Stripe payments | PARTIAL / CRED | Adapter, signed webhook, readiness check (`test_stripe_readiness`); checkout returns 503 without keys; live charging needs separate approval |
| Transaction history | DONE (simulated data) | indexed ledger view, `test_wallet_limits_history` |
| KYC/identity, background and credit checks, bank/income verification | SIM / APPROVAL | Workflow, documents, audit tested; no licensed vendor connected |

## 3. Protection ("insurance")
| Requirement | Class | Evidence / gap |
|---|---|---|
| Tiers Basic 1-2%, Full 2.5-4%, High-risk 4-6% | SIM | `finance-compliance.md`, `test_protection_tiers`. Bands are configurable. **Not client-approved as final** |
| Proposed 3% standard fee | PARTIAL | `capital/policy.py` has a 3% advance fee (`fee_bps=300`) and a 4% (`protection_premium_bps=400`) default premium. Neither is an approved rate: needs written client sign-off |
| AI-assisted risk pricing | SIM | rules-based scoring (`capital/underwriting.py`); no live model decides money |
| Claims and settlement | SIM | claims, disputes, caps at fund balance, settlement guards tested. Labelled "not insurance"; real insurance needs a licensed underwriter (APPROVAL) |

## 4. Cash advances
| Requirement | Class | Evidence / gap |
|---|---|---|
| Advances against verified orders, eligibility, recommended amount, repayment capacity, default risk, repayment tracking, recovery | SIM | `test_advance_workflow`, `test_credit_*`; no real lending (APPROVAL: lending licence, partner) |

## 5. Crypto and investor pools
| Requirement | Class | Evidence / gap |
|---|---|---|
| USDC pools: deposits, withdrawal queue, share accounting, operator allocations, settlements, payouts | SIM | `crypto-pools` tests, browser walkthrough; simulated USDC ledger, no returns guaranteed |
| Projected scenarios, fees, liquidity, loss handling | SIM | pool terms and disclosures; scenarios are illustrative |
| Circle sandbox: wallets, USDC testnet transfer, confirmation, webhook, idempotency | UNTESTED against Circle; unit-tested with mocks | `backend/app/circle/`, `test_circle_sandbox.py`. **CRED:** needs `CIRCLE_API_KEY`, `CIRCLE_ENTITY_SECRET` (registered with Circle) and `CIRCLE_WALLET_SET_ID`; Circle webhook subscription |
| Confirmed testnet txs credited to pool balances | NONE (deliberate) | recorded as evidence only; see `docs/circle-sandbox.md` |
| Real-money deposits/withdrawals | APPROVAL | securities/custody/money-transmission review; disabled in code and config |

## 6. UI/UX
Buttons, forms, loading and error states: static QA 26 pass / 3 warn / 0 fail; browser journeys in `scripts/qa/`. Mobile
and desktop responsiveness: checked in the investor/finance browser scripts; iPhone Safari itself is **UNTESTED**
(Chromium emulation only). Zubaid's UI overhaul is tracked separately and not included.

## 7. Demonstrations
First sale, unified messaging and Agent Fleet: instructions in `docs/client-demo-recordings.md` (local stack, synthetic
accounts). Production is not seeded with demo accounts.

## 8. Blocking items
| Item | Owner | Blocks deployment? |
|---|---|---|
| Render deploy access (autoDeploy is off; no API key/dashboard access here) | Uzair/Mughal | **Yes** (backend cannot be redeployed from here) |
| Circle key + entity secret + wallet set + webhook | Client / Uzair | No (simulated pools deploy without it) |
| Insurance/fee rates sign-off | Client | No (labelled proposed) |
| Legal review, licences, KYC/bank/card vendors | Client + counsel | No (everything simulated) |
| Resend, Groq, inbound mail, Sentry, Atlas backup policy | Client / Uzair | No |
