# Agent Fleet on the server: API for the frontend

Code: `backend/app/fleet/` (`model.py` data and time rules, `store.py` storage, `engine.py` the five agents,
`service.py` runs, scheduler and approvals, `importer.py` the move from the browser, `drafts.py` proposal drafts).
API: `backend/app/routers/fleet.py` (`admin_router`). Tests: `backend/tests/test_fleet_server.py`.

## What changed

The fleet used to live in the browser: `components/agents/fleet-provider.tsx` kept it in the workspace slice
`state.slices.fleet`, and `lib/fleet-engine.ts` ran the agents on a 20-second timer. Agents ran only while an
AutoGig tab was open.

The fleet now lives on the server:

- The server keeps the agents, guardrails, runs and approvals.
- A scheduler on the server starts each agent when its schedule is due. No tab needs to be open.
- Guardrails apply on the server: the kill switch, quiet hours, the daily draft cap, the minimum match and blocked
  keywords.
- Quiet hours and the daily cap use the user's own time zone (`guardrails.timezone`).
- Writer drafts go on the bid pipeline (`docs/radar-bids.md`) at Drafted. When the user approves a draft, its bid
  moves to Applied with the text the user approved.
- An agent that fails 3 runs in a row is paused, with the reason in `stoppedReason`.

The agents do the same work as before. Nothing is submitted on a marketplace. Approving a proposal means "I am
sending this myself": the page copies the text and opens the listing, as it does today.

Every path below is under `/api` and needs a session. Agency and freelancer accounts have independent fleets;
investors get 403.

**Demo mode** (`DEMO_MODE`, or no `API_URL`) has no server. Keep the browser engine there, unchanged.

## Shapes

The shapes are the ones in `lib/fleet.ts`, with the same field names: `FleetAgent`, `Guardrails`, `FleetRun`,
`Approval`, `FleetJob` and `ChatMessage`. These are the differences:

| Field | Difference |
|---|---|
| `FleetState.runs`, `FleetState.approvals` | Not in `fleet`. They come next to it, in `runs` and `approvals`. |
| `FleetState.running` | New. The ids of the agents that are running now. Show them as running. |
| `FleetState.nextDueAt` | New. When the scheduler next looks at this fleet (ISO time, or `null`). For display only. |
| `Guardrails.timezone` | New. An IANA name such as `Asia/Dhaka`. Default `UTC`. |
| `FleetRun.finishedAt` | `null` while the run is in progress. |

All times are ISO strings in UTC, as `toISOString()` writes them.

## Endpoints

### The fleet

| Method and path | Body | Answer |
|---|---|---|
| `GET /fleet` | none | `{fleet, approvals, runs}`. Creates the default fleet on first use. Newest first. |
| `PATCH /fleet` | `{setupDismissed}` | `{fleet}` |
| `POST /fleet/visit` | none | `{prevVisitAt, fleet}`. Call once when the Agent Fleet page opens. `prevVisitAt` is what the digest covers. It also counts the day for the streak. |
| `PATCH /fleet/guardrails` | any part of `Guardrails`, including `timezone` | `{fleet}` |
| `POST /fleet/reset` | none | `{fleet, approvals, runs}`. Back to the default agents and guardrails. Keeps the streak, the last visit and the time zone. Clears runs and approvals. |
| `POST /fleet/import` | `{fleet: <the workspace slice>}` | 201 `{imported: {agents, approvals, runs}, fleet, approvals, runs}`. See "Moving the fleet from the workspace". |

### Agents

| Method and path | Body | Answer |
|---|---|---|
| `POST /fleet/agents` | `{kind, name, …}`: `id` is optional | 201 `{agent}` |
| `PATCH /fleet/agents/{id}` | any editable field | `{agent}` |
| `DELETE /fleet/agents/{id}` | none | `{ok: true}`. Also removes that agent's pending approvals. |
| `POST /fleet/agents/{id}/duplicate` | none | 201 `{agent}`. The copy is paused. |
| `POST /fleet/agents/state` | `{ids: string[] \| "all", state, reason?}` | `{fleet}` |
| `POST /fleet/agents/{id}/run` | `{dryRun?, trigger?: "manual" \| "copilot", query?}` | 202 `{run, fleet}` |

