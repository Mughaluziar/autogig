"use client";
import { SummaryBar } from "@/components/shared/summary-bar";
import * as React from "react";
import Link from "next/link";
import { Bell, Check, Minus } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { usd } from "@/lib/capital";
import {
  BASE, PENDING_LABEL, PLAN_LABEL, day, monthLabel, useProtectionGet,
  type Alert, type Entitlements, type Overview, type Plan, type ScoreHistory, type SponsoredProgram, type WalletCard,
} from "@/lib/protection";
import { BusyButton, ErrorText, Note, Panel, StepLink, useAct, useCenter, useIntentKey } from "./common";

export function OverviewSection({ overview }: { overview: Overview }) {
  return (
    <div className="space-y-5">
      <MembershipStrip overview={overview} />
      <Wallet cards={overview.wallet} note={overview.walletNote} />
      <div className="grid gap-5 lg:grid-cols-5">
        <SafetyScoreCard overview={overview} />
        <div className="space-y-5 lg:col-span-2">
          <Alerts alerts={overview.alerts} />
          <SectionList overview={overview} />
        </div>
      </div>
      <SponsoredCoverage programs={overview.sponsored} />
    </div>
  );
}

function MembershipStrip({ overview }: { overview: Overview }) {
  const { basePath, version } = useCenter();
  const [open, setOpen] = React.useState(false);
  const table = useProtectionGet<Entitlements>(open ? `${BASE}/entitlements` : null, version);
  const plan = overview.membership.plan;
  const extra = Object.entries(overview.membership.benefits).filter(([, on]) => !on).length;
  return (
    <div className="panel space-y-3 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted-foreground">Your plan</span>
          <Badge variant="secondary" className="text-sm">{overview.membership.tier}</Badge>
          <span className="text-muted-foreground">
            {extra ? `${extra} more benefit${extra === 1 ? "" : "s"} come with a higher plan.` : "Every benefit in this center is included."}
            {" "}Safety tools, fraud alerts and the insurance marketplace are on every plan.
          </span>
        </div>
        <div className="flex gap-2">
          <Button size="sm" variant="outline" aria-expanded={open} aria-controls="protection-plans" onClick={() => setOpen((v) => !v)}>
            {open ? "Hide plans" : "Compare plans"}
          </Button>
          {plan !== "pro" && <Button size="sm" variant="ghost" asChild><Link href={`${basePath}/billing`}>Change plan</Link></Button>}
        </div>
      </div>
      {open && (
        <div id="protection-plans">
          {!table.loaded ? <p role="status" className="text-sm text-muted-foreground">Loading plans…</p>
            : !table.data ? <p role="alert" className="text-sm text-destructive">The plan table could not be loaded.</p>
            : <PlanTable data={table.data} />}
        </div>
      )}
    </div>
  );
}

