# Work in progress (resume file)

Updated: 2026-12-21. Priority order: 1 landing, 2 Fleet map, 3 agent config/workflow, 4 Insurance redesign, 5 insurer portal, 6 Free/Plus/Pro insurance, 7 final test + deploy.

## Done
- Landing redesign (cards, Job/Gig Radar, AI workforce): PR #19 merged (cc30a72), LIVE on autogig.com, verified at 390 and 1440 (no overflow, sections + forms present).
- Fleet workflow builder: backend 2a23cbd + frontend f53f2c2 + fixes 8b9043e, PR #20 open. Browser-verified (agency + freelancer): default map, panel, drag/save/reload, connect/delete/undo/redo/Ctrl+S persist, 422/409 validation, no overflow.
- Insurance backend: branch worktree-agent-a811ae2e1b780f2eb (worktree .claude/worktrees/agent-a811ae2e1b780f2eb), commit f13a361; 118 related tests pass. Contract: docs/insurance-partner-api.md (for Zubaid).
- Insurance frontend (customer marketplace, plan comparison, partner landing, insurer portal, staff review): commit 8b6f501 same branch. typecheck+lint clean ONLY; never run against the backend.

## Release status (2026-12-22)
- PR #20 (Fleet): CI all green, mergeable. PR #21 (Insurance): CI failure fixed (data-lifecycle doc lacked insurer collections; full backend suite 1408 passed locally), plus review fix: partner signup, provider portal and staff review return 404 / 422 while PROTECTION_CENTER is off (test added). Re-running CI.
- Security review (read-only agent): no authz/IDOR/XSS/money-route findings. Non-blocking, not fixed: product JSON with wrong types gives 500 not 422; age limits not enforced; no application status transition table; insurer accounts can reach generic current_user routes; PUT /workflow has no body-size cap before validation; extra (non-default) agents chain only through drawn edges.
- Insurance gaps, documented not built: claims link (claims exist only for the legacy enrollment flow; partner applications create no policy, so there is nothing real to link); one account = one provider (data model change not backward-compatible); decision emails (no usable verified email sender in production).
- Backup: user reported the production backup verified (2026-12-22); no archive was visible on the Claude machine, so this rests on the user's statement.
- MERGED: PR #20 -> 0b37926, PR #21 -> 2fa861a (main). All CI green on both (incl. backend-mongo). Full backend suite on merged main: 1428 passed, 10 skipped.
- Vercel frontend LIVE from 2fa861a: landing, /insurance-partners, /pricing, /signup/insurer 200, no overflow at 390/1440, no page errors.
- BLOCKER: Render deploy of autopilot-api. Claude has no RENDER_API_KEY or dashboard access. Production still runs the old backend (473 API paths, no /api/fleet/workflow, no /api/insurer/*), so the new Fleet map falls back to read-only layout until the backend is deployed.
- Open UX risk: public /insurance-partners links to /signup/insurer while registration is intentionally closed in production (API answers "not open yet" once deployed). Consider adding a visible "registration not open yet" notice.

## Pending
1. Deploy commit 2fa861a to Render service autopilot-api (manual deploy), then verify: health, login, GET/PUT /api/fleet/workflow, /api/insurer/me 404, /api/protection/partners/products 404, insurer signup 422, landing unchanged.
2. Update this file with the deployed commit and results.

## Rules
Production keeps PROTECTION_CENTER off. No purchases, premiums or payout promises. Do not touch Fahim pages or Zubaid's app. No force-push. Backup before any backend deploy. Push/merge with the Mughaluziar token per command.

## Exact next action
Deploy 2fa861a on Render, then run the production verification above.
