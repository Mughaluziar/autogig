# Production release 2026-12-15 (redesign + email-ready backend)

Approved by the owner in chat. **Database backup: completed and confirmed by the owner; not independently verified**
(no access to the backup system from here).

Contents: `design/mission-control` merged fast-forward into `main` (email templates/voluntary verification,
account-replacement fix, signup and pool limits, two-sided award rule, website redesign, Plus $9.99 / Pro $19.99,
contract-aware project credit). `EMAIL_VERIFICATION_REQUIRED` stays `false`; `RESEND_API_KEY` is not set yet.
Real-money features stay off; Render auto-deploy stays off. Rollback: Render redeploy of d2274f3 (previous live),
Vercel "promote" of the previous deployment.

Results are appended below.

## Result
* Backend: Render manual deploy of cfe44f2 succeeded (2m01s); `EMAIL_VERIFICATION_REQUIRED` still `false`, no
  `RESEND_API_KEY`. Website: Vercel production from `main` (3e0d185 adds .99 prices on the public pricing page).
* Production checks on https://autogig.com: freelancer 18/18, investor 17/17, agency 17/18 (the one failure was a
  page-load timeout while this workstation's network flapped, `ERR_NETWORK_CHANGED`; agency pages re-checked
  separately: dashboard, Money, Plan, Onboarding, Checkout all load, no overflow). Server prices: Plus 9.99,
  Pro 19.99 (bid pack 9.90); the public pricing page, Billing, Plan and Checkout show the same.
* Credit against an unknown/foreign contract is refused (403 for an unverified account). The positive contract-credit
  path needs verified email on both sides and an approved identity, which cannot be done on production yet; it is
  covered by `backend/tests/test_credit_contract.py` and CI.
* Render logs: no tracebacks in the hour after deploy. Startup warning "REQUIRE_EDGE_PROOF is off" is pre-existing.
* QA accounts created today are scheduled for deletion (auto-deleted 2026-12-29). Real money stays off.
