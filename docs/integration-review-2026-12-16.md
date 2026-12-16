# Integration review, December 16, 2026

Nothing here is merged or deployed. Conflicts were found with trial merges against `design/remaining-pages` (`ba8b296`).

## Branches

| Branch | Author | Conflicts | Recommendation |
|---|---|---|---|
| `feat/messages-summary-and-social-sign-in` (2 commits, no PR) | Fahim | None | Merge first. In a trial merge its OAuth, messages-summary and production-config tests passed (76). |
| `feat/protection-benefits-center` (PR #10, 105 files) | Fahim | `app/dashboard/command/page.tsx`, `components/dashboard/next-steps.tsx` | Merge second, after the decisions below. |
| `feat/ui-improvements-mascot` (1 commit) | Zubaid | 11 files | Do not merge. It predates the December 15 release and overlaps the redesign. |

### PR #10: resolve before merging

- `next-steps.tsx`: PR #10 links to separate verification and credit pages. Keep the in-place dialogs from
  `design/remaining-pages` and take only PR #10's server-driven step data (`useJourney`).
- `command/page.tsx` and `freelancer/page.tsx`: PR #10 adds journey items to the Mission Control action queue. The
  approved design is unchanged, but the queue gets new rows; the owner should see them.
- Price of 10 job bids: $9.90 becomes $9.99. The owner had asked for the bid pack price to stay unchanged.
- The yearly switch on the pricing page (on `main` since `3e0d185`) is removed, because checkout is monthly only.
- `PROTECTION_CENTER=off` in `render.yaml` keeps the module hidden in production. Keep it that way.
- Backend money and pricing files still need review; this review did not read the 22 new protection modules.

### Zubaid's branch: worth keeping

Its `.99` prices are also in PR #10. The one other idea to consider is a smaller AutoBot button.

## Messaging

- On `main`: agency and freelancer threads per spec, unread badge, `/freelancer/messages` and `/dashboard/conversations`.
- Fahim's branch adds `GET /api/messages/summary` (`docs/messages.md`). No branch has the floating popup itself.
- Proposed split: Fahim owns the API; the popup is built in the frontend after his branch is merged, reusing
  `useConversation`. It needs its own place beside the AutoBot button, which sits in the bottom-right corner.

## Google, Apple and Microsoft sign-in

- The buttons exist. With no credentials they are disabled outside production and hidden in production.
- Fahim's branch adds the sign-in safety fix (a sign-in only completes in the browser that started it), the
  `intent=login` behaviour and the `render.yaml` entries. `feat/demo-readiness` sends that `intent` from the login page.
- Still needed from the owner: provider developer accounts, client IDs and secrets (typed into Render by the owner),
  and `PUBLIC_API_URL=https://autogig.com`. None of these flows has been tried against a real provider.

## Agent Fleet: what it does today

Five starter agents, paused until started: Scout (searches job feeds), Writer (drafts proposals), Applier
(follow-up drafts), Closer (reply drafts), Account Keeper (account and credit check).

- Verified locally with a sample feed: Scout found a listing, handed it to Writer, and 4 drafts waited in Approvals.
  AI text was a canned test reply, so draft quality is not verified. Real job feeds were not contacted.
- Nothing is sent automatically. Approving copies the text and opens the listing or thread.
- Agents run in the browser, only while a dashboard tab is open. They do not run around the clock on the server.
- Scout skips every run until it has skills or keywords.

## Other finding

Workspace changes are saved after 0.8 seconds. A change followed immediately by a reload or closed tab is lost
(`lib/demo-store.tsx`). Not changed here.

## Demo accounts

`scripts/demo/local-demo.sh` builds a local, throwaway stack and seeds it. Accounts and password are listed in
`docs/client-demo-recordings.md`. They exist only on that local stack, not on autogig.com. Job feeds are blocked
there, so Scout finds nothing in the local demo.
