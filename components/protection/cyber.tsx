"use client";
import * as React from "react";
import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { usd } from "@/lib/capital";
import { BASE, day, parseCents, useProtectionGet, type Cyber, type Incident } from "@/lib/protection";
import { BusyButton, ErrorText, Field, Loadable, Panel, StepLink, useAct, useCenter, useIntentKey } from "./common";
import { Checkers, RecoverySteps } from "./safety-tools";

export function CyberSection() {
  const { version } = useCenter();
  const res = useProtectionGet<Cyber>(`${BASE}/cyber`, version);
  return (
    <div className="space-y-5">
      <p className="text-sm text-muted-foreground">
        The checks, recovery steps and incident tracker are free on every plan. They look for common warning signs: a clean result
        doesn't mean something is safe.
      </p>
      <Checkers />
      <Loadable resource={res} what="your security incidents">
        {(c) => (
          <>
            <IncidentsPanel cyber={c} />
            <MonitoringPanel monitoring={c.monitoring} />
          </>
        )}
      </Loadable>
      <RecoverySteps />
      <p className="text-sm">
        Want insurance for cyber losses? <StepLink href="#insurance">Compare cyber liability plans</StepLink>.
      </p>
    </div>
  );
}

function IncidentsPanel({ cyber }: { cyber: Cyber }) {
  const open = cyber.incidents.filter((i) => i.status === "open");
  const closed = cyber.incidents.filter((i) => i.status !== "open");
  return (
    <Panel title="Report a security incident" description="Get a recovery checklist and track it until you're done.">
      <ReportForm kinds={cyber.incidentKinds} />
      {open.length > 0 && <ul className="space-y-3">{open.map((i) => <IncidentItem key={i.id} incident={i} />)}</ul>}
      {closed.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-muted-foreground">Resolved incidents ({closed.length})</summary>
          <ul className="mt-2 space-y-3">{closed.map((i) => <IncidentItem key={i.id} incident={i} />)}</ul>
        </details>
      )}
    </Panel>
  );
}

function ReportForm({ kinds }: { kinds: Cyber["incidentKinds"] }) {
  const { run, busy, error } = useAct();
  const [kind, setKind] = React.useState(kinds[0]?.id ?? "");
  const [description, setDescription] = React.useState("");
  const [lost, setLost] = React.useState("0");
  const cents = parseCents(lost, { allowZero: true });
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await run(`${BASE}/cyber/incidents`, { kind, description: description.trim(), lostCents: cents });
    if (res.ok) { setDescription(""); setLost("0"); }
  };
  return (
    <form onSubmit={(e) => void submit(e)} className="space-y-3" aria-label="Report a security incident">
      <div className="grid gap-3 sm:grid-cols-[2fr_1fr]">
        <Field label="What happened" htmlFor="inc-kind">
          <Select id="inc-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
            {kinds.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
          </Select>
        </Field>
        <Field label="Money lost (USD)" htmlFor="inc-lost" hint="0 if none.">
          <Input id="inc-lost" inputMode="decimal" value={lost} aria-invalid={cents === null} aria-describedby="inc-lost-hint" onChange={(e) => setLost(e.target.value)} />
        </Field>
      </div>
      <Field label="Details (optional)" htmlFor="inc-desc" hint="Don't paste passwords or codes.">
        <Textarea id="inc-desc" rows={2} maxLength={1000} value={description} aria-describedby="inc-desc-hint" onChange={(e) => setDescription(e.target.value)} />
      </Field>
      <ErrorText>{error}</ErrorText>
      <BusyButton type="submit" size="sm" busy={busy} disabled={!kind || cents === null}>Report and get a checklist</BusyButton>
    </form>
  );
}

function IncidentItem({ incident: i }: { incident: Incident }) {
  const step = useAct();
  const resolve = useAct();
  const open = i.status === "open";
  const path = `${BASE}/cyber/incidents/${encodeURIComponent(i.id)}`;
  const done = i.steps.filter((s) => s.done).length;
  return (
    <li className="space-y-2 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-medium">{i.kindLabel}</p>
          <p className="text-muted-foreground">{day(i.createdAt)}{i.lostCents > 0 && ` · ${usd(i.lostCents)} lost`} · {done} of {i.steps.length} steps done</p>
        </div>
        <Badge variant={open ? "warning" : "success"}>{open ? "Open" : `Resolved ${day(i.resolvedAt)}`}</Badge>
      </div>
      {i.description && <p className="text-muted-foreground">{i.description}</p>}
      <fieldset disabled={!open || step.busy}>
        <legend className="sr-only">Recovery steps for {i.kindLabel}</legend>
        <ol className="space-y-1.5">
          {i.steps.map((s) => {
            const id = `step-${i.id}-${s.n}`;
            return (
              <li key={s.n} className="flex items-start gap-2">
                <Checkbox id={id} checked={s.done} className="mt-0.5"
                  onCheckedChange={(v) => { if (open && !step.busy) void step.run(path, { step: s.n, done: v }, "PATCH"); }} />
                <label htmlFor={id} className={s.done ? "text-muted-foreground line-through" : ""}>{s.text}</label>
              </li>
            );
          })}
        </ol>
      </fieldset>
      {i.assistanceSuggested && open && (
        <p>You lost money: you can <StepLink href="#emergency">ask for emergency assistance (fraud recovery)</StepLink>.</p>
      )}
      {open && <BusyButton size="sm" variant="outline" busy={resolve.busy} onClick={() => void resolve.run(path, { resolve: true }, "PATCH")}>Mark resolved</BusyButton>}
      <ErrorText>{step.error || resolve.error}</ErrorText>
    </li>
  );
}

function MonitoringPanel({ monitoring: m }: { monitoring: Cyber["monitoring"] }) {
  const { basePath } = useCenter();
  const start = useAct();
  const stop = useAct();
  const [key, renew] = useIntentKey();
  const upgrade = !m.available || start.status === 402;
  return (
    <Panel title="Identity monitoring" description="A protection partner watches for signs your details are misused and alerts you here. It can't prevent every misuse."
      actions={<Badge variant={m.enrolled ? "success" : "secondary"}>{m.enrolled ? "On" : "Off"}</Badge>}>
      {m.enrolled ? (
        <div className="space-y-2 text-sm">
          <p>Monitoring since {day(m.since)}{m.partner && ` with ${m.partner.replace(/_/g, " ")}`}. Alerts appear on the Overview.</p>
          <BusyButton size="sm" variant="ghost" busy={stop.busy} onClick={() => void stop.run(`${BASE}/cyber/monitoring`, undefined, "DELETE")}>Stop monitoring</BusyButton>
        </div>
      ) : upgrade ? (
        <div className="space-y-2 text-sm">
          <p>Identity monitoring comes with Plus and Pro. The free checks above stay available on every plan.</p>
          <Button size="sm" asChild><Link href={`${basePath}/billing`}>See plans</Link></Button>
        </div>
      ) : (
        <BusyButton size="sm" busy={start.busy} onClick={async () => { const r = await start.run(`${BASE}/cyber/monitoring`, { idempotencyKey: key }); if (r.ok) renew(); }}>
          Start monitoring
        </BusyButton>
      )}
      <ErrorText>{start.status === 402 ? "" : start.error || stop.error}</ErrorText>
    </Panel>
  );
}
