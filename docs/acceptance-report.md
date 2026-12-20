# Acceptance report (2026-12-20)

Release under review: PR #18 (`integrate/pr16-pr17`). **Not merged, not deployed.**

**What "verified" means here:** passed on this repository's automated suites against a disposable local stack. Nothing in this
release has been exercised in production, on Atlas, or against any real provider except where a row says so.

Categories: **Verified** · **Awaiting activation** (built; needs a credential, account or subscription) · **Simulated** (works,
moves no money, involves no third party) · **Incomplete** · **Awaiting approval** (client or counsel decision).

## Interface
| Requirement | Category | Evidence or what is left |
|---|---|---|
| Mission Control design | Verified | Built from the client's one screenshot on file; browser checks |
| Same layout and core actions for agency and freelancer | Verified | Freelancer now has its own notifications page; browser role checks |
| Run Automation as the dashboard action | Verified | Now reports why a run did not start |
| Open Specs in Contracts, bids in the Radars | Verified | Contract tabs now follow in-page links and Back |
| Agent Fleet and both Radars prominent | Verified | Radars no longer fetch the same bids three times per refresh |
| Money and Earnings design | **Awaiting approval** | No client screenshot of either page was found; this is not a claimed match |
| Banking inside the financial workflow | Simulated | Both roles |
| Insurance Marketplace | Simulated | Production keeps the Protection Center off: members get a read-only plan list |
| Verification, income verification, project credit in workflows | Simulated | Simulated checks; entry points say so and hide when the module is closed to the account |
| Profile, security, data export and deletion, connected accounts | Verified | |
| Billing, plans, checkout | Awaiting activation | Stripe test keys; live keys are refused by this release |
| Landing page; no public investor signup or navigation | Verified | |
| AutoBot and messages popup | Awaiting activation | Popup verified. AI replies are off in production (no provider selected) |
| Fewer repeated boxes | **Awaiting approval** | Main lists flattened; the client should name any remaining screen |
| Desktop, tablet, mobile, light, dark | Verified | 304 page renders with no sideways scroll; layout fixes after that were checked on the changed pages |
| Agency "Calendar", "Clients" and other demo-only views | Incomplete | Shown as "Coming soon" by an earlier decision; needs the client to confirm they stay out |
| "Contracts" highlighted in the agency sidebar | Incomplete | Opens the right tab; "Freelancer Pool" is the item highlighted (cosmetic) |

## Core product and security
| Requirement | Category | Evidence or what is left |
|---|---|---|
| Accounts, roles, sessions, CSRF, lockout, tenant isolation | Verified | Route sweep, role matrix, browser auth checks. Logout now completes even if the tab closes |
| Freelancer pool: specs, blind bids, awards, milestones, earnings, payout records | Verified | Payouts are records, not transfers |
| Terms and Privacy acceptance, data rights, retention | Verified | Legal text and retention periods are drafts: **Awaiting approval** |
| Teams, invitations, API keys, AI disclosure | Verified | |
| Backup and restore scripts | Verified | `backup-and-verify.sh` rehearsed on disposable data. **No production backup exists yet** |
| Production database backup and restore test | **Incomplete** | Needs `MONGODB_URI` from Render |
| Atlas scheduled backups and point-in-time recovery | Awaiting activation | Atlas tier and owner access |

## Backend requirements (PR #17)
| Requirement | Category | Evidence or what is left |
|---|---|---|
| Background jobs in the API | Verified | Production holds `capital_jobs`, `order_sync` and `radar_scan` until switched on (below) |
| Radars, saved searches, connection health | Verified | Nango delete-connection not checked against the live API |
| Stripe Connect, plan switching, event replay | Awaiting activation | Mocked only. Connect payouts are blocked in production by this release |
| Stripe Identity verification | Awaiting activation | Mocked only; blocked in production by this release |
| Circle sandbox, signed wallet linking | Awaiting activation | Mocked only |
| Wallet, card, bank transfers, credit limits, statements | Simulated | Recovery, refund and repayment faults found in review are fixed with tests |
| Insurance operations, staff consoles, reconciliation, encryption | Simulated | Insurer contracts and adapters for anything real |
| Members download their own claim files | Incomplete | Protection Center is off in production |
| Pay-link reminders by email | Incomplete | In-app only |
| Verification required to invest or raise | Incomplete | Not enforced on the server; investor signup is closed |

## Integrations
| Requirement | Category | What is needed |
|---|---|---|
| AI drafting (Groq) | Verified in production 2026-12-19 | Human review of wording |
| AutoBot AI (OpenAI, Gemini or Groq) | Awaiting activation | `ASSISTANT_PROVIDER` on Render; see `autobot-assistant.md` |
| Email delivery, verification and password reset | Awaiting activation | Resend key, sender, DNS (below) |
| Google, Apple, Microsoft, GitHub sign-in | Awaiting activation | Developer apps |
| Inbound job-alert email | Awaiting activation | Inbound provider and MX; it must send a bearer token, so a relay may be needed |
| Payments, banking, card, insurance, lending with real money | Awaiting activation and approval | Contracts, counsel, and adapters that do not exist yet |
| Reliable background processing | Awaiting activation | Paid Render instance (free sleeps after 15 idle minutes) |
| Unattended marketplace submission, autonomous client chat, real escrow | Incomplete | Not built on purpose: conflicts with marketplace terms and the no-real-money rule |
| Android and iOS apps | Incomplete | No app source here. The API gives bearer tokens (60 minutes), with no refresh token, push or native social sign-in |

