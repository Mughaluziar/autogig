# Integration review, December 16, 2026

Nothing here is merged or deployed. Conflicts were found with trial merges against `design/remaining-pages` (`ba8b296`).

## Release candidate `release/demo-candidate`

Contains the redesign, `feat/demo-readiness`, Fahim's messaging and sign-in branch and PR #10. Not merged to `main`.
The sections below the line are the review written before integration.

Changed while integrating:

- Mission Control, the verification wizard, Project Credit dialogs and Billing are kept. PR #10's action-queue rows and
  its page-link "next steps" are left out; a Protection link appears only when the server opens that module.
- Bid pack stays $9.90. Plus $9.99, Pro $19.99. Monthly billing only.
- Production treats a blank `PROTECTION_CENTER` as `off`. Before, a deploy without that variable would have followed
  `SIMULATED_MODULES=all` and shown the module to every user.
- Messages popup (bottom-left), sign-in buttons shown as unavailable, unsaved changes sent before reload or close,
  phone-width overflow on Mission Control and Earnings fixed, "around the clock" and "autonomous" wording removed.

PR #10 review: module routes are gated (404 when off, 403 when not invited), staff routes need `protection.view` or
`protection.manage`, money decisions use the existing approval queue, only simulated partner adapters exist, production
refuses the live switches and never derives sandbox webhook secrets, and funding cannot stack with Project Credit. It
was a read of the router, gating, consent, partner, event, storage and funding code plus the changes to existing money
code, backed by the full test suite. It was not a line-by-line security audit; the insurance, assistance, savings,
ledger and liquidity services were not read in full.

The MongoDB CI job (which PR #10 had skipped) found one real defect: simultaneous approvals could overspend the
monthly assistance budget. Fixed. Two limits of the same kind are still checked outside the ledger write and should be
fixed before the module is switched on: the liquidity facility's draw limits (`protection/liquidity.py`) and the
sponsored-program monthly budget when two job runs overlap (`protection/sponsored.py`).

Zubaid's branch: nothing needed. Its layouts, inline verification and prices are covered here; its smaller AutoBot
button is already matched by the current compact one.

## Deploy order (when approved)

1. Back up the database.
2. In Render, set `PROTECTION_CENTER=off` (auto-sync of `render.yaml` is disabled).
3. Deploy the backend, then the website (the popup stays hidden on an older API).

---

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
