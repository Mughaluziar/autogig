# Release checklist (the single current list)

Updated 2026-12-20. Supersedes the status columns in `requirements-checklist.md` and `requirements-gap-report.md`,
which are kept as history. **Built**: in the code. **Tested**: checked locally on a disposable stack. **Live**: in production.
"This branch" is `feat/final-client-requirements`, not yet deployed.

## Client interface requirements
| Requirement | Built | Tested | Live | Notes |
|---|---|---|---|---|
| Mission Control design | yes | yes | yes | Shared by both roles; reference in `mission-control/` |
| Same layout and core actions for agency and freelancer | yes | yes | partly | Actions, shortcuts, insurance and banking aligned on this branch |
| Run Automation is the dashboard action | yes | yes | no | Starts Scout, which hands off to Writer; drafts wait for approval |
| Open Specs in Contracts, bids in Job/Gig Radar | yes | yes | yes | `/freelancer/specs` and `/freelancer/bids` still open directly |
| Agent Fleet and both Radars prominent | yes | yes | no | First three dashboard shortcuts for both roles |
| Money and Earnings design | yes | yes | no | Earnings now follows the agency Money layout. **Client to confirm this is the preferred design** |
| Banking inside the financial workflow | yes | yes | no | Money and Earnings link to it; same simulated pages for both roles |
| Insurance Marketplace pages | yes | yes | no | Replaces the two "unavailable" pages; simulated partners |
| Verification, income verification, Project Credit in workflows | yes | yes | yes | Simulated providers |
| Profile, account, security, data, connected accounts | yes | yes | yes | |
| Billing, plans, checkout | yes | yes | partly | Checkout phone overflow fixed on this branch; payments off |
| Landing page redesign | yes | yes | yes | |
| AutoBot and messages popup | yes | yes | yes | Live AI answers from AutoBot not yet judged |
| Fewer repeated boxes | partly | reviewed | yes | Design judgement: needs the client's specific screens |
| No public investor signup or investor navigation; history kept | yes | yes | yes | |
| Desktop, tablet, mobile, light, dark | yes | 810 renders | partly | Every route, automated checks; contact sheets reviewed by eye |

## Integrations
| Item | State | What is needed |
|---|---|---|
| AI drafting (production) | Working: two proposals per account returned `aiGenerated: true` | Human review of wording quality |
| Email (Resend) | **Off in production**: verification delivery off, password reset off | Add `mail.autogig.com` in Resend, add its DNS records at GoDaddy, set `RESEND_API_KEY` and `RESEND_FROM` on Render. The stored key can only send |
| Google, Apple, Microsoft sign-in | Code built and tested; all unconfigured | A developer app with each provider, then its variables on Render |
| Marketplace connections | Self-declared profiles and verification built | Provider API access; Upwork automation is forbidden by owner rule |
| Payments, banking, insurance, lending | Simulated or off | Provider contracts and legal approval |

## Performance
| Item | State |
|---|---|
| First request after idle | About 109 s. Free Render plan sleeps; scheduled agents also cannot run then. Needs a paid always-on plan |
| Signed-in requests | Median 1.3 to 1.6 s from the test machine; `/health` 0.9 s. Likely API-to-database distance, unverified |
| Fleet polling, data export, deletion preview | Improved and live |

## Owned by others
| Item | Owner | State |
|---|---|---|
| Backend and financial infrastructure | Fahim | PRs #7 and #11 are open on GitHub, with no commits missing from main |
| Android and iOS apps | Zubaid | No app source in this repository. The reviewed Android APK has no internet permission, points at emulator addresses, sends no terms acceptance and calls `/api/agents` (demo data only). No iOS build seen |
| `feat/ui-improvements-mascot` (one commit) | unmerged | Set aside by `frontend-coordination.md`; newer versions are in main |

## Test evidence for this branch
| Check | Result |
|---|---|
| Browser suite, fresh local stack (includes the new "client" checks) | 338 of 338 |
| Type check, lint, build, deploy guards (13), static QA | pass (static QA 26 pass, 3 warnings) |
| `npm audit --omit=dev`, `pip-audit` | no known vulnerabilities (after a `semver` lockfile update) |
| Backend tests | backend code unchanged; last full run 1254 passed, 10 skipped; CI runs it again on the pull request |
| Page renders | 810 (every route, three widths, two themes) before this branch's changes; changed pages rechecked afterwards |

Not tested: production behaviour of this branch, live AutoBot answers, real provider integrations, iOS and Android builds.

## Open before this list is complete
- Deploy and test production (frontend only: no backend or data change).
- Client confirmation of the Money and Earnings design and of any remaining box-style screens.
- `/api/verification` is still requested twice per page load; `/dashboard/pool` requests the unread count twice.
- Database backup: the only dump on this machine (9 December) is empty. Take and verify a new one before any backend or data change.
