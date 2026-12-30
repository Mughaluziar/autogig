# Data lifecycle: what is exported, deleted, anonymized and retained

Draft for the operator and a lawyer. It describes what the code does today (`backend/app/datarights.py`); it is **not**
legal advice and does not claim compliance with any law. The retention period below is a **placeholder** until a lawyer
sets it (`FINANCIAL_RETENTION_YEARS`, default 7).

## How it works
* **Export** (`POST /api/me/export`, page *Your data*): a JSON download of the signed-in user's own records. Needs the
  current password (or, for accounts without a password, a sign-in from the last 10 minutes). Limited to 3 per hour.
  Personal API keys cannot call it. Each export is logged as a count per collection, never the content.
* **Deletion** (`POST /api/me/deletion`, page *Your data*): needs the password (or a fresh sign-in) **and** the exact phrase
  `DELETE MY ACCOUNT`. It first shows a preview of exactly what will happen. It is then **scheduled** for
  `DELETION_GRACE_DAYS` (default 14) later: every session is signed out, API keys stop working, and until then the account can
  only sign in to cancel (or export). `DELETE /api/me/deletion` cancels. After the grace period the owner (or a scheduler)
  runs `POST /api/admin/deletions/run`, which executes each due request. Execution is repeatable: it can be re-run after a
  crash and the account row is removed last.
* **Refused** (409, with reasons) for: platform owners; an agency with other team members; any active contract (as agency or
  freelancer); open simulated advances, cover, investments, listings or financing applications. These protect other people.
* **Tombstone**: the account is replaced by `{id, deletedAt}` so ids are never reused. The same email can sign up again as a
  new account; old tokens never match it.
* **Pseudonym**: where a row is kept, the deleted person's name fields become `Deleted user <8 hex>` (a keyed hash of the
  id, not reversible without the server secret). Only the deleted person's own name fields are changed, never the
  counterparty's.
* **Retention**: rows kept in "name removed" form get `retain_until` (now + retention years). `purge_expired_retained()`
  removes them after that date (run it with the deletion job).
* **Audit**: `data_requests` records type, status, times and counts only; `terms_acceptances` records ids, versions, time and
  method only.

## Shared records, teams and account changes (reviewed 2026-11-15)
* **Tenant isolation:** every collection is read through one owner rule per collection (`DATA_MAP`). A team **member's** export has
  only the member's rows; a team **owner's** export lists the roster they already manage (member names and emails), never the members'
  own workspaces, settings or messages (`test_datarights_edge.py`). Deleting a member removes only their membership; deleting a
  bystander leaves other teams untouched; invitations addressed to a deleted address are removed.
* **Ledger entries** that involve several users (simulated Capital/Banking) are exported to each user named in them; the entry lists the
  other party only as an opaque account id.
* **Email change:** the account document is keyed by email, so a confirmed change moves it to the new key (new copy first, then the old
  one is deleted), signs every other session out (`session_version`), clears pending reset tokens, and updates the copies of the address
  on API keys, team memberships and social-sign-in links. Pending change codes (`email_change`) are never exported. Names already copied
  into shared records (a signed contract) keep the name they had; a later deletion replaces whichever name the record holds.
* **Terms:** `terms_accepted` on the account and the append-only `terms_acceptances` rows are kept as proof; the API refuses everything
  but account, export and deletion calls until the current versions are accepted.
* **Replay protection** (`edge_nonces`) holds no personal data and expires in minutes. **Rate limits** (`rate_limits`) are keyed by the
  caller's full network address (the counter id is `g:<address>:<minute>` or `a:<key>`), which is personal data: they are not linked to an
  account, so they are not exported or deleted per account, and MongoDB removes each one about two minutes after its window
  (its `expire_at`; the expiry job runs about once a minute). They are never shown in the app, the sessions list or the diagnostics.

## Collection by collection
Generated from `DATA_MAP`; `tests/test_data_map_complete.py` fails if a collection the app writes is missing from it.

