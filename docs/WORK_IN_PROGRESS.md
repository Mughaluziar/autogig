# Work in progress (resume file)

Updated: 2026-12-21. Priority order: 1 landing, 2 Fleet map, 3 agent config/workflow, 4 Insurance redesign, 5 insurer portal, 6 Free/Plus/Pro insurance, 7 final test + deploy.

## Done
- Landing redesign (cards, Job/Gig Radar, AI workforce): PR #19 merged (cc30a72), LIVE on autogig.com, verified at 390 and 1440 (no overflow, sections + forms present).
- Fleet workflow builder: backend 2a23cbd + frontend f53f2c2 + fixes 8b9043e, PR #20 open. Browser-verified (agency + freelancer): default map, panel, drag/save/reload, connect/delete/undo/redo/Ctrl+S persist, 422/409 validation, no overflow.
- Insurance backend: branch worktree-agent-a811ae2e1b780f2eb (worktree .claude/worktrees/agent-a811ae2e1b780f2eb), commit f13a361; 118 related tests pass. Contract: docs/insurance-partner-api.md (for Zubaid).
- Insurance frontend (customer marketplace, plan comparison, partner landing, insurer portal, staff review): commit 8b6f501 same branch. typecheck+lint clean ONLY; never run against the backend.

## Release status (updated 2026-12-22, after production verification)
- Backup: the user reported the production backup verified before the merge (no archive was visible on the Claude machine; this rests on the user's statement).
- Merged to main: PR #20 Agent Fleet -> 0b37926; PR #21 Insurance -> 2fa861a; PR #23 insurance-partners closed-registration notice -> a247284. All five CI checks (frontend, backend, backend-mongo, Vercel, Vercel Preview Comments) passed on all three PRs.
- Render: the user deployed autopilot-api. Backend 2fa861a verified by comparing the live OpenAPI surface with a local build of 2fa861a: 508 paths / 565 operations, identical in both directions (Render exposes no commit id). Health ok, login ok.
- Production API checks (synthetic freelancer): fleet workflow GET v1 -> PUT 200 (v2) -> stale 409 -> invalid handoff 422 -> reload shows saved layout; /api/insurer/me, /api/insurer/admin/providers, /api/protection/partners/products, /api/protection/insurance/plans all 404; insurer signup 422 "Insurance partner registration is not open yet."
- Production browser check (Fleet map, same synthetic account, 10/10 PASS): login, map opens by default with 8 nodes, previously saved layout loads, drag enables Save, save makes v2 -> v3, layout persists after reload, config panel opens, no page errors, no failed requests, no console errors, mobile 390px 8 nodes and no overflow.
- Frontend: /insurance-partners shows a closed-registration notice and has no signup link (0 occurrences of /signup/insurer on the live page). Landing page unchanged (390/1440, no overflow, no page errors).
- Insurance stays disabled in production: PROTECTION_CENTER off; insurer signup, portal and staff review closed.

## Remaining work
- See docs/insurance-gaps-assessment.md (gaps A, B, C, plus status of every earlier review finding). Nothing implemented yet; waiting for approval.
- Fleet known gaps: no Orchestrator node; Inbox node is a link only.
- Synthetic QA accounts to delete on 2027-01-04: see docs/qa-account-deletions.md. Do not delete earlier.
- This docs branch is intentionally NOT merged into main (needs approval).

## Rules
Production keeps PROTECTION_CENTER off. No purchases, premiums or payout promises. Do not touch Fahim pages or Zubaid's app. No force-push. Backup before any backend deploy. Push/merge with the Mughaluziar token per command.

## Exact next action
Wait for approval, then implement the insurance gaps per docs/insurance-gaps-assessment.md. No production changes without approval.
