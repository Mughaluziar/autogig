"""The five agents, ported from lib/fleet-engine.ts with the same steps, filters and messages.

Each agent calls the app's own features through `Deps` (built per user in service.py) and returns an Outcome that
service.finish() applies. Nothing here sends anything to a client or a marketplace: proposals, replies and follow-ups
become approvals the user acts on.
"""
import asyncio
import re
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Protocol

from . import model


class Deps(Protocol):
    has_backend: bool
    user_name: str

    async def scan(self, query: str, kind: str) -> dict | None: ...
    async def skills(self) -> list[str]: ...
    async def draft(self, job: dict, agent: dict) -> dict | None: ...
    async def conversations(self) -> list[dict] | None: ...
    async def reply_draft(self, message_id: str, tone: str) -> dict | None: ...
    async def applications(self) -> list[dict]: ...
    async def track(self, job: dict, stage: str, proposal: str, proposal_id: str | None) -> None: ...
    async def ghost(self, bid_id: str) -> None: ...
    async def accounts(self) -> list[dict]: ...
    async def inbox_status(self) -> dict | None: ...
    async def monetization(self) -> dict: ...


@dataclass
class Outcome:
    status: str = "success"
    summary: str = ""
    metrics: dict = field(default_factory=dict)
    approvals: list[dict] = field(default_factory=list)
    queue_add: list[dict] = field(default_factory=list)
    queue_done: list[str] = field(default_factory=list)
    seen_add: list[str] = field(default_factory=list)
    actions_used: int = 0
    chain: list[str] = field(default_factory=list)       # agent kinds to run next (Scout → Writer)
    source_counts: dict | None = None
    error: str | None = None


Step = Callable[[str, str], Awaitable[None]]


@dataclass
class Ctx:
    agent: dict
    state: dict
    approvals: list[dict]
    deps: Deps
    dry_run: bool
    step: Step


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def budget_number(value) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    match = re.search(r"\d+(\.\d+)?", str(value).replace(",", ""))
    return float(match.group(0)) if match else None


def _approval(agent: dict, **fields) -> dict:
    return {"id": model.new_id("ap"), "agentId": agent["id"], "agentName": agent["name"],
            "createdAt": model.iso(), "status": "pending", **fields}


async def execute_run(agent: dict, state: dict, approvals: list[dict], deps: Deps, *, dry_run: bool,
                      on_step: Callable[[dict], Awaitable[None]]) -> tuple[Outcome, list[dict]]:
    steps: list[dict] = []

    async def step(text: str, tone: str = "info") -> None:
        entry = {"at": model.iso(), "text": text[:400], "tone": tone}
        if len(steps) < model.MAX_STEPS:
            steps.append(entry)
            await on_step(entry)

    if dry_run:
        await step("Dry run: nothing will be saved, drafted or tracked.")
    try:
        outcome = await RUNNERS[agent["kind"]](Ctx(agent, state, approvals, deps, dry_run, step))
    except Exception as exc:  # an agent's failure is reported on its run, never raised to the scheduler
        message = str(exc)[:200] or "Unexpected error"
        await step(message, "error")
        outcome = Outcome(status="error", summary=message, error=message)
    if dry_run:
        # A dry run only reports; it never changes the fleet.
        outcome = Outcome(status=outcome.status, summary=outcome.summary, metrics=outcome.metrics,
                          error=outcome.error)
    return outcome, steps


# --------------------------------------------------------------------------- #
# Scout: real Job Radar scans
# --------------------------------------------------------------------------- #
def _fleet_job(row: dict, found_by: str) -> dict:
    kind = row.get("kind")
    return {
        "id": str(row.get("id")), "title": str(row.get("title") or "Untitled listing"),
        "company": str(row.get("company") or ""), "source": str(row.get("source") or ""),
        "url": str(row.get("url") or ""), "budget": row.get("budget"), "currency": row.get("currency"),
        "tags": [str(t) for t in (row.get("tags") or [])][:8],
        "description": str(row.get("description") or "")[:model.DESC_CHARS],
        "postedAt": row.get("postedAt") or None, "matchScore": int(row.get("matchScore") or 0),
        **({"kind": kind} if kind in ("job", "gig") else {}),
        "foundAt": model.iso(), "foundBy": found_by, "status": "new",
    }


