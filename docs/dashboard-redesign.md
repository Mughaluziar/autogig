# Freelancer and account pages: redesign notes

Branch `feat/fahim-dashboard-redesign`. These pages now use the Mission Control look (`panel` surfaces, uppercase
eyebrows, the gradient accent word, the pulse strip) and every control on them calls the API:

| Page | Path |
|---|---|
| Connected Accounts | `/freelancer/connected-accounts`, `/dashboard/connected-accounts` |
| My Profile | `/freelancer/profile` (freelancer), `/dashboard/profile` (agency) |
| Account & data | `/freelancer/your-data`, `/dashboard/your-data`, `/investor/your-data` |
| Account settings | `/freelancer/settings`, `/dashboard/account-settings` |
| My Contracts, Open Specs, My Bids | `/freelancer/contracts` (`?tab=specs`, `?tab=bids`), `/freelancer/specs`, `/freelancer/bids` |

Agency Fleet, the Live Map, workflows, the execution engine and the landing page are not touched.

## API additions

### Profile (`PATCH /api/me/profile`, `user.profile`)

| Field | Rules |
|---|---|
| `headline` | Up to 120 characters; repeated spaces are collapsed. |
| `portfolio` | Up to 12 items `{title, url, description}`. `title` 1–120 characters, `url` optional (up to 500, a public http(s) address), `description` up to 300. |

* An edit that leaves out `headline`, `portfolio` or `linkedAccount` keeps the saved value.
* A 422 answer has one readable `detail`, for example "Portfolio item 2: give it a title of up to 120 characters."
* Proposal drafts now also use the headline and the portfolio titles and descriptions. Links are never sent to the AI.

### Pool

| Where | New fields |
|---|---|
| Bids (`GET /api/pool/my-bids`) | `updatedAt` (edited or withdrawn), `decidedAt` (awarded, not selected, or the spec closed) |
| Contracts (`GET /api/pool/my-contracts`, `/api/pool/admin/contracts`) | `completedAt`, and from the spec: `deadline`, `summary`, `stack` |
| Milestones | `deliveredAt`, `approvedAt`, `sentBackAt` |

Records from before this change have `null` in these fields. The pages show "—" or leave the date out.

## Sign-in changes

Two-step sign-in could already be turned on in Settings, but the login page didn't ask for the code. So anyone who
turned it on could no longer sign in. Now:

* `/login` and `/auth/callback` show a code step when the answer has `twoStepRequired` (`components/auth/two-step-step.tsx`).
  The step takes an authenticator code or a recovery code, and offers "Sign in again" when the challenge has expired.
* `/auth/callback` handles `{linked, next}` after a sign-in method is linked from Settings, then returns to Settings.
* The `unlinked` reason was added to `OAUTH_ERRORS`.
* Settings draws the setup QR code in the browser (`lib/qr.ts`), so the secret never goes to an online QR service.
  Recovery codes are shown once, with copy and download buttons, and the dialog closes only after "I saved my recovery
  codes" is ticked.

## Mobile and themes

* The Messages and AutoBot floating buttons step aside while you scroll down or type in a field. They also step aside
  while a page shows its sticky save bar (`lib/floating-dock.ts`).
* On phones, Messages lives in the top bar instead of a floating button.
* Text fields are 16px on phones, so iOS Safari doesn't zoom in when one gets focus.
* Toasts show at the top of the screen on phones.
* Dialogs leave room for the iPhone home indicator.
* The page uses `100dvh`, so its height is right when the browser's address bar slides in and out.
* The header's theme button no longer causes a hydration warning in dark mode. Every page is checked at 390px and
  1440px, in light and dark.

## Shared pieces

`components/shared/kit.tsx` (Panel, Notice, StatusPill, FilterChips, Stepper, CompletionRing, EmptyPanel, due-date
labels), `components/shared/jump-nav.tsx` (section nav: sticky chips on phones, a side list on desktop),
`components/shared/platform-logo.tsx` (brand-coloured monograms, no third-party logo files) and
`components/profile/profile-kit.tsx` (profile header, chip editor, save bar).

## Agency Settings (`/dashboard/settings`)

The page used to open with fixed defaults (match threshold 80, budget 500, 10 a day) and "Save changes" sent them back,
so one save overwrote what the agency had saved. No server code read those values either. Now:

* The page reads `GET /api/settings` and `GET /api/freelancer/bid-rules` before it allows a save. If they can't be
  loaded, the page says so and offers "Try again".
* The number fields must be numbers: the threshold from 0 to 100, the budget 0 or more, the daily limit a whole number
  from 0 to 100. Otherwise nothing is sent and a toast says why. The server checks the same values
  (`backend/app/agency_settings.py`) and answers 422 with one readable sentence.

What the server does with each value:

| Field | Stored as | Used by |
|---|---|---|
| JD match threshold (%) | `matchThreshold` | The scheduled Job Radar scan (`backend/app/jobs.py`) alerts only new matches at or above it. It was a fixed 80, which is still the default. |
| Minimum client budget ($) | `budgetFloor` | The same scan skips gigs with a known US-dollar budget below it. Hourly rates, salaries and other currencies are not compared. |
| Max AutoGig bids per day | bid rules `dailyBidCap` | Every bid AutoGig places checks it (`backend/app/bids.py`). The page writes it through `PUT /api/freelancer/bid-rules` and keeps the other two rules. |
| New matching jobs | `notifications.newJob` | Off: the scan sends this account no job alerts. |
| Client messages | `notifications.proposalReply` | Off: a new inbox message (inbound email or Outlook sync) is kept but makes no alert. |

A value nobody saved means the default the page shows. Freelancer accounts don't have this page, so for them an unsaved
budget floor is 0 and their Job Radar alerts are the same as before.

Removed from the page, because no server code could act on them:

* The "Auto-draft qualifying jobs" switch. The Writer agent in Agent Fleet drafts proposals, so the page now links
  there. Agent Fleet is not changed.
* The payment, weekly report and product update switches, and the job digest choice. Payment and sign-in alerts always
  show, and the server sends no weekly report, product update or digest email. Values saved before stay stored: the
  page sends back the whole `notifications` object.

## Test hooks

Every `data-testid` and field id used by `scripts/qa/e2e.mjs` is kept. One step changed: the sign-in email form
now opens with the "Change email" button, so the e2e script clicks it first.

## Known gaps (not changed here)

* The server sends only security emails. So the freelancer Settings page lists the security emails and the in-app
  notifications instead of showing switches. Only the agency Settings page has notification switches (see above).
* The agency profile (`/api/settings` → `profile`) is stored but not used for matching. Matching uses the Job Radar
  skills, which both profile pages now edit.
* The bid rules' minimum match score and minimum bid can be changed only through `PUT /api/freelancer/bid-rules`. The
  page that edited them, `/dashboard/bidding`, now redirects to `/dashboard/gigs`.
* AutoGig places real bids only for platform owners today (`backend/app/bids.py`). For other agencies the daily bid cap
  limits only sandbox bids.
* The "New sign-in" email links to `/dashboard/settings` for every role.
