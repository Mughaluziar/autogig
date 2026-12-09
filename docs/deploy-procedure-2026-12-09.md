# Deploy and rollback procedure (2026-12-09)

Service `autopilot-api` = `srv-dbuvhv6k1f9s73aqq6ng`, `autoDeploy: false`. Live now: deploy `dep-dc3bm1dg1s2s73d1eds0` (commit `d075a33`).
All commands read `RENDER_API_KEY` from the environment; never paste keys into commands, files or chat.

## Findings before deploy
- **Why earlier deploys were `update_failed`:** the startup guard (`Settings.production_problems`) refuses to boot. With the current Render
  env the only problem is `RESEND_FROM=onboarding@resend.dev` (Resend's test sender, rejected in production). Everything else passes.
  Fix: set `RESEND_FROM` to an address on a domain verified in Resend (e.g. `AutoGig <noreply@yourdomain>`). Needs the owner: the API key is
  send-only, so the domain list cannot be read from here.
- **Circle:** no `CIRCLE_*` variables exist on Render, so Circle is off. Crypto pools run on the simulated ledger and are labelled simulated.
  Do not add a non-`TEST_API_KEY:` key: production refuses to start with it.
- **Real money:** `PAYMENTS_CRYPTO_ENABLED=false`, `TOKEN_PROGRAM_ENABLED=false`, `TOKEN_MAINNET_ENABLED=false`, Stripe unset.
- **Compatibility:** backend diff vs `main` removes no routes (additive, 42 files); frontend diff is additive pages/components. 920 backend tests pass.
- **Edge secret:** Vercel hides the value of `EDGE_SHARED_SECRET` (CLI returns blank), so equality cannot be read. Prove it behaviourally (below).

## Interim email (until the client's domain is verified in Resend)
The guard rejects `resend.dev` senders, and an unverified custom sender would fail silently, so neither is used. Instead, at deploy time:
save the current `RESEND_API_KEY` value privately (mode 600, outside the repo), then remove it from Render. With no provider, production
signup answers `sent:false` ("we couldn't send the email") and nothing is faked; existing accounts keep working. When the domain is verified:
set `RESEND_API_KEY` (send-only key is fine) and `RESEND_FROM=AutoGig <noreply@DOMAIN>`, redeploy.
New users cannot verify their email in this window; use pre-created/verified accounts for the demo.

## Edge proof test plan
Vercel hides the secret, so equality is proven by behaviour on the NEW backend: (a) preferred: owner login through Vercel, `GET /api/diag/request`
shows a valid edge proof; (b) otherwise set `REQUIRE_EDGE_PROOF=true`, then `GET https://autogig-pi.vercel.app/api/auth/me` must be 401 (reached the API),
not 403; direct `GET <render-url>/api/auth/me` must be 403. On any 403 via Vercel, set it back to `false` at once (fast rollback).

## Deploy order (after the Atlas backup is confirmed)
1. Set `RESEND_FROM` (owner supplies the verified sender):
   `curl -X PUT -H "Authorization: Bearer $RENDER_API_KEY" -H 'Content-Type: application/json' -d '{"value":"AutoGig <noreply@DOMAIN>"}' https://api.render.com/v1/services/$S/env-vars/RESEND_FROM`
2. Deploy the branch commit: `POST /v1/services/$S/deploys` body `{"commitId":"<sha>"}`; poll `GET /v1/services/$S/deploys/<id>` until `live`.
3. `GET https://autopilot-api-ybq7.onrender.com/health` -> `database: ok` and the new version.
4. Edge proof (keep `REQUIRE_EDGE_PROOF=false` until proven): as platform owner call `GET /api/diag/request` through Vercel and confirm it reports a
   valid edge proof. If valid: set `REQUIRE_EDGE_PROOF=true`, redeploy the same commit, run
   `node scripts/ops/staging-check.mjs --web https://autogig-pi.vercel.app --api https://autopilot-api-ybq7.onrender.com --expect-edge-proof`
   (direct API calls must be refused, calls via the website must still work). If invalid: leave it `false` and re-enter the same value in both
   Vercel and Render.
5. Merge PR #9 (squash). Vercel deploys `main`; confirm the deployment commit equals the merge commit.
6. Live smoke: sign up/in, investor pools, simulated deposit/withdraw, operator console, cash advance, cover, pool bid; console clean; phone width.

## Rollback
- Backend: Render -> Deploys -> redeploy `dep-dc3bm1dg1s2s73d1eds0`, or `POST /v1/services/$S/deploys` with `{"commitId":"d075a33..."}`. New indexes are
  additive and left in place; the old build ignores them. Set `REQUIRE_EDGE_PROOF=false` if the website cannot reach the API.
- Frontend: Vercel -> Deployments -> Promote the previous production deployment (or `vercel rollback`).
- Data: restore the Atlas snapshot only if data was damaged (changes are additive).