Editable agent fields: `name`, `role`, `state`, `autonomy`, `schedule`, `query`, `scanKind`, `sources`, `minMatch`,
`minBudget`, `excludeKeywords`, `tone`, `instructions`, `perRunLimit`, `followUpDays`, `templateId`,
`stoppedReason`. Do not send `createdAt`, `lastRunAt`, `lastStatus`, `lastSummary` or `lastError`. The server sets
them, and a body with them gets 422.

A move to `state: "running"` clears `stoppedReason` and `lastError`. This is how the user resumes an agent that was
paused after failed runs.

### Runs

| Method and path | Answer |
|---|---|
| `GET /fleet/runs?agentId=&limit=` | `{runs}`, newest first (at most 80) |
| `GET /fleet/runs/{id}` | `{run}` |
| `DELETE /fleet/runs` | `{removed}`. Removes the finished runs. A run in progress stays. |

`POST …/run` answers when the run has started, with `status: "running"`. The run continues on the server. The
server saves each step as it happens. To show the live log, call `GET /fleet/runs/{id}` every 2 seconds until
`status` is not `running`, and then call `GET /fleet` once. A Scout run that finds matches starts the Writer
(`trigger: "chain"`) when the Writer is running with autonomy `approve` or `auto`.

When the page is open and no run is in progress, call `GET /fleet` every 30 seconds and when the tab gets focus. The
scheduler runs agents while the page is closed. This call shows their results.

### Approvals

| Method and path | Body | Answer |
|---|---|---|
| `GET /fleet/approvals?status=` | none | `{approvals}`, newest first |
| `POST /fleet/approvals/{id}` | `{status: "approved" \| "rejected", body?}` | `{approval}` |

`body` is the text after the user's edits. When it is not sent, the draft stays as it is.

What an approval does on the server:

| Kind | Approved | Rejected |
|---|---|---|
| `proposal` | The listing's bid moves to Applied with this text. A bid that is already sent does not change. The saved proposal draft gets the edited text. | The bid stays at Drafted. |
| `reply` | The text is saved as the message's reply draft, and the message is marked read. | Nothing else changes. |
| `follow-up` | Nothing else changes. The page copies the text, as today. | Nothing else changes. |

The page still copies the text and opens `url` after an approval, as it does today. Remove the browser's own
`radarTrackJob` call on approval: the server tracks the bid now.

### Copilot chat

| Method and path | Body | Answer |
|---|---|---|
| `POST /fleet/chat` | `{from: "user" \| "copilot", text, runId?}` | 201 `{message}` |

`POST /fleet/copilot` and `POST /fleet/draft` have not changed. The page carries out a Copilot action with the
endpoints above. For example, "pause scout" is `POST /fleet/agents/state` and "run scout" is `POST …/run` with
`trigger: "copilot"`.

## Refusals

| Status | `detail` | When |
|---|---|---|
| 404 | `That agent doesn't exist.` | Unknown agent id. |
| 409 | `{name} is already running.` | The agent has a run in progress. |
| 409 | `The kill switch is on.` | Any run, a dry run included, while the kill switch is on. |
| 409 | the agent's `stoppedReason`, or `This agent is stopped.` | A run of a stopped agent. |
| 409 | `Daily cap reached ({n} drafts). It resets at midnight.` | A Writer or Closer run when the day's drafts are used up. |
| 409 | `A fleet can have up to 20 agents.` | Add or duplicate past 20 agents. |
| 409 | `This agent is running. Try again when the run has finished.` | Remove a running agent. |
| 409 | `An agent is running. Try again when its run has finished.` | Reset while a run is in progress. |
| 409 | `This approval was already handled.` | A second answer to the same approval. |
| 409 | `Your fleet is already on the server.` | A second import, or an import after the server fleet was used. |
| 409 | `Your fleet changed at the same moment. Try again.` | Rare: many changes at the same moment. |
| 422 | field errors | A value out of range, an unknown field, or an unknown time zone. |
| 429 | `You're starting runs too quickly. Wait a moment and try again.` | More than 20 runs a minute. |

