# Deployment record (2026-12-09/10)

| Item | Value |
|---|---|
| Frontend | https://autogig-pi.vercel.app, Vercel production built from `main` @ `c71adea` (merge of PR #9) |
| Backend | https://autopilot-api-ybq7.onrender.com, Render deploy `dep-dccr89brjlhs73a0te7g`, commit `3453ccb` (backend code = PR #9 head) |
| Previous (rollback) | Render `dep-dc3bm1dg1s2s73d1eds0` @ `d075a33`; Vercel `autogig-kh0n62a8b-mughaluziar.vercel.app` |
| Atlas backup | Taken by Fahim, reported complete by the owner. **Reference and timestamp not recorded: add them here.** Not independently verified (Atlas rejects this machine's IP). |

## Verified
- Backend tests 920 pass / 10 skip; production startup guard passes with the live env; `/health` database ok.
- `scripts/ops/staging-check.mjs` 12/12 (headers, CSP, proxy, CORS, anonymous 401, Origin refusal).
- Browser (Chromium, 1440 and 390 wide): `/`, `/login`, `/signup`, `/pricing` load, protected `/investor/pools` and `/dashboard/crypto-pools` redirect to login, no console errors, no horizontal overflow.
- Real money off: `PAYMENTS_CRYPTO_ENABLED`, `TOKEN_PROGRAM_ENABLED`, `TOKEN_MAINNET_ENABLED` = false; no Stripe; no `CIRCLE_*` set (pools simulated).

## Changes made on Render
- `RESEND_API_KEY` removed (the old `onboarding@resend.dev` sender is refused by the production guard). Value saved privately outside the repo. Signup now answers "email not sent".
- `REQUIRE_EDGE_PROOF` left `false`. Test: set true -> website requests got 403 (secrets differ) -> reverted within ~4 minutes.

## Update (edge proof)
Root cause of the 403s: Render's `EDGE_SHARED_SECRET` had a trailing newline; the website trims its copy. Vercel was synced to Render's value
(production + preview), Render's value trimmed, backend now trims too (`7b2c232`, test added). `REQUIRE_EDGE_PROOF=true` is LIVE:
website -> API works (401 anonymous), direct API calls -> 403, `staging-check --expect-edge-proof` 16/16. Render deploy `dep-dcd8ciu8bjmc73blr9r0`.

## Authenticated E2E (local stack, same code, edge proof enforced, fresh disposable DB per suite)
`scripts/qa/e2e.mjs` 316/316; `finance-workflows.mjs` 67/68 (one `ERR_NETWORK_CHANGED` network blip on this machine, not an app error);
crypto pools seed + `investor-journey.mjs` 20/20; `audit-crypto-pools.py` PASS (17 journal entries replay, all reconcile);
`audit-duplicate-transfers.py` 0 duplicates. Production-database equivalents wait for Atlas access (`docs/atlas-temporary-access.md`).

## Not done / open
- Edge secret: Vercel's `EDGE_SHARED_SECRET` differs from Render's. Fix: set Vercel (production + preview) to Render's value, redeploy Vercel, retest, then set `REQUIRE_EDGE_PROOF=true` and redeploy Render.
- Authenticated live E2E, pre-verified demo accounts, financial-integrity audits (`scripts/ops/audit-*.py`): need database access (Atlas IP allowlist) or an owner login.
- Email: needs a verified Resend domain (or SMTP) before new users can verify.