def _intersect(a: list[str], b: list[str]) -> list[str]:
    if not a:
        return b
    if not b:
        return a
    return [x for x in a if x in b]


async def run_scout(ctx: Ctx) -> Outcome:
    agent, state, deps, step = ctx.agent, ctx.state, ctx.deps, ctx.step
    out = Outcome()
    query = agent.get("query", "").strip()
    if not query:
        query = ", ".join(await deps.skills())
        if query:
            await step(f"Using your Job Radar skills: {query}")
    if not query:
        await step("No skills to search for. Add keywords to this agent or your Job Radar profile.", "warn")
        return Outcome(status="skipped", summary="Needs skills to search for")
    g = state["guardrails"]
    allowed = _intersect(agent.get("sources") or [], g.get("sources") or [])
    await step(f"Searching {', '.join(allowed) if allowed else 'every enabled source'} for “{query}”")
    res = await deps.scan(query, agent.get("scanKind", "all"))
    if res is None:
        await step("Couldn't reach the job service. Will retry next run.", "error")
        return Outcome(status="error", summary="Job service unreachable", error="Job service unreachable")
    jobs = res.get("jobs") or []
    scanned = len(jobs)
    await step(f"Scanned {plural(scanned, 'listing')} from {plural(len(res.get('sources') or []), 'source')}",
               "ok" if scanned else "warn")

    floor = max(int(agent.get("minMatch", 0)), int(g.get("minMatch", 0)))
    blocked = [k.lower() for k in [*(agent.get("excludeKeywords") or []), *(g.get("blockKeywords") or [])] if k]
    seen, queued = set(state.get("seen") or []), {q["id"] for q in state.get("queue") or []}
    low = budget_miss = blocked_hits = old = source_miss = 0
    matches = []
    for row in jobs:
        listing_id = str(row.get("id"))
        if listing_id in seen or listing_id in queued:
            old += 1
            continue
        if allowed and str(row.get("source")) not in allowed:
            source_miss += 1
            continue
        if int(row.get("matchScore") or 0) < floor:
            low += 1
            continue
        budget = budget_number(row.get("budget"))
        if agent.get("minBudget", 0) > 0 and (budget is None or budget < agent["minBudget"]):
            budget_miss += 1
            continue
        hay = f"{row.get('title', '')} {row.get('description') or ''} {' '.join(row.get('tags') or [])}".lower()
        if any(k in hay for k in blocked):
            blocked_hits += 1
            continue
        matches.append(_fleet_job(row, agent["name"]))
    skipped = [text for count, text in (
        (old, f"{old} already seen"), (low, f"{low} under {floor}% match"), (budget_miss, f"{budget_miss} under budget"),
        (blocked_hits, f"{blocked_hits} blocked by keywords"), (source_miss, f"{source_miss} from other sources"),
    ) if count]
    if skipped:
        await step(f"Filtered out {', '.join(skipped)}")
    matches.sort(key=lambda m: m["matchScore"], reverse=True)
    top = matches[:max(int(agent.get("perRunLimit", 3)) * 3, 10)]
    if top:
        await step(f"{plural(len(top), 'new match', 'new matches')} ≥ {floor}%: best is “{top[0]['title']}” at "
                   f"{top[0]['matchScore']}%", "ok")
    else:
        await step("No new matches this time.")
    out.metrics = {"scanned": scanned, "matches": len(top)}
    counts: dict[str, int] = {}
    for row in jobs:
        source = str(row.get("source") or "Other")
        counts[source] = counts.get(source, 0) + 1
    out.source_counts = counts
    out.queue_add = top
    out.seen_add = [m["id"] for m in top]
    out.summary = (f"{plural(len(top), 'new match', 'new matches')} from {plural(scanned, 'listing')}" if top
                   else f"No new matches in {plural(scanned, 'listing')}")
    if top and agent.get("autonomy") in ("approve", "auto"):
        out.chain = ["writer"]
    if ctx.dry_run and top:
        await step(f"Would hand {plural(len(top), 'match', 'matches')} to Writer.")
    return out


