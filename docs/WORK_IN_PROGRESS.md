# Work in progress (resume file)

Updated: 2026-12-21. Owner of this work: Claude session A. Fahim: dashboard pages (Marketplace Profiles, Connected Accounts, My Profile, Account and Data, Account Settings, Contracts, Open Specs, My Bids, mobile UI, AutoBot/messaging button position). Zubaid: native mobile app. Do not edit their areas.

## Order of work
1. Landing page (cards, radars, workforce section) - DONE, on branch `landing/card-radar-redesign`
2. Agent Fleet full-screen Live Map - NOT STARTED (branch `feat/agent-fleet-workflow-builder`)
3. Agent configuration + workflow customization, persistence, validation, versioning, engine link - NOT STARTED
4. Insurance redesign - NOT STARTED
5. Insurance provider portal + admin approval - NOT STARTED
6. Free/Plus/Pro insurance entitlements (admin-configurable, no invented amounts) - NOT STARTED
7. Final tests + deploy - after the above

## Landing page (done)
Files: components/marketing/landing/{new-home,art,cards-showcase,cards-section}.tsx, app/globals.css (radar keyframes), site-header/footer anchors, scripts/qa/e2e.mjs (one new check).
Tests: typecheck, lint, qa, deploy guards clean; browser suite 341/341.
Next: push, PR, CI, merge (frontend only, no backend change, no backup needed), verify autogig.com.

## Deploy rules
Frontend merge to main auto-deploys Vercel. Backend: Render manual deploy of the merge commit, only after a verified backup (scripts/backup/backup-and-verify.sh prints USABLE BACKUP; owner runs it). Production: SIMULATED_MODULES=all, PROTECTION_CENTER off, investor signup closed, AutoBot off. Push with GH_TOKEN=$(gh auth token --user Mughaluziar).
