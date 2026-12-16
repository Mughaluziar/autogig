"use client";
import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { Stat } from "@/components/credit/common";
import { usd } from "@/lib/capital";
import { BASE, LEGAL_STATUS, day, useProtectionGet, type Legal, type LegalService, type Templates } from "@/lib/protection";
import { BusyButton, DemoTag, ErrorText, Field, Loadable, Note, Panel, useAct, useCenter, useIntentKey } from "./common";

export function LegalSection() {
  const { version } = useCenter();
  const res = useProtectionGet<Legal>(`${BASE}/legal`, version);
  return (
    <Loadable resource={res} what="legal protection">
      {(l) => {
        const left = Math.max(0, l.includedPerYear - l.usedThisYear);
        return (
          <div className="space-y-5">
            <Note title="AutoGig doesn't give legal advice">
              Consultations are with independent lawyers in {l.partner.name}. AutoGig is not a party to your matter.
            </Note>
            <div className="grid gap-3 sm:grid-cols-2">
              <Stat label="Included consultations left" value={`${left} of ${l.includedPerYear}`}
                hint={l.includedPerYear ? `${l.usedThisYear} used in the last 12 months.` : "Plus includes 1 a year and Pro 3."} />
              <Stat label="Member pricing" value={l.memberPricing ? "On" : "Off"}
                hint={l.memberPricing ? "The network's member pricing applies beyond included consultations." : "Comes with Plus and Pro."} />
            </div>
            <Panel title="Ask the legal network" description="A referral: the network's lawyers decide what they can help with and contact you to schedule." actions={<DemoTag />}>
              <ServiceTable services={l.services} left={left} />
              <RequestForm services={l.services} left={left} />
            </Panel>
            <Panel title="Your requests">
              {l.requests.length === 0 ? <p className="text-sm text-muted-foreground">No requests yet.</p> : (
                <ul className="space-y-2">
                  {l.requests.map((r) => {
                    const st = LEGAL_STATUS[r.status] ?? { label: r.status, variant: "secondary" as const };
                    return (
                      <li key={r.id} className="space-y-1 rounded-lg border p-3 text-sm">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <p className="font-medium">{r.serviceLabel}</p>
                          <Badge variant={st.variant}>{st.label}</Badge>
                        </div>
                        <p className="text-muted-foreground">{day(r.createdAt)} · reference {r.reference} · {r.included ? "Included in your plan" : r.memberPriceCents ? `${usd(r.memberPriceCents)} at the network` : "No charge"}</p>
                        <p>{r.summary}</p>
                        {r.nextStep && <p className="text-muted-foreground">Next: {r.nextStep}</p>}
                      </li>
                    );
                  })}
                </ul>
              )}
            </Panel>
            <TemplatesPanel />
          </div>
        );
      }}
    </Loadable>
  );
}

const priceText = (s: LegalService, left: number) =>
  s.listPriceCents === 0 ? "No charge" : left > 0 ? `Included (list price ${usd(s.listPriceCents)})` : usd(s.listPriceCents);

function ServiceTable({ services, left }: { services: LegalService[]; left: number }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[420px] text-left text-sm">
        <caption className="sr-only">Legal network services and prices</caption>
        <thead className="text-xs text-muted-foreground">
          <tr><th scope="col" className="py-1 font-medium">Service</th><th scope="col" className="py-1 text-right font-medium">Length</th>
            <th scope="col" className="py-1 text-right font-medium">Price</th></tr>
        </thead>
        <tbody>
          {services.map((s) => (
            <tr key={s.id} className="border-t">
              <th scope="row" className="py-1.5 font-normal">{s.label}</th>
              <td className="py-1.5 text-right tabular-nums text-muted-foreground">{s.minutes} min</td>
              <td className="py-1.5 text-right tabular-nums">{priceText(s, left)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-1 text-xs text-muted-foreground">List prices from the network. You see the price for your request before the network schedules it.</p>
    </div>
  );
}

function RequestForm({ services, left }: { services: LegalService[]; left: number }) {
  const { run, busy, error } = useAct();
  const [key, renew] = useIntentKey();
  const [service, setService] = React.useState(services[0]?.id ?? "");
  const [summary, setSummary] = React.useState("");
  const [sent, setSent] = React.useState(false);
  const chosen = services.find((s) => s.id === service);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSent(false);
    const res = await run(`${BASE}/legal/requests`, { service, summary: summary.trim(), idempotencyKey: key });
    if (res.ok) { renew(); setSummary(""); setSent(true); }
  };
  return (
    <form onSubmit={(e) => void submit(e)} className="space-y-4 border-t pt-4" aria-label="Legal network request">
      <Field label="Service" htmlFor="legal-service" hint={chosen ? `Price: ${priceText(chosen, left)}.` : undefined}>
        <Select id="legal-service" value={service} aria-describedby="legal-service-hint" onChange={(e) => setService(e.target.value)}>
          {services.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
        </Select>
      </Field>
      <Field label="What do you need help with?" htmlFor="legal-summary" hint="A sentence or two. Don't include passwords, ID numbers or bank details.">
        <Textarea id="legal-summary" rows={3} maxLength={600} value={summary} aria-describedby="legal-summary-hint" onChange={(e) => setSummary(e.target.value)} required />
      </Field>
      <ErrorText>{error}</ErrorText>
      {sent && <p role="status" className="text-sm text-success">Request sent to the network. They'll contact you to schedule.</p>}
      <BusyButton type="submit" busy={busy} disabled={!service || summary.trim().length < 10}>Send to the legal network</BusyButton>
    </form>
  );
}

/** Templates come from the free safety tools, so they work on every plan. */
function TemplatesPanel() {
  const { version } = useCenter();
  const res = useProtectionGet<Templates>("/api/safety-tools/templates", version);
  return (
    <Panel title="Contract templates" description="Free on every plan.">
      <Loadable resource={res} what="templates">
        {(t) => (
          <>
            <Note tone="warn">{t.notice}</Note>
            <ul className="space-y-2">{t.templates.map((x) => <TemplateItem key={x.id} label={x.label} body={x.body} />)}</ul>
          </>
        )}
      </Loadable>
    </Panel>
  );
}

export function TemplateItem({ label, body }: { label: string; body: string }) {
  const [copied, setCopied] = React.useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(body);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };
  return (
    <li>
      <details className="rounded-lg border px-3 py-2 text-sm">
        <summary className="cursor-pointer font-medium">{label}</summary>
        <pre className="mt-2 whitespace-pre-wrap rounded-md bg-muted/40 p-3 font-sans text-xs leading-relaxed">{body}</pre>
        <div className="mt-2 flex items-center gap-2">
          <Button size="sm" variant="outline" onClick={() => void copy()}>Copy text</Button>
          <span role="status" className="text-xs text-muted-foreground">{copied ? "Copied." : ""}</span>
        </div>
      </details>
    </li>
  );
}