# --------------------------------------------------------------------------- #
# Writer: proposal drafts
# --------------------------------------------------------------------------- #
async def run_writer(ctx: Ctx) -> Outcome:
    agent, state, deps, step = ctx.agent, ctx.state, ctx.deps, ctx.step
    out = Outcome()
    waiting = sorted((q for q in state.get("queue") or [] if q.get("status") == "new"),
                     key=lambda q: q.get("matchScore", 0), reverse=True)
    if not waiting:
        await step("Nothing to draft: no new matches waiting from Scout.")
        return Outcome(status="skipped", summary="No matches waiting")
    room = min(int(agent.get("perRunLimit", 3)), model.actions_left(state))
    if room <= 0:
        await step(f"Daily cap of {state['guardrails']['dailyActionCap']} drafts reached. Resets at midnight.", "warn")
        return Outcome(status="skipped", summary="Daily cap reached")
    batch = waiting[:room]
    await step(f"{plural(len(waiting), 'match', 'matches')} waiting; drafting the best {len(batch)}.")
    if agent.get("instructions", "").strip():
        await step(f"Following your rules: “{agent['instructions'].strip()[:120]}”")
    drafted = failed = 0
    for job in batch:
        await step(f"Drafting a proposal for “{job['title']}” ({job.get('matchScore', 0)}% match)")
        if ctx.dry_run:
            await asyncio.sleep(0)
            await step("Would draft and send it to Approvals.")
            continue
        res = await deps.draft(job, agent)
        if not res:
            failed += 1
            await step(f"Couldn't draft “{job['title']}”. It stays in the queue for the next run.", "error")
            continue
        drafted += 1
        await step("Draft ready (AI-written)." if res.get("aiGenerated")
                   else "Draft ready (template: AI writing isn't configured on the server).", "ok")
        out.queue_done.append(job["id"])
        out.approvals.append(_approval(
            agent, kind="proposal", title=job["title"],
            subtitle=" · ".join(x for x in (job.get("company"), job.get("source")) if x),
            body=res["text"], url=job.get("url"), job=job, proposalId=res.get("proposalId"),
            matchScore=job.get("matchScore"), aiGenerated=bool(res.get("aiGenerated"))))
        # Approve-each and Auto put the draft in the Job Radar pipeline too.
        if agent.get("autonomy") in ("approve", "auto"):
            await deps.track(job, "Drafted", res["text"], res.get("proposalId"))
    out.actions_used = drafted
    out.metrics = {"drafted": drafted, "failed": failed}
    if failed and not drafted:
        out.status, out.error = "error", "Proposal service unreachable"
    out.summary = (f"Would draft {plural(len(batch), 'proposal')}" if ctx.dry_run
                   else f"{plural(drafted, 'proposal')} ready for your OK" if drafted else "No drafts written")
    return out


# --------------------------------------------------------------------------- #
# Applier: the bid pipeline (follow-ups, stale bids)
# --------------------------------------------------------------------------- #
def _follow_up_text(title: str, user_name: str) -> str:
    first = (user_name or "").split(" ")[0]
    return "\n\n".join([
        f"Hi — following up on my proposal for “{title}”.",
        "I'm still very interested and available to start this week. Happy to jump on a short call or share a "
        "relevant example if that helps you decide.",
        f"Thanks, {first}" if first else "Thanks",
    ])


