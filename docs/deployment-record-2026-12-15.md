# Production release 2026-12-15 (redesign + email-ready backend)

Approved by the owner in chat. **Database backup: completed and confirmed by the owner; not independently verified**
(no access to the backup system from here).

Contents: `design/mission-control` merged fast-forward into `main` (email templates/voluntary verification,
account-replacement fix, signup and pool limits, two-sided award rule, website redesign, Plus $9.99 / Pro $19.99,
contract-aware project credit). `EMAIL_VERIFICATION_REQUIRED` stays `false`; `RESEND_API_KEY` is not set yet.
Real-money features stay off; Render auto-deploy stays off. Rollback: Render redeploy of d2274f3 (previous live),
Vercel "promote" of the previous deployment.

Results are appended below.
