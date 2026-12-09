# Final deployment: manual steps (Render, Vercel, Atlas)

Order matters: **backend first, then frontend.** Merging to `main` auto-deploys Vercel (production branch `main`);
Render has `autoDeploy: false`, so the backend only changes when you deploy it.

## 0. Before anything (5 min)
- The repository `Mughaluziar/autogig` is currently **public**. If it should be private: GitHub -> repo -> Settings -> General ->
  Danger Zone -> Change visibility. (Vercel keeps working with a private repo.) No credentials are committed (scanned).
- Atlas: Cluster -> Backup. Confirm Cloud Backup is on (M10+; M0/M2/M5 have none). Take an on-demand snapshot named
  `pre-crypto-pools`. Restore drill: restore that snapshot to a new cluster and run `scripts/ops` verify per
  `docs/backup-and-monitoring.md`. If the cluster is free tier, export with `mongodump` before deploying.

## 1. Render (backend `autopilot-api`)
1. Dashboard -> `autopilot-api` -> Environment. Confirm: `ENVIRONMENT=production`, `MONGODB_URI` (Atlas, app user),
   `MONGODB_DB`, `SECRET_KEY`, `CORS_ORIGINS=https://autogig-pi.vercel.app`, `PUBLIC_SITE_URL=https://autogig-pi.vercel.app`,
   `EDGE_SHARED_SECRET` (same value as Vercel), `REQUIRE_EDGE_PROOF=true`, `OWNER_EMAILS`, `PAYMENTS_CRYPTO_ENABLED=false`,
   `TOKEN_MAINNET_ENABLED=false`, `TOKEN_PROGRAM_ENABLED=false`.
2. Simulated modules: the app refuses `SIMULATED_MODULES=all` in production unless `ALLOW_PUBLIC_SIMULATED_MODULES=true`.
   For the investor demo set both; otherwise use `invited` and invite the demo accounts. Either way the pages are labelled simulated.
3. Optional Circle sandbox: add `CIRCLE_API_KEY`, `CIRCLE_ENTITY_SECRET`, `CIRCLE_WALLET_SET_ID` as secret values.
4. Manual Deploy -> **Deploy a specific commit** -> the commit of the merged `main` (or branch `integration/crypto-pools-demo`
   if you deploy before merging). Watch logs for "startup" errors; the app refuses unsafe production config and says why.
5. Check `https://autopilot-api-ybq7.onrender.com/health` returns `"database":"ok"` and the new `version`.
   New indexes are created at startup on first boot (additive only; no existing index is changed or dropped).

## 2. Merge and Vercel (frontend `autogig`)
1. Merge the PR (squash is fine). Vercel deploys `main` automatically (env: `BACKEND_API_URL`, `EDGE_SHARED_SECRET`, already set).
2. Confirm the deployment's commit in Vercel -> Deployments equals the merged commit.

## 3. Smoke test (live)
Sign up/in, investor dashboard, `/investor/pools`, a simulated deposit and withdrawal, operator console, cash advance,
protection cover, freelancer pool bid; check browser console for errors; phone width. Real money stays disabled.

## Rollback
Render -> Deploys -> redeploy the previous deploy. Vercel -> Deployments -> Promote the previous production deployment.
Atlas: restore the `pre-crypto-pools` snapshot only if data was damaged (changes are additive).