async def run_applier(ctx: Ctx) -> Outcome:
    agent, deps, step = ctx.agent, ctx.deps, ctx.step
    out = Outcome()
    bids = await deps.applications()
    if not bids:
        await step("Your pipeline is empty. Approve a proposal or track a job in Job Radar to start it.")
        return Outcome(status="skipped", summary="Pipeline is empty")

    def by(stage: str) -> int:
        return sum(1 for b in bids if b["stage"] == stage)

    await step(f"Pipeline: {by('Drafted')} drafted · {by('Applied')} applied · {by('Interview')} interviewing · "
               f"{by('Won')} won", "ok")
    has_follow_up = {a.get("appJobId") for a in ctx.approvals if a.get("kind") == "follow-up"}
    at = model.now()
    days = int(agent.get("followUpDays", 4))

    def quiet_for(bid: dict) -> float:
        sent = model.parse(bid.get("submitted_at") or bid.get("tracked_at") or bid.get("created_at"))
        return (at - sent).total_seconds() / 86400 if sent else 0

    due = [b for b in bids if b["stage"] == "Applied" and b["listing_id"] not in has_follow_up and quiet_for(b) > days]
    room = min(int(agent.get("perRunLimit", 3)), model.actions_left(ctx.state))
    batch = due[:room]
    if due:
        await step(f"{plural(len(due), 'application')} quiet for {days}+ days.", "warn")
    for bid in batch:
        listing = bid.get("listing") or {}
        title = listing.get("title", "your proposal")
        await step(f"Would draft a follow-up for “{title}”." if ctx.dry_run else f"Drafted a follow-up for “{title}”.",
                   "info" if ctx.dry_run else "ok")
        if ctx.dry_run:
            continue
        out.approvals.append(_approval(
            agent, kind="follow-up", title=f"Follow up: {title}",
            subtitle=" · ".join(x for x in (listing.get("company"), listing.get("source")) if x),
            body=_follow_up_text(title, deps.user_name), url=listing.get("url"), appJobId=bid["listing_id"]))
    ghosted = 0
    if agent.get("autonomy") == "auto":
        # Auto: bids silent for 3× the follow-up window, after a follow-up, are marked No reply.
        stale = [b for b in bids if b["stage"] == "Applied" and b["listing_id"] in has_follow_up
                 and quiet_for(b) > days * 3]
        for bid in stale:
            ghosted += 1
            if not ctx.dry_run:
                await deps.ghost(bid["id"])
        if ghosted:
            await step(f"{'Would mark' if ctx.dry_run else 'Marked'} {plural(ghosted, 'silent application')} as Ghosted.")
    out.actions_used = 0 if ctx.dry_run else len(batch)
    out.metrics = {"tracked": len(bids), "followUps": len(batch), "ghosted": ghosted}
    out.summary = (f"{plural(len(batch), 'follow-up')} ready for your OK" if batch
                   else f"Pipeline checked: {plural(len(bids), 'application')}")
    return out


# --------------------------------------------------------------------------- #
# Closer: unread inbox threads
# --------------------------------------------------------------------------- #
async def run_closer(ctx: Ctx) -> Outcome:
    agent, deps, step = ctx.agent, ctx.deps, ctx.step
    out = Outcome()
    await step("Reading your unified inbox")
    threads = await deps.conversations()
    if threads is None:
        await step("Couldn't reach your inbox. Will retry next run.", "error")
        return Outcome(status="error", summary="Inbox unreachable", error="Inbox unreachable")
    if not threads:
        await step("No messages yet. Forward marketplace notification emails to your AutoGig inbox address "
                   "(Accounts & Gigs) to start.")
        return Outcome(status="skipped", summary="Inbox is empty")
    already = {a.get("messageId") for a in ctx.approvals if a.get("kind") == "reply" and a.get("status") == "pending"}
    unread = []
    for thread in threads:
        msg = next((m for m in reversed(thread.get("thread") or [])
                    if m.get("unread") and not m.get("replyDraft") and m.get("from") == "contact"), None)
        if msg and msg["id"] not in already:
            unread.append((thread, msg))
    await step(f"{plural(len(threads), 'thread')} · {plural(len(unread), 'unread message')} without a reply",
               "warn" if unread else "ok")
    room = min(int(agent.get("perRunLimit", 3)), model.actions_left(ctx.state))
    drafted = 0
    for thread, msg in unread[:room]:
        await step(f"{'Would draft' if ctx.dry_run else 'Drafting'} a reply to {thread.get('contact')} on "
                   f"{thread.get('channel')}")
        if ctx.dry_run:
            continue
        res = await deps.reply_draft(msg["id"], agent.get("tone", "professional"))
        if not res:
            await step(f"Couldn't draft a reply to {thread.get('contact')}.", "error")
            continue
        drafted += 1
        out.approvals.append(_approval(
            agent, kind="reply", title=f"Reply to {thread.get('contact')}",
            subtitle=f"{thread.get('channel')} · “{str(msg.get('text') or '')[:90]}”",
            body=res["reply"], url=thread.get("deepLink") or None, messageId=msg["id"],
            aiGenerated=bool(res.get("aiGenerated"))))
    if drafted:
        await step(f"{plural(drafted, 'reply', 'replies')} waiting for your OK.", "ok")
    out.actions_used = drafted
    out.metrics = {"unread": len(unread), "drafted": drafted}
    out.summary = ((f"Would draft {plural(min(len(unread), room), 'reply', 'replies')}" if ctx.dry_run
                    else f"{plural(drafted, 'reply', 'replies')} drafted") if unread else "Inbox zero")
    return out


