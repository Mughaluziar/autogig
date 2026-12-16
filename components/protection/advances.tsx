"use client";
import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { Stat } from "@/components/credit/common";
import { API_URL, apiCall } from "@/lib/api";
import { pct, usd } from "@/lib/capital";
import { AGREEMENT_LABELS } from "@/lib/credit";
import {
  ADVANCE_APP_LABELS, BASE, EXCLUDED_LABELS, agreementOpen, day, installmentOpen, monthLabel, parseCents, useProtectionGet,
  type AdvanceAgreement, type AdvanceApplication, type AdvanceQuote, type AdvanceQuoteResponse, type AdvancesResponse,
  type Assessment, type Excluded,
} from "@/lib/protection";
import { BusyButton, DemoTag, ErrorText, Field, Loadable, Note, Panel, Row, StepLink, describe, useAct, useCenter, useIntentKey } from "./common";

const MIN_ADVANCE = 10_000;

export function AdvancesSection() {
  const { version } = useCenter();
  const res = useProtectionGet<AdvancesResponse>(`${BASE}/advances`, version);
  return (
    <Loadable resource={res} what="Safety Net advances">
      {({ assessment: a, applications, agreements }) => {
        const openApp = applications.find((x) => x.status === "submitted" || x.status === "offered");
        const openAgreement = agreements.find((x) => x.status === "active" || x.status === "late");
        return (
          <div className="space-y-5">
            <Note tone="warn" title="A Safety Net advance is repaid">{a.separateFromInsurance} It isn't a grant or income replacement either.</Note>
            <div className="grid gap-3 sm:grid-cols-3">
              <Stat label="Your limit today" value={usd(a.limitCents)} hint={a.eligible ? "The most you can ask for now." : "Not available yet: see why below."} />
              <Stat label="Flat fee" value={pct(a.feeBps)} hint="Of the amount, once. No interest, no late fees." />
              <Stat label="Safety Net advance owed" value={usd(agreements.filter((x) => x.status === "active" || x.status === "late").reduce((s, x) => s + agreementOpen(x), 0))}
                hint="Money you repay." />
            </div>
            <AssessmentPanel a={a} />
            <EarningsPanel a={a} />
            <CalculatorPanel a={a} blocked={openApp ? "You have an application in progress below." : openAgreement ? "Repay your current advance first: advances are never stacked." : ""} />
            {applications.length > 0 && (
              <Panel title="Your applications">
                <ul className="space-y-3">{applications.map((x) => <ApplicationItem key={x.id} app={x} />)}</ul>
              </Panel>
            )}
            {agreements.length > 0 && (
              <Panel title="Your agreements" description="Payments go to the oldest installment first, fee before principal.">
                <ul className="space-y-3">{agreements.map((x) => <AgreementItem key={x.id} agreement={x} />)}</ul>
              </Panel>
            )}
          </div>
        );
      }}
    </Loadable>
  );
}

