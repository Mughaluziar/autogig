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
- BLOCKER: verified database backup. scripts/backup/backup-and-verify.sh needs the production MONGODB_URI typed hidden; it is never stored on this machine and Claude has no Render access. Merge and Render deploy wait for "USABLE BACKUP".

## Pending
1. User runs the backup script (PYTHON=/home/kali/autogig-venv/bin/python bash scripts/backup/backup-and-verify.sh).
2. Merge #20 and #21 (needs green CI), manual Render deploy of the merge commit (no RENDER_API_KEY here), production verification (health, login, fleet workflow save/load, insurance endpoints 404 for customers and insurer signup closed, landing unchanged).

## Rules
Production keeps PROTECTION_CENTER off. No purchases, premiums or payout promises. Do not touch Fahim pages or Zubaid's app. No force-push. Backup before any backend deploy. Push/merge with the Mughaluziar token per command.

## Exact next action
After CI on #21 is green and the user confirms USABLE BACKUP: merge #20 then #21, deploy, verify.