## Open legal gap found in this review
Privacy Policy section 2 says drafting sends job text and saved profile details to the AI provider. The code also sends Groq
client messages (with sender and subject), Fleet Copilot text and funding-assessment figures. **Awaiting approval:** correct the
policy text (and bump its version) or stop sending them.

## Findings left open (low)
Outbox payout marked failed after repeated timeouts may still have executed (fix before enabling Connect); Stripe event replay
can skip events past ten pages; a second credit-pack purchase within ten minutes reuses the first session; AutoBot redacts plain
dates as numbers and counts a question even when the provider fails.

## Activation
| Item | Set on Render | Also |
|---|---|---|
| AutoBot | `ASSISTANT_PROVIDER=openai` + `OPENAI_API_KEY`, or `=groq` | Groq needs the Privacy Policy change first |
| Email | `RESEND_API_KEY` + `RESEND_FROM="AutoGig <no-reply@autogig.com>"` together | Verify the domain in Resend; add its records at GoDaddy. Then `EMAIL_VERIFICATION_REQUIRED=true` |
| Sign-in | `PUBLIC_API_URL=https://autogig.com` and each provider's client id and secret | Redirect URI `https://autogig.com/api/auth/oauth/<provider>/callback` |
| Stripe (test) | `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_CONNECT_WEBHOOK_SECRET` | Webhooks and events: `provider-access-needed.md` |
| Jobs | `JOBS_DISABLED=""` runs all; unset holds three | Count what is due on a restored copy first |
| Reliability | Paid instance; `SENTRY_DSN` | External `/health` monitor |

## Release steps (only after your approval and a usable backup)
1. `bash scripts/backup/backup-and-verify.sh` with the Render `MONGODB_URI`. Stop unless it prints `USABLE BACKUP`.
2. On Render: check `JOBS_DISABLED` is absent and note whether `TOKEN_ENCRYPTION_KEY` is set.
3. Merge PR #18 (Vercel deploys the frontend), then deploy the backend on Render straight away (manual).
4. Check `/health`, sign-in, both dashboards, Banking, Insurance and `GET /api/system/jobs` with one synthetic account; schedule
   its deletion.

**Rollback:** promote the previous Vercel deployment and roll back the Render deploy. No schema migration runs; new collections
and indexes are additive. Before rolling back, make sure no bank transfer is `processing`. Old code cannot read documents
encrypted with `TOKEN_ENCRYPTION_KEY`, will not debit wallet-funded credit, and will not export or delete the new collections.
Job effects (defaults, expiries, notifications) are undone only by restoring the backup into a new database.

## Test evidence
| Check | Result |
|---|---|
| Browser suite on a production build, disposable stack | 340 of 340 |
| Backend suite, memory store | 1386 passed, 10 skipped; later banking changes rechecked with 56 passing tests |
| Backend suite with MongoDB, frontend build, Vercel preview | GitHub CI on PR #18: see the checks on the final commit |
| Type check, lint, deploy guards | pass |
| Static QA | 26 pass, 3 warnings, 0 fail |
| `npm audit` (production), `pip-audit` | no known vulnerabilities |
| Production | not tested for this release |

Earlier intermittent browser failures came from checks that paused a fixed time on a busy machine; every pause now also waits
for the page's requests. One clean run is evidence, not proof that no timing failure remains.

## Presentation release addendum (2026-12-21)
- Landing page redesigned from the client's reference; public, sign-in and dashboard pages share one dark violet theme (`docs/landing-page.md`).
- Text sent to the AI provider now has names, emails, phone numbers, links and addresses removed; privacy policy rewritten per feature; privacy version `draft-2026-12-20` (every member must re-accept after deploy). Redaction is best effort. AutoBot stays off until the owner resolves the privacy and data-handling terms.
- Completed: claim-file download (owner only), payment-due reminders and email (only while the reminder job runs and the owner's address is verified), verification checks on invest and raise actions, retired demo pages now open the real page that replaces them.
- Plan feature lists trimmed to what exists. Simulated banking, insurance and capital pages remain labelled.
- Evidence on the final working tree: backend 1398 passed, 10 skipped; browser suite 340/340; typecheck, lint, QA checks and deploy guards clean; `npm audit --omit=dev` found 0 vulnerabilities. Signed-in agency and freelancer pages (32) and public pages (20) were screenshotted at six widths and reviewed; no overflow or console errors.
- 24/7 automation stays on hold; investor registration stays closed.