// ------------------------------------------------------------------------------------------------- assessment
function AssessmentPanel({ a }: { a: Assessment }) {
  const { basePath } = useCenter();
  const r = a.ranking;
  const b = a.limitBasis;
  return (
    <Panel title="Can I get one?"
      description="Based on your verified earnings and repayment record. A person reviews every application."
      actions={<Badge variant={a.eligible ? "success" : "secondary"}>{a.eligible ? "You can apply" : "Not available yet"}</Badge>}>
      {a.reasons.length > 0 && (
        <div className="space-y-1.5 rounded-lg border bg-muted/40 p-3 text-sm">
          <p className="font-medium">What is needed first</p>
          <ul className="list-disc space-y-1 pl-5">{a.reasons.map((x) => <li key={x}>{x}</li>)}</ul>
          {a.verificationLevel < 2 && <StepLink href={`${basePath}/verification`}>Open verification</StepLink>}
        </div>
      )}
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="space-y-3">
          <div className="flex items-baseline justify-between gap-2">
            <h4 className="text-sm font-semibold">Reliability Ranking</h4>
            <p className="text-sm"><span className="text-lg font-semibold">{r.tier}</span> <span className="text-muted-foreground">· {r.label} · {r.points} of 100</span></p>
          </div>
          <p className="text-xs text-muted-foreground">Only used for Safety Net advances. Each part shows the fact behind it.</p>
          <ul className="space-y-2.5">
            {r.components.map((c) => (
              <li key={c.code} className="space-y-1 text-sm">
                <div className="flex justify-between gap-2"><span>{c.label}</span><span className="tabular-nums text-muted-foreground">{c.points} / {c.max}</span></div>
                <Progress value={(c.points / c.max) * 100} className="h-1.5" />
                <p className="text-xs text-muted-foreground">{c.reason}</p>
              </li>
            ))}
          </ul>
        </div>
        <div className="space-y-3">
          <h4 className="text-sm font-semibold">How your limit is worked out</h4>
          <p className="text-xs text-muted-foreground">Your limit is the lowest of these, rounded down to $50.</p>
          <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1.5 text-sm">
            <Row label={`Average monthly income × ${pct(b.multiplierBps)}`}>{usd(b.byIncomeCents)}</Row>
            <Row label="30% of your last 12 months' income">{usd(b.byAffordabilityCents)}</Row>
            <Row label="Most any member can get">{usd(b.productMaxCents)}</Row>
            <Row label="Most the lending capital allows per member">{usd(b.facilityCapCents)}</Row>
            <Row label={<span className="inline-flex items-center gap-1 font-medium text-foreground">Your limit <DemoTag /></span>}>{usd(a.limitCents)}</Row>
          </dl>
          <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1.5 border-t pt-3 text-sm">
            <Row label="Up to">{a.maxInstallments ? `${a.maxInstallments} installments` : "—"}</Row>
            <Row label="First installment">{a.deferralDays.join(", ")} days after you accept</Row>
            <Row label="Advances repaid">{a.repayment.repaid}</Row>
            <Row label="Late now">{a.repayment.lateNow}</Row>
            <Row label="Defaults">{a.repayment.defaulted}</Row>
          </dl>
          {a.manualReview && <Note>Something in your record needs a closer look, so two reviewers will decide.</Note>}
          {a.signals.length > 0 && (
            <div className="space-y-1 text-sm">
              <h5 className="font-medium">Things a reviewer will check</h5>
              <ul className="space-y-1">
                {a.signals.map((s) => (
                  <li key={s.code} className="flex items-start gap-2">
                    <Badge variant={s.severity === "low" ? "secondary" : s.severity === "medium" ? "warning" : "destructive"}>{s.severity}</Badge>
                    <span>{s.label}: <span className="text-muted-foreground">{s.detail}</span></span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </Panel>
  );
}

function EarningsPanel({ a }: { a: Assessment }) {
  const s = a.earnings.summary;
  const months = a.earnings.months.slice(-12);
  const excluded = (Object.keys(EXCLUDED_LABELS) as (keyof Excluded)[]).filter((k) => a.earnings.excluded[k] > 0);
  return (
    <Panel title="Your verified earnings" description={`Only income AutoGig can verify counts. As of ${day(a.earnings.asOf)}.`}>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm sm:grid-cols-4 sm:gap-x-8">
        <Row label="Last 12 months">{usd(s.total12Cents)}</Row>
        <Row label="Average a month">{usd(s.avgMonthly12Cents)}</Row>
        <Row label="Months with income">{s.monthsWithIncome12} of 12</Row>
        <Row label="Last income">{s.lastIncomeMonth ? monthLabel(s.lastIncomeMonth) : "None yet"}</Row>
        <Row label="Months since then">{s.monthsSinceLastIncome ?? "—"}</Row>
        <Row label="Verified payments">{s.items12}</Row>
      </dl>
      <div>
        <h4 className="text-sm font-semibold">Left out, and why</h4>
        {excluded.length === 0 ? <p className="text-sm text-muted-foreground">Nothing was left out.</p> : (
          <ul className="mt-1 space-y-1 text-sm">
            {excluded.map((k) => (
              <li key={k}><span className="font-medium">{EXCLUDED_LABELS[k].label}: {usd(a.earnings.excluded[k])}.</span> <span className="text-muted-foreground">{EXCLUDED_LABELS[k].why}</span></li>
            ))}
          </ul>
        )}
      </div>
      <details className="text-sm">
        <summary className="cursor-pointer font-medium">Month by month</summary>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full min-w-[480px] text-left text-xs">
            <caption className="sr-only">Verified income for the last 12 months, by source</caption>
            <thead className="text-muted-foreground">
              <tr>
                <th scope="col" className="py-1 font-medium">Month</th>
                <th scope="col" className="py-1 text-right font-medium">Marketplace orders</th>
                <th scope="col" className="py-1 text-right font-medium">Card payments</th>
                <th scope="col" className="py-1 text-right font-medium">Pool milestones</th>
                <th scope="col" className="py-1 text-right font-medium">Total</th>
              </tr>
            </thead>
            <tbody>
              {months.map((m) => (
                <tr key={m.month} className="border-t">
                  <th scope="row" className="py-1 font-normal">{monthLabel(m.month)}</th>
                  <td className="py-1 text-right tabular-nums">{usd(m.platformOrders)}</td>
                  <td className="py-1 text-right tabular-nums">{usd(m.cardPayments)}</td>
                  <td className="py-1 text-right tabular-nums">{usd(m.poolPaid)}</td>
                  <td className="py-1 text-right font-medium tabular-nums">{usd(m.total)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <ul className="mt-2 space-y-0.5 text-xs text-muted-foreground">
          {Object.entries(a.earnings.sources).map(([k, v]) => <li key={k}>{v}.</li>)}
        </ul>
      </details>
    </Panel>
  );
}

// ------------------------------------------------------------------------------------------------- calculator and apply
type QuoteState = { params: string; data: AdvanceQuoteResponse | null; error: string };

/** The server's quote for the numbers on screen, fetched shortly after the member stops typing. */
function useAdvanceQuote(amountCents: number | null, installments: number, firstDueDays: number) {
  const params = `${amountCents}:${installments}:${firstDueDays}`;
  const [state, setState] = React.useState<QuoteState>({ params: "", data: null, error: "" });
  React.useEffect(() => {
    if (!API_URL || amountCents === null) return;
    let cancelled = false;
    const timer = setTimeout(() => {
      void apiCall<AdvanceQuoteResponse>(`${BASE}/advances/quote`, { amountCents, installments, firstDueDays }).then((res) => {
        if (cancelled) return;
        if (!res) setState({ params, data: null, error: "Can't reach the server." });
        else if (res.status >= 400) setState({ params, data: null, error: describe(res.data, res.status) });
        else setState({ params, data: res.data, error: "" });
      });
    }, 300);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [params, amountCents, installments, firstDueDays]);
  return { ...state, current: state.params === params };
}

function CalculatorPanel({ a, blocked }: { a: Assessment; blocked: string }) {
  const maxInstallments = Math.max(1, a.maxInstallments || 6);
  const [amount, setAmount] = React.useState(() => String((a.limitCents >= MIN_ADVANCE ? Math.min(a.limitCents, 100_000) : 100_000) / 100));
  const [installments, setInstallments] = React.useState(String(Math.min(3, maxInstallments)));
  const [firstDue, setFirstDue] = React.useState(String(a.deferralDays[0] ?? 30));
  const cents = parseCents(amount);
  const quote = useAdvanceQuote(cents, Number(installments), Number(firstDue));
  const inRange = cents !== null && cents >= MIN_ADVANCE && cents <= a.limitCents;
  return (
    <Panel title="Work out the cost" description="Every number below comes from the same rules a reviewer uses. Nothing is applied for until you press Apply.">
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Amount (USD)" htmlFor="adv-amount" hint={a.limitCents ? `${usd(MIN_ADVANCE)} to ${usd(a.limitCents)}` : `From ${usd(MIN_ADVANCE)}`}>
          <Input id="adv-amount" inputMode="decimal" value={amount} aria-invalid={cents === null} aria-describedby="adv-amount-hint"
            onChange={(e) => setAmount(e.target.value)} />
        </Field>
        <Field label="Installments" htmlFor="adv-installments">
          <Select id="adv-installments" value={installments} onChange={(e) => setInstallments(e.target.value)}>
            {Array.from({ length: maxInstallments }, (_, i) => <option key={i + 1} value={i + 1}>{i + 1}</option>)}
          </Select>
        </Field>
        <Field label="First installment due" htmlFor="adv-first">
          <Select id="adv-first" value={firstDue} onChange={(e) => setFirstDue(e.target.value)}>
            {a.deferralDays.map((d) => <option key={d} value={d}>{d} days after you accept</option>)}
          </Select>
        </Field>
      </div>
      <div aria-live="polite">
        {cents === null ? <p className="text-sm text-muted-foreground">Enter an amount to see the cost.</p>
          : !quote.current ? <p role="status" className="text-sm text-muted-foreground">Working it out…</p>
          : quote.error ? <ErrorText>{quote.error}</ErrorText>
          : quote.data && <QuoteBreakdown q={quote.data.quote} />}
      </div>
      {cents !== null && a.limitCents > 0 && cents > a.limitCents && <p className="text-sm text-warning">That is above your limit of {usd(a.limitCents)}.</p>}
      {!a.eligible ? <p className="text-sm text-muted-foreground">This is an illustration: you can't apply yet.</p>
        : blocked ? <p className="text-sm text-muted-foreground">{blocked}</p>
        : <ApplyForm amountCents={inRange ? cents : null} installments={Number(installments)} firstDueDays={Number(firstDue)} />}
    </Panel>
  );
}

function QuoteBreakdown({ q }: { q: AdvanceQuote }) {
  return (
    <div className="grid gap-4 rounded-lg border p-3 text-sm md:grid-cols-2">
      <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1.5">
        <Row label="You get">{usd(q.amountCents)}</Row>
        <Row label={`Flat fee (${pct(q.feeBps)}, charged once)`}>{usd(q.feeCents)}</Row>
        <Row label={<span className="inline-flex items-center gap-1 font-medium text-foreground">Total you repay <DemoTag /></span>}>{usd(q.totalCents)}</Row>
      </dl>
      <div>
        <p className="mb-1 font-medium">Installments</p>
        <ol className="space-y-0.5 tabular-nums">
          {q.installmentCents.map((c, i) => (
            <li key={i} className="flex justify-between gap-2">
              <span className="text-muted-foreground">{i + 1}. {q.firstDueDays + q.everyDays * i} days after you accept</span><span>{usd(c)}</span>
            </li>
          ))}
        </ol>
      </div>
      <ul className="list-disc space-y-0.5 pl-5 text-xs text-muted-foreground md:col-span-2">
        <li>{q.lateFeeCents === 0 ? "No late fees and no interest." : `A late fee of ${usd(q.lateFeeCents)} applies.`}</li>
        <li>{q.earlyRepaymentCostCents === 0 ? "Repaying early costs nothing extra." : `Repaying early costs ${usd(q.earlyRepaymentCostCents)}.`}</li>
        {q.extensionsAllowed > 0 && <li>You can move every unpaid installment {q.extensionDays} days later once, at no cost.</li>}
        <li>A missed installment makes the agreement late. {q.defaultAfterDays} days after a missed installment it is in default, and new advances stop.</li>
      </ul>
    </div>
  );
}

function ApplyForm({ amountCents, installments, firstDueDays }: { amountCents: number | null; installments: number; firstDueDays: number }) {
  const { run, busy, error } = useAct();
  const [key, renew] = useIntentKey();
  const [reason, setReason] = React.useState("");
  const apply = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await run(`${BASE}/advances`, { amountCents, installments, firstDueDays, reason: reason.trim(), idempotencyKey: key });
    if (res.ok) { renew(); setReason(""); }
  };
  return (
    <form onSubmit={(e) => void apply(e)} className="space-y-3 border-t pt-4" aria-label="Apply for a Safety Net advance">
      <Field label="What is it for? (optional)" htmlFor="adv-reason" hint="A sentence is enough. Don't include bank or ID numbers.">
        <Textarea id="adv-reason" rows={2} maxLength={500} value={reason} aria-describedby="adv-reason-hint" onChange={(e) => setReason(e.target.value)} />
      </Field>
      <ErrorText>{error}</ErrorText>
      <BusyButton type="submit" busy={busy} disabled={amountCents === null}>Apply for this advance</BusyButton>
      {amountCents === null && <p className="text-xs text-muted-foreground">Choose an amount within your limit to apply.</p>}
    </form>
  );
}

// ------------------------------------------------------------------------------------------------- applications
function ApplicationItem({ app }: { app: AdvanceApplication }) {
  const act = useAct();
  const label = ADVANCE_APP_LABELS[app.status] ?? { label: app.status, variant: "secondary" as const };
  const path = `${BASE}/advances/${encodeURIComponent(app.id)}`;
  return (
    <li className="space-y-2 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-medium">Asked for {usd(app.requestedCents)}</p>
          <p className="text-muted-foreground">{day(app.createdAt)} · {app.description}</p>
        </div>
        <Badge variant={label.variant}>{label.label}</Badge>
      </div>
      {app.decision?.note && app.status !== "offered" && <p className="text-muted-foreground">{app.decision.note}</p>}
      {app.status === "offered" && app.offer && <OfferBox app={app} />}
      {app.status === "submitted" && (
        <BusyButton size="sm" variant="ghost" busy={act.busy} onClick={() => void act.run(`${path}/withdraw`)}>Withdraw application</BusyButton>
      )}
      <ErrorText>{act.error}</ErrorText>
    </li>
  );
}

function OfferBox({ app }: { app: AdvanceApplication }) {
  const accept = useAct();
  const decline = useAct();
  const [agree, setAgree] = React.useState(false);
  const o = app.offer!;
  const path = `${BASE}/advances/${encodeURIComponent(app.id)}`;
  const agreeId = `adv-agree-${app.id}`;
  return (
    <div className="space-y-3 rounded-lg border bg-muted/30 p-3">
      <div className="flex items-center justify-between gap-2"><p className="font-medium">Your offer</p><DemoTag /></div>
      <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1">
        <Row label="You get">{usd(o.principalCents)}</Row>
        <Row label={`Flat fee (${pct(o.feeBps)})`}>{usd(o.feeTotalCents)}</Row>
        <Row label="Total you repay">{usd(o.totalRepayableCents)}</Row>
        <Row label="Installments">{o.installments}, every {o.installmentDays} days</Row>
        <Row label="First one due">{o.firstDueDays ?? o.installmentDays} days after you accept</Row>
        <Row label="Accept by">{day(o.expiresAt)}</Row>
      </dl>
      <label htmlFor={agreeId} className="flex items-start gap-2">
        <Checkbox id={agreeId} checked={agree} onCheckedChange={setAgree} className="mt-0.5" />
        <span>I have read the Safety Net advance terms. I will repay {usd(o.totalRepayableCents)}; this is not insurance or a grant.</span>
      </label>
      <div className="flex flex-wrap gap-2">
        <BusyButton size="sm" busy={accept.busy} disabled={!agree || decline.busy} onClick={() => void accept.run(`${path}/accept`, { acceptTerms: agree })}>Accept offer</BusyButton>
        <BusyButton size="sm" variant="ghost" busy={decline.busy} disabled={accept.busy} onClick={() => void decline.run(`${path}/decline`)}>Decline offer</BusyButton>
      </div>
      <ErrorText>{accept.error || decline.error}</ErrorText>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------- agreements
function AgreementItem({ agreement: g }: { agreement: AdvanceAgreement }) {
  const label = AGREEMENT_LABELS[g.status];
  const open = g.status === "active" || g.status === "late";
  const owed = agreementOpen(g);
  return (
    <li className="space-y-3 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-medium">{usd(g.principalCents)} advance + {usd(g.feeTotalCents)} fee</p>
          <p className="text-muted-foreground">Accepted {day(g.acceptedAt)} · still owed {usd(owed)} <DemoTag className="align-middle" /></p>
        </div>
        <Badge variant={label.variant}>{label.label}</Badge>
      </div>
      {g.status === "defaulted" && <p className="text-destructive">In default: new Safety Net advances are closed to you.</p>}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[400px] text-left text-xs">
          <caption className="sr-only">Repayment schedule</caption>
          <thead className="text-muted-foreground">
            <tr><th scope="col" className="py-1 font-medium">#</th><th scope="col" className="py-1 font-medium">Due</th>
              <th scope="col" className="py-1 text-right font-medium">Amount</th><th scope="col" className="py-1 text-right font-medium">Left</th></tr>
          </thead>
          <tbody>
            {g.schedule.map((i) => {
              const left = installmentOpen(i);
              return (
                <tr key={i.n} className="border-t">
                  <td className="py-1">{i.n}</td><td className="py-1">{day(i.dueAt)}</td>
                  <td className="py-1 text-right tabular-nums">{usd(i.principalCents + i.feeCents)}</td>
                  <td className="py-1 text-right tabular-nums">{left === 0 ? "Paid" : usd(left)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {g.repayments.length > 0 && (
        <p className="text-xs text-muted-foreground">Repayments: {g.repayments.map((r) => `${usd(r.amountCents)} on ${day(r.at)}`).join(" · ")}</p>
      )}
      {open && <AgreementActions agreement={g} owed={owed} />}
    </li>
  );
}

function AgreementActions({ agreement: g, owed }: { agreement: AdvanceAgreement; owed: number }) {
  const repay = useAct();
  const extend = useAct();
  const [key, renew] = useIntentKey();
  const [amount, setAmount] = React.useState(() => String(owed / 100));
  const [extending, setExtending] = React.useState(false);
  const [reason, setReason] = React.useState("");
  const cents = parseCents(amount);
  const ok = cents !== null && cents <= owed;
  const used = g.extensions?.length ?? 0;
  const path = `${BASE}/advances/agreements/${encodeURIComponent(g.id)}`;
  return (
    <div className="space-y-3 border-t pt-3">
      <form className="flex flex-wrap items-end gap-2" aria-label="Repay"
        onSubmit={async (e) => { e.preventDefault(); const r = await repay.run(`${path}/repay`, { amountCents: cents, idempotencyKey: key }); if (r.ok) renew(); }}>
        <Field label="Repay (USD)" htmlFor={`repay-${g.id}`} hint={`Up to ${usd(owed)}. Simulated: no real payment is taken.`}>
          <Input id={`repay-${g.id}`} inputMode="decimal" className="w-40" value={amount} aria-invalid={!ok}
            aria-describedby={`repay-${g.id}-hint`} onChange={(e) => setAmount(e.target.value)} />
        </Field>
        <BusyButton type="submit" size="sm" busy={repay.busy} disabled={!ok}>Repay</BusyButton>
      </form>
      <ErrorText>{repay.error}</ErrorText>
      {used < 1 ? (
        extending ? (
          <form className="space-y-2" aria-label="Move installments later"
            onSubmit={async (e) => { e.preventDefault(); const r = await extend.run(`${path}/extend`, { reason: reason.trim() }); if (r.ok) setExtending(false); }}>
            <Field label="Why do you need more time? (optional)" htmlFor={`extend-${g.id}`}>
              <Input id={`extend-${g.id}`} maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} />
            </Field>
            <div className="flex gap-2">
              <BusyButton type="submit" size="sm" busy={extend.busy}>Move unpaid installments 30 days later</BusyButton>
              <Button type="button" size="sm" variant="ghost" onClick={() => setExtending(false)}>Not now</Button>
            </div>
            <ErrorText>{extend.error}</ErrorText>
          </form>
        ) : (
          <Button size="sm" variant="outline" onClick={() => setExtending(true)}>Need more time? Extend once, free</Button>
        )
      ) : (
        <p className="text-xs text-muted-foreground">You have used the one free extension on this agreement.</p>
      )}
    </div>
  );
}
