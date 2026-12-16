# Mission Control: the original dashboard and the shared version

## The original source

| | |
|---|---|
| File | `app/dashboard/command/page.tsx` (the agency home, reached from `/dashboard`, which redirects to `/dashboard/command`) |
| Commit | `75cc719` (`75cc719440e34b511d123eb5bf12cea6a8d564e6`), 2026-11-13, "chore: baseline snapshot of the project as received (pre-implementation)" |
| Size | 494 lines, git blob `72f543b`, SHA-256 `fa720cc3418e76e32cd1f9e50b4e10778d94b2d819d15153eddf3c6f6205f615` |
| Copy in this folder | [`original-command-center.tsx.txt`](original-command-center.tsx.txt), byte for byte. The `.txt` suffix keeps it out of the TypeScript build. |

To view it from git:

```sh
git show 75cc719:app/dashboard/command/page.tsx
```

To save a copy somewhere else (for example to try it on a branch), write it to a new path rather than over the live page:

```sh
git show 75cc719:app/dashboard/command/page.tsx > /tmp/original-command-center.tsx
```

Its imports still exist in the codebase, but it reads the demo seed data (`lib/mock-data`, the demo store) and collections the
server only serves in demo mode. Don't put it back as the live page.

## What the original looked like

From top to bottom:

1. **Hero panel** (`panel aurora`): "Good morning, <first name>", the title with a gradient on its second word ("Dash**board**"),
   a one-line status ("N active contracts · N need attention") and two buttons: **Run cycle** (queues an approval-gated automation
   job, then opens Automation) and **Automation**. Under a divider, a **pulse** row of four KPIs: icon, small uppercase label, large
   value and an optional green or red percentage trend.
2. **Quick actions**: four tiles with a coloured icon square, a label and a one-line hint.
3. **Main area**, three columns on desktop:
   - left two thirds: **tabs**. *Work* (active contracts with progress bars, then a Pending / In Progress / Approved milestone board),
     *Clients*, *Inbox* (and a hidden Calendar tab).
   - right third, sticky: the **Action Queue** card (count badge, one row per item with an icon, title, subtitle and a button, and a
     "You're all caught up" state when empty), a demo-only agent strip, and a condensed **Latest** feed linking to the audit log.

On a phone everything stacks: hero, quick actions, tabs, then the Action Queue.

## Why it was changed in November

The original read invented data: seed KPIs, revenue streams, clients, conversations and a hard-coded **+8.1%** revenue trend.
On 2026-11-14 the page was rewritten to show only the signed-in account's own records, and the original layout went with it.

Later commits that touched the agency page (`app/dashboard/command/page.tsx`):

| Commit | Date | Change |
|---|---|---|
| `af96efc` | 2026-11-14 | Removed the fabricated +8.1% revenue trend (QA findings). |
| `83a9a83` | 2026-11-14 | "Command Center shows only real data": rewrote the page on the freelancer pool, Upwork leads, automation jobs and the audit log; removed the revenue, margin and win-rate widgets, the agent and calendar panels and every demo-only request. The hero, pulse, quick actions, tabs and Action Queue layout was dropped here. |
| `211151b` | 2026-11-14 | Activity lists read the API's `created_at`, so real accounts no longer saw "never". |
| `ac2528d` | 2026-12-13 | Branding: "Autopilot" became "AutoGig" in the empty-leads text. |

Freelancers had a separate, plainer home (`app/freelancer/page.tsx`: a page header, four stat cards and cards). It was moved to real
pool data in `af96efc` (2026-11-14), and `8317627` (2026-11-14) replaced its placeholder "Quality Score" card with "Bids Placed".

## The shared version (December 2026)

Both account types now use one layout, `components/dashboard/mission-control.tsx` (`MissionControl`), from the owner's
`design/mission-control` branch (in `main` since the 2026-12-15 release):

- a compact hero (`panel aurora`) with a greeting, a status line, hero buttons and a four-KPI **pulse** strip;
- four **quick actions**;
- **tabs** on the left two thirds;
- the **Action Queue** card in the right rail ("You're all caught up" when empty), with room for more rail content.

`app/dashboard/command/page.tsx` (agency) and `app/freelancer/page.tsx` (freelancer) feed it each role's own records, so every
number comes from the signed-in account, as since November. The right rail shows `NextSteps` (verification, Project Credit and,
when it is open to the account, the Protection & Benefits Center), and the Action Queue also lists what `useJourneyQueue` finds:
a credit offer waiting, a credit payment due within a week, unread protection alerts.
