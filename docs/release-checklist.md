# Release checklist (the single current list)

Updated 2026-12-20. Supersedes the status columns in `requirements-checklist.md` and `requirements-gap-report.md`,
which are kept as history. **Built**: in the code. **Tested**: on a disposable stack. **Live**: in production.
"This release" is `integrate/pr16-pr17` (PR #18: #15, #16 and #17 together). **It is not deployed.**

## Client interface requirements
| Requirement | Built | Tested | Live | Notes |
|---|---|---|---|---|
| Mission Control design | yes | yes | yes | Source: the client's one screenshot on file and `mission-control/` |
| Same layout and core actions for agency and freelancer | yes | yes | partly | Fleet, Radars, Banking and Insurance aligned in this release |
| Run Automation is the dashboard action | yes | yes | no | Starts Scout, which hands off to Writer; drafts wait for approval |
| Open Specs in Contracts, bids in Job/Gig Radar | yes | yes | yes | |
| Agent Fleet and both Radars prominent | yes | yes | no | First dashboard shortcuts for both roles |
| Money and Earnings design | yes | yes | no | **No client screenshot of either page was found.** They use the Money layout with the Mission Control header. Client to confirm |
| Banking inside the financial workflow | yes | yes | no | Same simulated pages for both roles |
| Insurance Marketplace | yes | yes | no | Simulated. Production keeps the Protection Center off, so members see a read-only plan list; the interactive marketplace appears when the module is on |
| Verification, income verification, Project Credit in workflows | yes | yes | partly | Simulated providers; in-place verification is new in this release |
| Profile, account, security, data, connected accounts | yes | yes | partly | Connection health is new in this release |
| Billing, plans, checkout | yes | yes | partly | Payments off |
| Landing page redesign | yes | yes | yes | |
| AutoBot and messages popup | yes | yes | yes | **AutoBot's AI is off in production** (see below); built-in answers for suggested questions are new |
| Fewer repeated boxes | yes | reviewed | no | Card grids and contract/pool cards became lists. Further screens need the client to name them |
| No public investor signup or investor navigation; history kept | yes | yes | yes | |
| Desktop, tablet, mobile, light, dark | yes | yes | partly | 810 renders before this release, 304 after (desktop light, mobile dark), no sideways scroll |

## Client backend requirements (Fahim, #17, audited by reading the money paths and running the suites)
| Area | State | Still needed |
|---|---|---|
| Background jobs inside the API | Built, tested | Free Render plan sleeps, so jobs stop while idle |
| Radars, saved searches, connection health | Built, tested | Nango delete-connection call not checked against the live API |
| Stripe Connect, plan switching, event replay | Built against mocks | Stripe test keys and dashboard setup |
| Circle sandbox records, signed wallet linking | Built against mocks | |
| Verification gate, Stripe Identity adapter, retention | Built, tested | Stripe Identity access; retention periods need counsel |
| Credit limits, decline notices, statements, disbursement to balance | Built, tested | Notice wording is a draft pending legal review |
| Bank transfers through the payout outbox | Built, tested; fixed here: an interrupted transfer stayed held | Banking partner |
| Insurance operations, staff consoles, reconciliation, field encryption | Built, tested | Insurer partners |
| Known limits from #17 | Members cannot download their own claim files; pay-link reminders are in-app only; investor raise/invest are not verification-gated on the server; Escape closes both stacked dialogs | |

## Integrations
| Item | State | What is needed |
|---|---|---|
| AI drafting | Working in production (2026-12-19: `aiGenerated: true`) | Human review of wording |
| AutoBot chat | **Off in production** (`status: available=false`, chat returns 503) | `ASSISTANT_PROVIDER=openai` and `OPENAI_API_KEY` on Render (or paid Gemini). No such key is on file |
| Email (Resend) | Off in production: no verification or password reset | Domain in Resend, DNS at GoDaddy, `RESEND_API_KEY`, `RESEND_FROM` |
| Google, Apple, Microsoft sign-in | Built; unconfigured | A developer app per provider |
| Payments, banking, insurance, lending | Simulated or off | Provider contracts and legal approval. Full list: `provider-access-needed.md` |

## Performance
| Item | State |
|---|---|
| First request after idle | About 109 s on the free Render plan |
| Signed-in requests | Median 1.3 to 1.6 s in production before this release |
| Repeated requests on page load | None on the eight main pages (local) |

## Test evidence for this release
| Check | Result |
|---|---|
| GitHub CI on PR #18 (frontend, backend, backend with MongoDB, Vercel preview) | all passed on `bc497e8`; **later commits not yet checked** |
| Browser suite on a clean GitHub runner | 340 of 340 on the code of `cdbbd09` |
| Browser suite, local, final code (busy machine) | 338 and 339 of 340 in the last two runs. Each failing check passed in another run; no single clean run of the last commits yet |
| Type check, lint | pass on the final code |
| Deploy guards, static QA, `npm audit`, `pip-audit` | pass on the final code (static QA 26 pass, 3 warnings; no known vulnerabilities) |
| Production | AutoBot availability only, with one synthetic account (deletion scheduled for 2027-01-03) |

Not tested: this release in production, real provider integrations, iOS and Android builds.

## Open
1. **GitHub push access:** the machine's active `gh` account can no longer write to the repository, so the commits after `cdbbd09` are local. The throwaway branch `qa/e2e-runner-2026-12-20` should be deleted afterwards.
2. **Database backup:** none usable exists; the 9 December dump is empty. Run `autogig-backups/backup-now.sh` before deploying.
3. Deploy (Render, then Vercel by merging) and test production with the second synthetic account.
4. Client confirmation of the Money and Earnings design.
5. Android and iOS (Zubaid): no app source here. The reviewed APK had no internet permission, emulator addresses, no terms acceptance and used demo-only `/api/agents`.