| Collection | In the export | On deletion | Why |
|---|---|---|---|
| `users` | yes | **Deleted** | The account. Replaced by a tombstone (id and deletion time only) so the id is never reused; the email can sign up again. |
| `deleted_accounts` | no | Kept as is | Tombstones: id and deletion date only. |
| `oauth_identities` | yes | **Deleted** | Links a Google/GitHub/... login to the account. |
| `user_sessions` | yes | **Deleted** | Where the account is signed in: device label, shortened network address and times of each session (never the session token). |
| `user_known_devices` | no | **Deleted** | Keyed hashes of device labels and shortened network addresses seen at sign-in, to flag a new device. Nothing readable. |
| `refresh_families` | no | **Deleted** | Native app sign-ins that can be renewed: device label, shortened network address, sign-in method, times, and the session version. Never a token. Removed by MongoDB after the sign-in ends (90 days at most). |
| `refresh_tokens` | no | **Deleted** | Keyed hashes of refresh tokens and when each was used; the token itself is never stored. Removed by MongoDB after the sign-in ends. |
| `pay_link_reminders` | yes | **Deleted** | Which due-soon and overdue reminders were sent per pay-link milestone, so each goes once. |
| `api_keys` | yes | **Deleted** | Personal API keys (the export lists names and prefixes, never the key). |
| `workspaces` | yes | **Deleted** | Dashboard state: accounts, gigs, radar, growth. |
| `settings` | yes | **Deleted** | Preferences. |
| `notifications` | yes | **Deleted** | In-app notifications. |
| `activity` | yes | **Deleted** | The user's own activity feed. |
| `automation_jobs` | yes | **Deleted** | Automation queue. |
| `campaigns` | yes | **Deleted** | Outreach campaigns. |
| `bids` | yes | **Deleted** | The user's own saved bids/drafts. |
| `messages` | yes | **Deleted** | Forwarded alert emails and conversation messages (may name third parties). |
| `proposals` | yes | **Deleted** | Drafted proposals. |
| `radar_bids` | yes | **Deleted** | Job Radar and Gigs pipeline: the listings the user tracks, their bids and proposals, and how each was sent. |
| `marketplace_accounts` | yes | **Deleted** | Marketplace profiles the user added (platform and username) and how each was verified (masked address, dates). |
| `account_proofs` | yes | **Deleted** | Keyed fingerprints of the evidence that verified the user's marketplace profiles, so one proof can't verify two accounts. |
| `fleet_states` | yes | **Deleted** | Agent Fleet: the user's agents, guardrails, chat with the copilot and listings found for drafting. |
| `fleet_runs` | yes | **Deleted** | Agent Fleet run history: what each agent did and when. |
| `fleet_approvals` | yes | **Deleted** | Agent Fleet drafts waiting for the user, and the ones they approved or rejected (client messages may name third parties). |
| `upwork_leads` | yes | **Deleted** | Leads parsed from forwarded Upwork alert emails. |
| `orders` | yes | **Deleted** | Marketplace orders the user tracks (client names are third-party data). |
| `order_accounts` | yes | **Deleted** | Connected marketplace accounts (inbound-address hash is not exported). |
| `order_events` | yes | **Deleted** | Order timeline. |
| `assistant_usage` | no | **Deleted** | AutoBot usage counters (no chat text is stored); expire within two days. |
| `bid_daily_limits` | no | **Deleted** | Daily bid counters. |
| `capital_daily_limits` | no | **Deleted** | Daily transfer-limit counters. |
| `wallet_activity` | no | **Deleted** | Transaction-history view derived from the ledger (rebuilt from it; the ledger itself is kept). |
| `wallet_activity_cursors` | no | **Deleted** | Where the user's transaction-history view is up to. |
| `waitlist` | yes | **Deleted** | Early-access signups for this email. |
| `beta_testers` | yes | **Deleted** | Beta signup for this email. |
| `login_failures` | no | **Deleted** | Failed-login counters for this email. |
| `team_members` | yes | **Deleted** | Membership rows (the user's own, and for a team owner the roster they already manage). |
| `team_invites` | yes | Your team's and addressed-to-you invitations deleted; invitations you sent elsewhere: kept, name removed | Invitations sent by or to the user. Rows for the user's own team or email are deleted; invitations the user sent on someone else's team keep their pseudonym. |
| `pool_specs` | yes | **Kept, name removed** | Job specs an agency posted: other people bid on them, so the record stays (closed) with the owner shown as a pseudonym. |
| `pool_bids` | yes | Awarded bids: kept, name removed; others deleted | Bids. Awarded bids are part of a contract and are kept; all others are deleted. |
| `pool_contracts` | yes | **Kept, name removed** | Contracts and milestones are retained for the counterparty and for financial records. |
| `pool_earnings` | yes | **Kept, name removed** | Recorded payouts (financial record). |
| `pool_threads` | yes | **Kept, name and last-message preview removed** | Conversations between a freelancer and an agency, one per spec: the other person keeps the conversation. |
| `pool_messages` | yes | Messages you wrote: **kept, text removed**; the other person's messages: kept as is | Messages in those conversations. The export holds both sides of your own conversations, as you see them in the app. |
| `billing` | yes | Kept as is | Plan, credits, purchase history (financial record, no personal text). |
| `subscriptions` | yes | Kept as is | Stripe subscription state (off until Stripe is configured). |
| `pay_links` | yes | **Kept, name removed** | Invoice pay links (financial record). |
| `capital_journal` | yes | Kept as is | Append-only simulated ledger; never rewritten. It holds ids and amounts, no names. |
| `capital_head` | no | Not personal data | Ledger head pointer (balances per account id). |
| `capital_profiles` | yes | **Deleted** | KYC profile (simulated verification). |
| `capital_advances` | yes | **Kept, name removed** | Simulated advances (ledger consistency). |
| `capital_coverages` | yes | **Kept, name removed** | Simulated cover. |
| `capital_claims` | yes | **Kept, name removed** | Simulated claims. |
| `capital_cover_offers` | yes | **Kept, name removed** | Simulated cover offers. |
| `token_wallets` | yes | **Deleted** | Linked wallet address (token program is off by default). |
| `token_subscriptions` | yes | **Kept, name removed** | Token subscriptions. |
| `token_proposals` | yes | Kept as is | Governance proposals. |
| `token_alerts` | no | Not personal data | System alerts. |
| `token_state` | no | Not personal data | Protocol state and short-lived challenges. |
| `market_listings` | yes | **Kept, name removed** | Simulated marketplace listings that investors reference. |
| `market_investments` | yes | **Kept, name removed** | Simulated investments. |
| `market_agreements` | yes | **Kept, name removed** | Simulated agreements. |
| `market_distributions` | yes | **Kept, name removed** | Simulated distributions. |
| `bank_accounts` | yes | **Deleted** | Simulated bank account details. |
| `bank_transfers` | yes | **Kept, name removed** | Simulated transfers (ledger consistency). A transfer between two members appears in both members' records; when one deletes their account, their label in the other member's copy is replaced and transfer notes are removed. |
| `crypto_addresses` | yes | **Deleted** | The user's own linked wallet addresses on Base (public addresses and when ownership was proven; no keys or signatures). |
| `debit_cards` | yes | **Kept, name removed** | Simulated virtual debit cards: last four digits, expiry and limits only (no card number exists). Accounts with a live (active or frozen) card must cancel it before deletion. |
| `card_transactions` | yes | **Kept, name removed** | Simulated card purchases and refunds (ledger consistency); the merchant text is removed. |
| `financing_applications` | yes | **Kept, name removed** | Simulated financing applications. |
| `credit_contributions` | yes | **Kept, name removed** | Simulated contributions to the AutoGig demo credit pool (ledger consistency). |
| `credit_withdrawals` | yes | **Kept, name removed** | Requests to withdraw simulated credit-pool contributions (ledger consistency); notes are removed. A waiting request blocks deletion until it is paid, declined or cancelled. |
| `crypto_pools` | no | Not applicable | Each simulated crypto pool's open/paused state. No personal data. |
| `job_runs` | no | Not applicable | Background job lease and last-run status, one record per job name (`app/scheduler.py`). No personal data. |
| `crypto_pool_positions` | yes | **Deleted** | The user's payout preference and when they accepted each pool's risk disclosure. Holding shares in a pool blocks deletion until they are withdrawn. |
| `crypto_pool_deposits` | yes | **Kept, wallet removed** | Simulated pool deposits (ledger consistency); the linked wallet is removed. A deposit still confirming blocks deletion. |
| `crypto_pool_withdrawals` | yes | **Kept, wallet removed** | Simulated pool withdrawals (ledger consistency); the linked wallet and the reviewer's note are removed. An open withdrawal blocks deletion. |
| `crypto_pool_payouts` | no | **Kept** | Payout records: per-holder ids and amounts, no names; financial records like the ledger they mirror. |
| `crypto_pool_allocations` | no | Not applicable | Operator records of pool capital deployed and returned; no investor data. |
| `verification_checks` | yes | Kept | Identity/credit/bank verification results (statuses and reasons, no documents). Kept as compliance evidence until the retention period is decided by counsel. |
| `verification_consents` | yes | Kept | Records of the disclosure each person consented to before a check. Kept as proof of consent. |
| `compliance_flags` | yes | Kept | Risk flags raised on the person's activity. Kept as compliance records. |
| `protection_disputes` | yes | Kept | Protection-fund claim disputes. Kept with the ledger entries they relate to. |
| `provider_operations` | yes | Kept | Simulated provider operations (transfers, payouts) tied to a person; kept with the ledger. |
| `protection_profiles` | yes | Deleted | Coverage profile used to match insurance (country, region, occupation, age band, work setting, dependents count). |
| `protection_consents` | yes | Kept | Which disclosure version was accepted and when, with a hashed network address; proof of consent. |
| `protection_partners` | no | Not applicable | Partner settings; no personal data. |
| `protection_partner_calls` | no | Kept | Log of partner calls (operation, outcome, latency, payload hash); kept with the records they created. |
| `protection_settings` | no | Not applicable | Program settings such as the assistance budget. |
| `protection_products` | no | Not applicable | Insurance product catalogue managed by benefits operations. |
| `protection_partner_statements` | no | Not applicable | Imported partner statements and their match results; references and amounts only. |
| `protection_alerts` | yes | Deleted | Income-gap and identity alerts shown to the person. |
| `protection_scores` | yes | Deleted | Monthly Safety Score snapshots. |
| `insurance_quotes` | yes | Deleted | Insurance quotes the person requested. |
| `insurance_enrollments` | yes | Kept | Insurance applications and policies with partner references; insurance records. |
| `insurance_premiums` | yes | Kept | Premiums collected, reported or sponsored; kept with the fund ledger. |
| `insurance_claims` | yes | Kept | Claims sent to partners and their outcomes; insurance records. |
| `insurer_providers` | yes | Kept | Insurance partner company profile and review decisions; onboarding and audit records. |
| `insurer_documents` | no | Kept | Provider licence and verification documents (metadata only; file contents are never exported). |
| `insurer_products` | no | Kept | Products an insurance partner submitted; no customer data. |
| `insurer_applications` | yes | Kept | Applications and expressions of interest the person sent to a partner (simulated); answers are not exported. |
| `insurer_messages` | yes | Deleted | Messages in the person's application thread with a provider. |
| `insurer_views` | no | Deleted | Daily product view marks used for provider view counts. |
| `insurer_entitlements` | no | None | Per-plan insurance entitlements staff configure; no personal data. |
| `insurance_documents` | yes | Kept | Policy document metadata from partners. |
| `insurance_commissions` | no | Kept | Commissions per policy period; ids and amounts only. |
| `sponsored_programs` | no | Not applicable | Platform-sponsored coverage programs; no personal data. |
| `assistance_applications` | yes | Deleted, or kept without the description once paid | Emergency assistance requests; paid grants are financial records. |
| `assistance_documents` | no (contents never exported) | Deleted | Supporting documents for an assistance request. |
| `savings_accounts` | yes | Anonymised | Bank-partner savings link and rules; the partner reference is removed. |
| `savings_transfers` | yes | Kept | Savings transfers the bank partner confirmed; kept with the memorandum ledger. |
| `legal_requests` | yes | Anonymised | Legal network referrals; the person's description is removed. |
| `cyber_incidents` | yes | Deleted | Security incidents reported and their recovery checklist. |
| `identity_monitoring` | yes | Deleted | Identity monitoring enrollment. |
| `retirement_links` | yes | Deleted | Links to retirement provider accounts. |
| `funding_assessments` | yes | Kept | Safety Net advance assessments behind a funding decision. |
| `liquidity_facilities` | no | Not applicable | Liquidity facility limits and status. |
| `liquidity_allocations` | no | Not applicable | Capital drawn from and returned to a crypto pool. |
| `protection_journal` | yes | Kept | Hash-chained protection fund ledger; ids and amounts only. |
| `protection_head` | no | Not applicable | The protection ledger's cached balances. |
| `compliance_approvals` | yes | Kept | Dual-control approval requests about a person's money; kept as compliance records. |
| `compliance_audit` | no | Kept | Hash-chained staff audit log; entries cannot be edited or deleted without breaking the chain. They hold ids, not profile data. |
| `finance_config_versions` | no | Not applicable | Versioned finance settings; no investor data. |
| `provider_events` | no | Not applicable | Provider webhook ids and results; no personal data. |
| `circle_events` | no | Not applicable | Circle sandbox notification ids; no personal data. |
| `circle_transactions` | no | Not applicable | Confirmed, failed, denied and cancelled Circle sandbox testnet transactions; public chain data. |
| `circle_transfers` | yes | Kept | Testnet USDC transfers started through the Circle sandbox (wallet id, public destination address, amount, state); operational evidence, no balance depends on them. |
| `circle_wallets` | yes | Kept | The person's Circle sandbox wallet id and public testnet deposit address, kept so the address is never reissued to someone else. |
| `stripe_connect_accounts` | yes | Kept | The person's Stripe Connect payout account id and Stripe's capability flags (no bank details, which Stripe holds); kept to reconcile payouts already sent. |
| `credit_applications` | yes | **Kept, name removed** | Simulated project-credit applications; the title, description and applicant contact fields are replaced. |
| `credit_agreements` | yes | **Kept, name removed** | Simulated credit agreements and their repayment schedule (ledger consistency). |
| `credit_documents` | yes (metadata only; file contents are never exported) | **Deleted** | Private supporting documents uploaded with a credit application (PDF/PNG/JPEG, 3 per application, 2 MB each). Purged after decision + `VERIFICATION_RETENTION_YEARS` (verification/retention.py). |
| `credit_limits` | yes | **Deleted** | The member's computed project-credit limit, its factors (verification level, credit band, repayment history) and what triggered the last recomputation. |

Credit document bytes are stored in MongoDB, limited by size/type and applicant/owner access. Downloads are forced attachments
with no-store, sandbox, same-origin resource policy, and no-index headers. The demo UI warns users not to upload real identity
or bank documents. There is no malware scanner or application-level document encryption; do not collect real sensitive files
until the client has chosen storage, scanning, encryption, retention, and incident-response policies.
| `credit_audit` | yes | **Kept** | Append-only audit trail of credit actions: ids and amounts only, no personal text. |
| `terms_acceptances` | yes | Kept as is | Proof of which Terms/Privacy version was accepted and when (no personal content). |
| `data_requests` | yes | Kept as is | Audit trail of export/deletion requests (counts, no content). |
| `rate_limits` | no | Not linked to an account; removed by expiry | Request counters keyed by the caller's **full network address** (personal data), not by user, so they can't be exported or deleted per account. Each document has an `expire_at` about two minutes after its one-minute window (MongoDB removes it within about a minute after that). Never shown in the app or any diagnostic. |
| `edge_nonces` | no | Not personal data | Single-use request identifiers of the website proxy (replay protection); expire in about two minutes. No personal data. |
| `revoked_sessions` | no | Not personal data | Revoked session ids; expire on their own. |
| `stripe_events` | no | Not personal data | Stripe webhook event log: Stripe event and object ids, event type, what the webhook did with it and when. No names, emails, amounts or user ids; expires after 90 days. |
| `payments_sync_state` | no | Not personal data | Cursor of the missed Stripe event replay (a timestamp and counts). |
| `oauth_states` | no | Not personal data | Single-use sign-in state; expires on its own. |
| `oauth_handoffs` | no | Not personal data | Single-use sign-in handoff; expires on its own. |
| `oauth_signup_proofs` | no | Hashed email binding and signup proof | Single use and automatic expiry after 15 minutes. |
| `app_state` | no | Not personal data | Legacy single shared document; retained until an explicit migration. |
| `app_state_backup` | no | Not personal data | Archive of the legacy shared document: mixed data of every user from before per-user storage. The owner must review and drop it (docs/data-lifecycle.md). |

## Not covered by the app (operator tasks)
* **Backups**: the database host's backups keep deleted data until they expire (Atlas snapshot retention, see
  `docs/backup-and-monitoring.md`). A restore from backup must be followed by re-running pending deletions.
