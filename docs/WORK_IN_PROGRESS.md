# Work in progress (resume file)

Updated: 2026-12-21. Priority order: 1 landing, 2 Fleet map, 3 agent config/workflow, 4 Insurance redesign, 5 insurer portal, 6 Free/Plus/Pro insurance, 7 final test + deploy.

## Done
- Landing redesign (cards, Job/Gig Radar, AI workforce): PR #19 merged (cc30a72), LIVE on autogig.com, verified at 390 and 1440 (no overflow, sections + forms present).
- Fleet workflow builder: backend 2a23cbd + frontend f53f2c2 + fixes 8b9043e, PR #20 open. Browser-verified (agency + freelancer): default map, panel, drag/save/reload, connect/delete/undo/redo/Ctrl+S persist, 422/409 validation, no overflow.
- Insurance backend: branch worktree-agent-a811ae2e1b780f2eb (worktree .claude/worktrees/agent-a811ae2e1b780f2eb), commit f13a361; 118 related tests pass. Contract: docs/insurance-partner-api.md (for Zubaid).
- Insurance frontend (customer marketplace, plan comparison, partner landing, insurer portal, staff review): commit 8b6f501 same branch. typecheck+lint clean ONLY; never run against the backend.

## Pending
1. PR #20: wait for CI, then needs verified DB backup (user runs scripts/backup/backup-and-verify.sh) before manual Render deploy; frontend deploys on merge.
2. Insurance: run the frontend against the backend locally (PROTECTION_CENTER on), fix payload-shape guesses, test insurer signup, approval, product publish, customer apply, entitlements; then push, PR, CI.
3. Full regression at integration (backend suite, scratchpad/full.sh browser suite), then deploy and production verification.
4. Known gaps: no Orchestrator node; Inbox node is a link only; insurer claims list is count only; one account = one provider; no decision emails.

## Rules
Production keeps PROTECTION_CENTER off. No purchases, premiums or payout promises. Do not touch Fahim pages or Zubaid's app. No force-push. Backup before any backend deploy. Push/merge with the Mughaluziar token per command.

## Exact next action
Check PR #20 CI, then test the insurance branch end to end.