# --------------------------------------------------------------------------- #
# Account Keeper: linked accounts, mailbox sync, credits
# --------------------------------------------------------------------------- #
async def run_keeper(ctx: Ctx) -> Outcome:
    deps, step = ctx.deps, ctx.step
    out = Outcome()
    issues = 0
    listed = await deps.accounts()
    accounts = [a for a in listed if a.get("kind", "profile") == "profile"]
    connections = [a for a in listed if a.get("kind") == "connection"]
    if not accounts:
        issues += 1
        await step("No marketplace accounts added yet. Add them in Accounts & Gigs so agents know where you work.",
                   "warn")
    else:
        unverified = [a for a in accounts if a.get("level") == "self_declared"]
        issues += len(unverified)
        await step(f"{plural(len(unverified), 'account')} not verified yet: "
                   f"{', '.join(str(a.get('platform')) for a in unverified)}. Verify them in Accounts & Gigs."
                   if unverified else f"{plural(len(accounts), 'account')}, all verified", "warn" if unverified else "ok")
    for conn in connections:
        health = conn.get("health") or {}
        name = conn.get("label") or conn.get("platform")
        if health.get("status") == "needs_reauth":
            issues += 1
            await step(f"{name}: the platform stopped accepting this connection. Reconnect it in Accounts & Gigs.",
                       "warn")
        elif health.get("status") == "failing":
            issues += 1
            failures = int(health.get("consecutiveFailures") or 0)
            streak = f" ({plural(failures, 'attempt')} in a row)" if failures else ""
            await step(f"{name}: order sync is failing{streak}. Check it in Accounts & Gigs.", "warn")
    await step("Upwork: forward your job-alert emails to AutoGig to get jobs in Gigs. You submit proposals yourself.")
    inbox = await deps.inbox_status()
    if inbox:
        await step("Mailbox sync is ready." if inbox.get("ready") else f"Mailbox sync: {inbox.get('reason')}",
                   "ok" if inbox.get("ready") else "info")
    mon = await deps.monetization()
    credits = int(mon.get("bidCredits") or 0)
    if mon.get("plan") == "pro":
        await step("Pro plan: unlimited bids.", "ok")
    elif credits <= 3:
        issues += 1
        await step(f"Only {plural(credits, 'bid credit')} left. Top up in Money before your next applications.", "warn")
    else:
        await step(f"{plural(credits, 'bid credit')} left.", "ok")
    out.metrics = {"accounts": len(accounts), "connections": len(connections), "issues": issues}
    out.summary = f"{plural(issues, 'thing')} need attention" if issues else "Everything looks healthy"
    return out


RUNNERS = {"scout": run_scout, "writer": run_writer, "applier": run_applier, "closer": run_closer,
           "keeper": run_keeper}


def apply_outcome(state: dict, agent_id: str, outcome: Outcome, *, dry_run: bool, finished_at: str) -> dict:
    """The fleet_states fields a finished run changes (lib/fleet-engine.ts applyOutcome), minus runs and approvals,
    which live in their own collections."""
    g = state["guardrails"]
    day = model.day_key(g)
    usage = state.get("usage") if (state.get("usage") or {}).get("day") == day else {"day": day, "actions": 0}
    done = set(outcome.queue_done)
    running = {k: v for k, v in (state.get("running") or {}).items() if k != agent_id}
    changes = {"running": running}
    if dry_run:
        return changes
    changes["agents"] = [{
        **a, "lastRunAt": a.get("lastRunAt") or finished_at, "lastStatus": outcome.status,
        "lastSummary": outcome.summary[:200],
        "lastError": (outcome.error or outcome.summary)[:200] if outcome.status == "error" else None,
    } if a["id"] == agent_id else a for a in state["agents"]]
    queue = [*outcome.queue_add, *({**q, "status": "drafted"} if q["id"] in done else q for q in state.get("queue") or [])]
    changes["queue"] = [q for q in queue if q.get("status") == "new"][:model.MAX_QUEUE]
    changes["seen"] = [*(state.get("seen") or []), *outcome.seen_add][-model.MAX_SEEN:]
    changes["usage"] = {"day": day, "actions": int(usage.get("actions", 0)) + outcome.actions_used}
    if outcome.source_counts:
        changes["sources"] = outcome.source_counts
    return changes