Show `detail` to the user as it is. A manual run is not refused for quiet hours or a paused agent. Those stop only
scheduled runs, as in the browser engine.

## Moving the fleet from the workspace

Do this once for each account, when `FleetProvider` starts with a server:

1. Call `GET /fleet`.
2. If the workspace has `state.slices.fleet`, and `runs` and `approvals` from step 1 are empty, call
   `POST /fleet/import` with `{fleet: state.slices.fleet}`.
3. If the import answers 201 or 409, remove `slices.fleet` from the workspace with the normal workspace save.
4. From then on, read and write only through the API.

The server checks every field of the slice. A value that is not valid is replaced with the default, and the rest
moves across. A run that was still in progress in the browser comes across as failed, because the tab closed.

## Mapping `FleetProvider` to the API

| `FleetProvider` | API |
|---|---|
| load (`useEffect` that reads the slice) | `GET /fleet`, then the import in "Moving the fleet from the workspace" |
| `startRun(id, {trigger, dryRun, query})` | `POST /fleet/agents/{id}/run`. A 409 answer is `{blocked: detail}`. |
| the 20-second `TICK_MS` scheduler | remove it: the server's scheduler starts due agents |
| `setAgentState` | `POST /fleet/agents/state` |
| `updateAgent` | `PATCH /fleet/agents/{id}` |
| `addAgent` | `POST /fleet/agents` |
| `duplicateAgent` | `POST /fleet/agents/{id}/duplicate` |
| `removeAgent` | `DELETE /fleet/agents/{id}` |
| `updateGuardrails` | `PATCH /fleet/guardrails` |
| `resolveApproval` | `POST /fleet/approvals/{id}` |
| `appendChat` | `POST /fleet/chat` |
| `prevVisitAt` / `lastVisitAt` | `POST /fleet/visit` |
| `update(f => ({...f, setupDismissed: true}))` | `PATCH /fleet` `{setupDismissed: true}` |
| "Clear run history" (Guardrails page) | `DELETE /fleet/runs` |
| "Reset fleet" (Guardrails page) | `POST /fleet/reset` |
| `live` steps of a run in progress | `GET /fleet/runs/{id}` every 2 seconds |
| failed-run pause after 3 errors | done on the server; show `stoppedReason` |

Add a time-zone field to the Guardrails page. Fill it from
`Intl.DateTimeFormat().resolvedOptions().timeZone` the first time, and save it with `PATCH /fleet/guardrails`.

## Operations

- The scheduler starts with the API when `FLEET_RUNNER` is true (the default). Tests turn it off. It checks every
  minute and is safe with several API instances: one compare-and-set claims each run.
- A run that is still in progress after 15 minutes is taken to be interrupted (for example, by a restart). It is
  closed as failed, and the agent can run again.
- The scheduler does not run agents for accounts that are scheduled for deletion, have not accepted the current
  terms, are not verified when verification is required, or are not agency (`admin`) or freelancer accounts (platform
  owners are allowed too; investors are not). Such an account's fleet
  is scheduled again at its next change, for example the next page visit.
- Account export and deletion include `fleet_states`, `fleet_runs` and `fleet_approvals`
  (`docs/data-lifecycle.md`).

## Account Keeper and connection health

The Account Keeper reads `accounts.service.keeper_view`: each marketplace profile (`kind: "profile"`, with its level)
followed by each API order connection (`kind: "connection"`, with `health`, see `docs/marketplace-accounts.md`). A
connection whose health is `needs_reauth` ("Reconnect it in Accounts & Gigs") or `failing` ("order sync is failing (3
attempts in a row)") counts as one issue each, next to unverified profiles and low bid credits. The run's metrics are
`{accounts, connections, issues}`. Email-only order accounts are not connections and are never reported.
