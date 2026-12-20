# Bids inside Job Radar and Gigs: API for the frontend

Code: `backend/app/bids.py` (rules and storage), `backend/app/routers/bids.py` (API). Related routes:
`backend/app/routers/radar.py`, `backend/app/routers/automation.py`, `backend/app/routers/freelancer.py`.
Tests: `backend/tests/test_radar_bids.py`.

## What changed

The pipeline (Saved, Drafted, Bid sent, and so on) used to live only in the browser, in
`state.radar.applications` (`lib/demo-engine.ts` `radarTrackJob`). It is now a server record, one **bid** per listing:

- the radar shows the user's bid on each listing;
- AI drafts are stored on the bid;
- an AutoGig send (automation worker or Freelancer.com API) is tied to the bid. It happens at most once, and the
  user's bid rules and daily cap are checked before a credit is spent.

Every path below is under `/api` and needs a session. Agencies and freelancers have separate bid records;
investors get 403.

## Stages

The stored stage values are the board's current ones. Only the labels differ between the two boards.

| Stage | Job Radar label | Gigs label | Counts as sent |
|---|---|---|---|
| `Saved` | Saved | Saved | no |
| `Drafted` | Drafting | Drafting | no |
| `Applied` | Applied | Bid sent | yes |
| `Interview` | Interviewing | Shortlisted | yes |
| `Won` | Offer | Hired | yes |
| `Lost` | Rejected | Declined | yes |
| `Ghosted` | No reply | No reply | yes |

## The bid object

```json
{
  "id": "8c1e…",
  "listingId": "rok-1",
  "kind": "gig",
  "title": "Django Contractor",
  "company": "Acme",
  "source": "RemoteOK",
  "url": "https://remoteok.com/remote-jobs/2",
  "tags": ["python"],
  "budget": 1200,
  "currency": "USD",
  "matchScore": 81,
  "postedAt": "2026-12-01T00:00:00Z",
  "description": "First 600 characters of the listing…",
  "listing": { "rateType": "fixed", "budgetMin": null, "proposals": 12, "clientVerified": null, "manualSubmitOnly": null },
  "stage": "Drafted",
  "proposal": "Hi, I have built…",
  "proposalId": "2b9d…",
  "aiDrafted": true,
  "bidAmount": 1100,
  "rateType": "fixed",
  "deliveryDays": 7,
  "milestones": [{ "title": "Build", "amount": 1100 }],
  "answers": [],
  "notes": "",
  "trackedAt": "2026-12-17T09:00:00Z",
  "submittedAt": null,
  "submittedVia": null,
  "stageChangedAt": "2026-12-17T09:05:00Z",
  "automationJobId": null,
  "externalBidId": null,
  "sending": false,
  "submission": { "manual": true, "automatic": { "via": "automation", "live": false },
                  "note": "Automation is a rehearsal here and sends nothing. Submit it yourself, then mark it sent." },
  "updatedAt": "2026-12-17T09:05:00Z"
}
```

Compared with the workspace `Application` row (`components/radar/types.ts`):

| Workspace field | Bid field |
|---|---|
| `id` | `id` (a server id now) |
| `jobId` | `listingId` |
| `appliedAt` (time tracked) | `trackedAt` |
| `submittedAt` | `submittedAt` (set by the first move to a sent stage, or by an AutoGig send) |
| everything else | same name |

New fields:

- `submittedVia`: `manual`, `automation`, `freelancer_api`, `imported` or `null`.
- `submission`: which send buttons to show (see below).
- `sending`: `true` while an AutoGig send is in progress.
- `aiDrafted`, `proposalId`, `automationJobId`, `externalBidId`.

### `submission`: which buttons to show

| `submission` | Meaning | Show |
|---|---|---|
| `manual: true` | The user can submit on the marketplace | "Copy and open", then "Mark as sent" (PATCH `stage: "Applied"`) |
| `automatic: {via: "automation", live}` | AutoGig's browser worker can send it | "Prepare and approve" (automation job with `bidId`). When `live` is false it is a rehearsal: say so |
| `automatic: {via: "freelancer_api", live}` | AutoGig can place it through Freelancer.com's API | "Place bid" (`/freelancer/bid/place` with `bidId`) |
| `automatic: null` | AutoGig can't send it | Show `note` |
| `manual: false` | It has been sent already | No send buttons |

Upwork and the manual-only marketplaces (Fiverr, LinkedIn, Contra, Toptal, PeoplePerHour) always get
`automatic: null`. The note for Upwork reads: "Submit it yourself on upwork.com. AutoGig never submits Upwork
proposals."

## Endpoints

### `GET /bids?kind=job|gig&stage=<Stage>&limit=1..1000`

