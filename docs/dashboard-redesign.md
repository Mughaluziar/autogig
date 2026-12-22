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
so one save overwrote what the agency had saved. Now:

* The page reads `GET /api/settings` and fills the thresholds, the auto-draft switch, the notification switches, the
  digest and the sales webhook from it.
* "Save changes", "Save webhook" and "Send test ping" stay off until the saved values are on screen. If they can't be
  loaded, the page says so and offers "Try again".
* The three number fields must be numbers: the threshold from 0 to 100, the budget and the daily limit 0 or more.
  Otherwise nothing is sent and a toast says why.

## Test hooks

Every `data-testid` and field id used by `scripts/qa/e2e.mjs` is kept. One step changed: the sign-in email form
now opens with the "Change email" button, so the e2e script clicks it first.

## Known gaps (not changed here)

* Notification preferences saved in `/api/settings` aren't read by any server code, and the server sends only security
  emails. So Settings lists the security emails and the in-app notifications instead of showing switches that would
  do nothing.
* The agency profile (`/api/settings` → `profile`) is stored but not used for matching. Matching uses the Job Radar
  skills, which both profile pages now edit.
* The agency Settings page saves the match threshold, minimum budget, daily limit, the auto-draft and self-heal switches
  and the notification switches, but no server code reads them yet. Only the sales webhook is used.
* The "New sign-in" email links to `/dashboard/settings` for every role.