* **Logs**: request logs hold ids, paths and status codes, not bodies; their retention is set at Render/Vercel/Sentry.
* **`app_state_backup`**: if the legacy shared document was ever archived there, it mixes all users' data from before per-user
  storage. The owner must review it and drop it; it is not touched by account deletion.
* **Third-party processors** (AI provider prompts, email provider, Stripe): data already sent to them is governed by their own
  retention; deletion in Autopilot does not call them. A lawyer should decide whether that needs a processor request flow.
* **Free-text in kept rows**: contract titles, milestone text and bid notes shared with a counterparty are kept as written
  (they are the counterparty's record too). Only name and email-type fields are replaced.

## Open questions for the lawyer (also in `docs/legal-review-questions.md`)
Retention period and legal basis for financial and contract records; whether keeping shared business text is acceptable;
whether the 14-day grace period is acceptable; whether to log IP or user agent with Terms acceptance; whether a processor
deletion flow is needed; response-time promises in the Privacy Policy.

## Verification status (2026-11-16)
Export, deletion (grace period, blockers, tombstone, pseudonym), retention purge, Terms recording and the data-map completeness check pass in the backend suite on real MongoDB (624 passed) and in the Chromium run (`datarights` group). Not verified: processor-side deletion (email/AI/Sentry providers), Atlas backup expiry of deleted data, and the 7-year/14-day placeholders, which need a lawyer.