Most recently changed first. `summary` covers all of the user's bids of that `kind`, whatever `stage` and `limit`
filter out.

```json
{ "bids": [ …bid objects… ],
  "summary": { "total": 2, "byStage": { "Saved": 0, "Drafted": 1, "Applied": 0, "Interview": 1, "Won": 0, "Lost": 0, "Ghosted": 0 },
               "sent": 1, "sentThisWeek": 1, "replied": 1, "won": 0 } }
```

`sentThisWeek` uses the same rule as `sentThisWeek` in `components/radar/use-radar.tsx`: a sent stage, and sent in
the last 7 days.

### `POST /bids`: track a listing, or update its bid

```json
{ "listingId": "rok-1", "stage": "Drafted", "proposal": "…", "bidAmount": 900,
  "rateType": "fixed", "deliveryDays": 7, "milestones": [{"title": "Build", "amount": 900}],
  "answers": [{"q": "…", "a": "…"}], "notes": "",
  "listing": { …the listing row from /radar/jobs… } }
```

- **201** creates the bid. **200** updates the bid that already tracks this listing. So `saveBid()` can always call
  this.
- The server uses its own copy of the listing when the listing is in the user's recent scans, saved jobs or Upwork
  alert leads, and ignores `listing`. Send `listing` anyway: it is used when the scan has expired. Without it you get
  **422** "This listing isn't in your recent scans any more. Send the listing with the bid."
- `listing.url` must be `https://`. Unknown top-level fields get a 422.
- Limits: proposal 8000 characters, notes 4000, 40 milestones, 60 answers, `deliveryDays` 0 to 365.
- A user can track up to 1000 bids. Over that you get **409** "You can track up to 1000 bids. Remove some closed
  ones first."

### `PATCH /bids/{id}`

The same fields, without `listingId` and `listing`. A move to a sent stage the first time sets `submittedAt` and
`submittedVia: "manual"`.

### `DELETE /bids/{id}` → `{"ok": true}`

### `GET /bids/{id}`

### Refusals after AutoGig has sent a bid, or while it is sending

| Request | Status | Message |
|---|---|---|
| Change `proposal`, `bidAmount`, `rateType`, `deliveryDays`, `milestones` or `answers` | 409 | "AutoGig has sent this bid, so its proposal and price can't change." |
| Move it back to `Saved` or `Drafted` | 409 | "AutoGig has sent this bid, so it can't move back to Saved or Drafted." |
| Delete it | 409 | "AutoGig sent this bid, so it stays on your board. Move it to Lost or No reply instead." |
| Any of the above while `sending` is true | 409 | "This bid is being sent right now. Try again in a moment." |

`notes` and moves to later stages always work.

## The radar

- `GET /radar/jobs`: every listing has `bid` (`{id, stage, bidAmount, submittedAt, submittedVia}`) or `null`. Use it
  for the "Bid sent" badge and to pre-fill the apply page.
- `GET /radar/jobs/{id}`: also returns `bid`, the full bid object or `null`. Each listing in `similar` has `bid` too.
- `POST /radar/proposal`: add `"bidId"` to store the draft on the bid. The response then includes `bid`. A `Saved`
  bid becomes `Drafted`. Drafting is free and spends no credit.

### Saved searches and Radar preferences

| Method and path | Body | Answer |
|---|---|---|
| `PATCH /radar/saved-searches/{id}` | any of `{name, query, alertEnabled}` (unknown fields: 422) | `{search, searches}`; the id stays the same |
| `GET /radar/prefs` | none | `{dismissed: [listing id], weeklyGoal}` (defaults `[]` and `10`) |
| `PUT /radar/prefs` | any of `{dismissed, weeklyGoal}` | the same shape; a field left out keeps its value |

- `PATCH` refuses an empty name or query (422), a query another saved search already has (409, case ignored), and
  an unknown id (404). `alertEnabled: false` keeps the search but stops its scheduled alerts.
- `dismissed` replaces the stored list. At most 500 ids (more: 422); duplicates and blanks are dropped, each id is
  cut to 200 characters. Scheduled Radar alerts skip dismissed listings. `weeklyGoal` is 1 to 50.
- These replace `radar.dismissed` and `radar.weeklyGoal` in the browser's workspace; `saved` and `scanStreak` stay
  there. Scheduled alerts run in the API process every 15 minutes (`docs/background-jobs.md`) and only for agency,
  freelancer and owner accounts that are not scheduled for deletion and have accepted the current terms.

### Upwork alert leads follow their bid

A bid on an Upwork alert lead (`listingId` `upwork-lead:<leadId>`) moves the lead's `status` when its stage changes,
both on `PATCH /bids/{id}` and when `POST /bids` tracks it at a sent stage:

