"use client";
import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { usd, pct } from "@/lib/capital";
import { BASE, day, useProtectionGet, type Retirement } from "@/lib/protection";
import { BusyButton, DemoTag, ErrorText, Loadable, Note, Panel, useAct, useCenter, useIntentKey } from "./common";

export function RetirementSection() {
  const { version } = useCenter();
  const res = useProtectionGet<Retirement>(`${BASE}/retirement`, version);
  return (
    <Loadable resource={res} what="retirement planning">
      {(r) => {
        const linked = new Set(r.links.map((l) => l.accountType));
        const label = new Map(r.accountTypes.map((t) => [t.id, t.label]));
        return (
          <div className="space-y-5">
            <Note>{r.notice}</Note>
            <Panel title="What setting money aside could look like"
              description={`From your verified income: about ${usd(r.avgMonthlyIncomeCents)} a month on average over the last 12 months.`}
              actions={<DemoTag />}>
              {r.avgMonthlyIncomeCents === 0 ? <p className="text-sm text-muted-foreground">No verified income yet, so there is nothing to illustrate.</p> : (
                <div className="grid gap-3 sm:grid-cols-3">
                  {r.plan.map((p) => (
                    <div key={p.rateBps} className="rounded-lg border p-3 text-sm">
                      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{pct(p.rateBps)} of income</p>
                      <p className="mt-1 text-xl font-semibold tabular-nums">{usd(p.monthlyCents)}<span className="text-sm font-normal text-muted-foreground"> / month</span></p>
                      <p className="text-xs text-muted-foreground">{usd(p.yearlyCents)} a year, before any limits or tax rules.</p>
                    </div>
                  ))}
                </div>
              )}
            </Panel>
            <Panel title="Account types" description={`Opened and held at ${r.provider.name}, not at AutoGig. Contributions go from you to the provider.`}>
              <ul className="grid gap-3 sm:grid-cols-2">
                {r.accountTypes.map((t) => <AccountType key={t.id} id={t.id} label={t.label} about={t.about} linked={linked.has(t.id)} />)}
              </ul>
            </Panel>
            <Panel title="Linked accounts">
              {r.links.length === 0 ? <p className="text-sm text-muted-foreground">No accounts linked yet.</p> : (
                <ul className="space-y-2">{r.links.map((l) => <LinkedItem key={l.id} id={l.id} label={label.get(l.accountType) ?? l.accountType} reference={l.reference} since={l.createdAt} status={l.status} />)}</ul>
              )}
            </Panel>
          </div>
        );
      }}
    </Loadable>
  );
}

function AccountType({ id, label, about, linked }: { id: string; label: string; about: string; linked: boolean }) {
  const { run, busy, error } = useAct();
  const [key, renew] = useIntentKey();
  return (
    <li className="space-y-2 rounded-lg border p-3 text-sm">
      <div className="flex items-start justify-between gap-2">
        <p className="font-medium">{label}</p>
        {linked && <Badge variant="success">Linked</Badge>}
      </div>
      <p className="text-muted-foreground">{about}</p>
      {!linked && (
        <BusyButton size="sm" variant="outline" busy={busy}
          onClick={async () => { const r = await run(`${BASE}/retirement/links`, { accountType: id, idempotencyKey: key }); if (r.ok) renew(); }}>
          Link a {label}
        </BusyButton>
      )}
      <ErrorText>{error}</ErrorText>
    </li>
  );
}

function LinkedItem({ id, label, reference, since, status }: { id: string; label: string; reference: string; since: string; status: string | null }) {
  const { run, busy, error } = useAct();
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-sm">
      <div>
        <p className="font-medium">{label}</p>
        <p className="text-muted-foreground">Reference {reference} · linked {day(since)}{status ? ` · ${status.replace(/_/g, " ")}` : ""}</p>
      </div>
      <BusyButton size="sm" variant="ghost" busy={busy} onClick={() => void run(`${BASE}/retirement/links/${encodeURIComponent(id)}`, undefined, "DELETE")}>Unlink</BusyButton>
      <ErrorText>{error}</ErrorText>
    </li>
  );
}