function PlanTable({ data }: { data: Entitlements }) {
  const plans: Plan[] = ["free", "plus", "pro"];
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[520px] text-left text-sm">
        <caption className="sr-only">What each plan includes in the Protection & Benefits Center</caption>
        <thead className="text-xs text-muted-foreground">
          <tr>
            <th scope="col" className="py-2 font-medium">Benefit</th>
            {plans.map((p) => (
              <th key={p} scope="col" className="w-20 py-2 text-center font-medium">
                {PLAN_LABEL[p]}{p === data.plan && <span className="block text-[10px] text-primary">Your plan</span>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.table.map((row) => (
            <tr key={row.key} className="border-t">
              <th scope="row" className="py-2 pr-3 font-normal">{row.label}</th>
              {plans.map((p) => (
                <td key={p} className="py-2 text-center">
                  {row.perYear ? (row.perYear[p] ? <span className="font-medium">{row.perYear[p]} a year</span> : <NoMark />)
                    : row.tiers[p] ? <YesMark /> : <NoMark />}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-muted-foreground">
        A plan never buys insurance or changes who gets an advance or a grant: those follow the published eligibility rules.
      </p>
    </div>
  );
}
const YesMark = () => <><Check className="mx-auto size-4 text-success" aria-hidden /><span className="sr-only">Included</span></>;
const NoMark = () => <><Minus className="mx-auto size-4 text-muted-foreground" aria-hidden /><span className="sr-only">Not included</span></>;

/** Four separate figures, never a total: cover is not money, savings are the member's, an advance is owed, a grant is not. */
function Wallet({ cards, note }: { cards: WalletCard[]; note: string }) {
  return (
    <section aria-labelledby="protection-wallet" className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="protection-wallet" className="text-base font-semibold">Your protection at a glance</h2>
        <p className="text-xs text-muted-foreground">{note}</p>
      </div>
      {/* Separate cells in one strip, never summed, each tagged Demo. */}
      <SummaryBar uniform items={cards.map((c) => ({
        label: c.label, hint: c.note, tag: "Demo",
        value: c.kind === "coverage" ? `${c.count ?? 0} plan${c.count === 1 ? "" : "s"}` : usd(c.cents ?? 0),
      }))} />
    </section>
  );
}

function SafetyScoreCard({ overview }: { overview: Overview }) {
  const { version } = useCenter();
  const score = overview.safetyScore;
  const max = score.components.reduce((s, c) => s + c.max, 0) || 100;
  const historyOn = !!overview.membership.benefits.safety_score_history;
  const history = useProtectionGet<ScoreHistory>(historyOn ? `${BASE}/score/history` : null, version);
  return (
    <Panel className="lg:col-span-3" title="Safety Score"
      description={<>{score.usedFor} Updated for {monthLabel(score.month)}.</>}>
      <div className="flex items-end gap-3">
        <p className="text-4xl font-semibold tabular-nums">{score.score}</p>
        <p className="pb-1 text-sm text-muted-foreground">out of {max}</p>
      </div>
      <Progress value={(score.score / max) * 100} />
      <ul className="divide-y">
        {score.components.map((c) => (
          <li key={c.code} className="space-y-1.5 py-3 text-sm">
            <div className="flex items-center justify-between gap-3">
              <span className="font-medium">{c.label}</span>
              <span className="tabular-nums text-muted-foreground">{c.points} / {c.max} points</span>
            </div>
            <Progress value={(c.points / c.max) * 100} className="h-1.5" />
            <p className="text-muted-foreground">{c.reason}</p>
            {c.next && <p><StepLink href={c.next.href}>{c.next.label}</StepLink></p>}
          </li>
        ))}
      </ul>
      {historyOn ? (
        history.data?.available && history.data.months.length > 0 && (
          <div>
            <h4 className="mb-1 text-sm font-medium">Score history</h4>
            <ul className="flex flex-wrap gap-2 text-xs">
              {history.data.months.map((m) => (
                <li key={m.month} className="rounded-md border px-2 py-1"><span className="text-muted-foreground">{monthLabel(m.month)}</span> <span className="font-medium tabular-nums">{m.score}</span></li>
              ))}
            </ul>
          </div>
        )
      ) : (
        <p className="text-xs text-muted-foreground">Score history and income-gap alerts come with Plus and Pro.</p>
      )}
    </Panel>
  );
}

function Alerts({ alerts }: { alerts: Alert[] }) {
  return (
    <Panel title={<span className="inline-flex items-center gap-2"><Bell className="size-4" aria-hidden /> Alerts</span>}>
      {alerts.length === 0 ? <p className="text-sm text-muted-foreground">No new alerts.</p> : (
        <ul className="space-y-3">{alerts.map((a) => <AlertRow key={a.id} alert={a} />)}</ul>
      )}
    </Panel>
  );
}

function AlertRow({ alert }: { alert: Alert }) {
  const { run, busy, error } = useAct();
  return (
    <li className="space-y-1 rounded-lg border p-3 text-sm">
      <div className="flex items-start justify-between gap-2">
        <p className="font-medium">{alert.title}</p>
        <Badge variant={alert.severity === "high" ? "destructive" : alert.severity === "medium" ? "warning" : "secondary"}>{alert.severity}</Badge>
      </div>
      <p className="text-muted-foreground">{alert.body}</p>
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-muted-foreground">{day(alert.createdAt)}</span>
        <BusyButton size="sm" variant="ghost" busy={busy} onClick={() => void run(`${BASE}/alerts/${encodeURIComponent(alert.id)}/read`)}>
          Mark read
        </BusyButton>
      </div>
      <ErrorText>{error}</ErrorText>
    </li>
  );
}

function SectionList({ overview }: { overview: Overview }) {
  const summary = new Map(overview.sectionsCatalog.map((s) => [s.id, s.summary]));
  return (
    <Panel title="Where things stand">
      <ul className="divide-y">
        {overview.sections.map((s) => (
          <li key={s.id} className="flex items-start justify-between gap-3 py-2.5 text-sm">
            <div className="min-w-0">
              <StepLink href={`#${s.id}`}>{s.title}</StepLink>
              <p className="text-muted-foreground">{s.status}</p>
              {summary.get(s.id) && <p className="sr-only">{summary.get(s.id)}</p>}
            </div>
            {s.tone !== "neutral" && (
              <Badge variant={s.tone === "good" ? "success" : "warning"}>{s.tone === "good" ? "On track" : "Look at this"}</Badge>
            )}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function SponsoredCoverage({ programs }: { programs: SponsoredProgram[] }) {
  if (programs.length === 0) return null;
  return (
    <Panel title="Coverage AutoGig may pay for"
      description="Platform-sponsored plans for members whose verified work meets the program rule. Cover starts only when the insurer confirms it.">
      <div className="grid gap-3 md:grid-cols-2">{programs.map((p) => <SponsoredCard key={p.id} program={p} />)}</div>
    </Panel>
  );
}

export function SponsoredCard({ program }: { program: SponsoredProgram }) {
  const { run, busy, error } = useAct();
  const [key, renew] = useIntentKey();
  const optIn = async () => {
    const res = await run(`${BASE}/sponsored/${encodeURIComponent(program.id)}/opt-in`, { idempotencyKey: key });
    if (res.ok) renew();
  };
  const enr = program.enrollment;
  return (
    <div className="space-y-2 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-medium">{program.name}</p>
          <p className="text-muted-foreground">{program.productName}</p>
        </div>
        {enr ? <Badge variant="secondary">{PENDING_LABEL[enr.status] ?? enr.status}</Badge>
          : program.qualifies ? <Badge variant="success">You qualify</Badge> : <Badge variant="secondary">Not yet</Badge>}
      </div>
      {program.description && <p className="text-muted-foreground">{program.description}</p>}
      <p className="text-xs text-muted-foreground">
        Rule: {usd(program.neededCents)} of verified work in the last 90 days. You have {usd(program.verified90dCents)}.
        {!program.offeredWhereYouLive && " Not offered where you live, or your protection profile has no country yet."}
      </p>
      {enr ? (
        <p className="text-xs"><StepLink href="#insurance">See the insurer's answer under Insurance</StepLink></p>
      ) : program.qualifies ? (
        <BusyButton size="sm" busy={busy} onClick={() => void optIn()}>Opt in</BusyButton>
      ) : null}
      <ErrorText>{error}</ErrorText>
      {!enr && program.qualifies && <Note className="text-xs">Opting in asks you to read "{program.disclosure}" and to allow sharing your details with the insurer.</Note>}
    </div>
  );
}