| Bid stage | Lead `status` |
|---|---|
| `Applied`, `Interview` | `applied` |
| `Won` | `won` |
| `Lost`, `Ghosted` | `closed` |
| `Saved`, `Drafted` | back to `new`, only if this sync had moved it |

A `dismissed` lead stays dismissed. This is status bookkeeping only: the user still submits on upwork.com, and nothing
is sent to Upwork. `GET /upwork/leads?status=applied|won|closed` filters by these values.

## Sending

### By the user (any listing)

Copy and open the listing as today. When the user confirms, call `PATCH /bids/{id}` with `{"stage": "Applied"}`.

### By the automation worker

1. `POST /automation/jobs` `{"kind": "auto_apply", "bidId": "…", "platform": "…", "title": "…", "fields": {…}}`.
   `url` can be left out: the bid's listing link is used. If it is sent, it must be that link. The job is prepared
   and waits for approval. The bid gets `automationJobId`.
2. `POST /automation/jobs/{jobId}/approve`. On the real worker, a completed run moves the bid to `Applied` with
   `submittedVia: "automation"`. A rehearsal (`engine: "simulation"`) never changes the bid.

Refusals:

| When | Status | Message |
|---|---|---|
| Job kind is not `auto_apply` | 422 | "Only an auto_apply job can send a bid." |
| Bid is on Upwork, Freelancer.com or a manual-only marketplace | 422 | where to submit it (the bid's `submission.note`, or the existing Upwork refusal) |
| `url` is another link | 422 | "The job's link isn't the listing this bid tracks." |
| The bid already has an open job | 409 | "This bid already has an automation job open. Approve or cancel it first." |
| The user marked it sent | 409 | "This bid is marked as sent. Move it back to Drafted if it wasn't." |
| On approve: below the user's minimum match score | 422 | "This job is below your minimum match score." |
| On approve: below the user's minimum budget | 422 | "This bid is below your minimum budget rule." |
| On approve: the daily cap is used up | 429 | "Your daily bid cap has been reached." |
| On approve: no credits | 402 | "No bid credits left — top up to send this application." |

After a 422, 429 or 402 on approve, the job goes back to `needs_approval` and nothing is spent.

### By Freelancer.com's API

`POST /freelancer/bid/place` with `"bidId"` and the listing's project id (`"flx-555"` from the radar, or `"fl-555"`).
On success the response includes `bid`: `Applied`, `submittedVia: "freelancer_api"`, and `externalBidId`.

Refusals:

- A different project: **422** "This project isn't the listing the bid tracks."
- A bid already placed: **409** "AutoGig already sent this bid."

Only shown when `submission.automatic.via` is `freelancer_api`: platform owner, configured token, written API
permission.

## Credits, rules and the daily cap

- A bid credit is spent only when AutoGig really sends a bid: the worker or the Freelancer.com API. It is refunded if
  the send fails. Tracking, drafting, marking sent and rehearsals are free. This is unchanged.
- The rules are set at `PUT /freelancer/bid-rules`: minimum match score, minimum budget, and daily cap (default 5). They
  now apply to the automation worker as well as to Freelancer.com.

## Moving the browser's pipeline to the server

Once per browser:

1. If `state.radar.applications` is not empty, call `POST /bids/import` with
   `{"applications": state.radar.applications}` (500 rows at most per call).
2. The response is `{"imported": n, "skipped": n, "errors": [{"index": i, "reason": "…"}]}`. It is safe to repeat:
   a listing that is already tracked is skipped. Imported bids that were sent get `submittedVia: "imported"` and keep
   their own `submittedAt`.
3. Clear `state.radar.applications`.

Then `usePipeline()` (`components/radar/use-radar.tsx`) reads `GET /bids` instead of the workspace, as follows:

| Function | New call |
|---|---|
| `track` | `POST /bids` |
| `patch` | `PATCH /bids/{id}` |
| `remove` | `DELETE /bids/{id}` |
| `tracked(jobId)` | look up by `listingId`, or use the `bid` field on the listing |

`saved`, `dismissed`, `weeklyGoal` and `scanStreak` stay in the workspace.

### Agent Fleet

The Agent Fleet now runs on the server and uses these bids directly (`docs/agent-fleet-server.md`):

- the Writer puts each draft on the listing's bid at Drafted;
- approving a proposal moves the bid to Applied with the approved text;
- the Applier times follow-ups from `submittedAt`.

A bid that is already sent never changes. Remove the browser's `radarTrackJob` call when a proposal approval is
accepted.

## Not in this change

- Verified marketplace accounts.
