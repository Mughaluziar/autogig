"use client";
import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { apiCall } from "@/lib/api";
import {
  RISK_LABEL, useProtectionGet, type ClientCheck, type Finding, type LinkCheck, type MessageCheck, type RecoveryGuide, type Risk, type Templates,
} from "@/lib/protection";
import { BusyButton, ErrorText, Field, Loadable, Note, OFFLINE, Panel, describe } from "./common";
import { TemplateItem } from "./legal";

const TOOLS = "/api/safety-tools";

/** A check against the free safety tools. They work for every signed-in account, whether or not the center is open. */
function useCheck<T>() {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  const [result, setResult] = React.useState<T | null>(null);
  const check = async (path: string, body: unknown) => {
    setBusy(true);
    setError("");
    const res = await apiCall<T>(`${TOOLS}/${path}`, body);
    setBusy(false);
    if (!res) return setError(OFFLINE);
    if (res.status >= 400) return setError(describe(res.data, res.status));
    setResult(res.data);
  };
  return { busy, error, result, check, reset: () => setResult(null) };
}

function Result({ risk, findings, notice, extra }: { risk: Risk; findings: Finding[]; notice: string; extra?: React.ReactNode }) {
  const label = RISK_LABEL[risk] ?? RISK_LABEL.none;
  return (
    <div role="status" className="space-y-2 rounded-lg border p-3 text-sm">
      <Badge variant={label.variant}>{label.label}</Badge>
      {findings.length > 0 && (
        <ul className="space-y-1.5">
          {findings.map((f, i) => (
            <li key={`${f.code}-${i}`}>
              <span className="font-medium">{f.label}</span> <span className="text-xs uppercase text-muted-foreground">({f.severity})</span>
              {f.why && <p className="text-muted-foreground">{f.why}</p>}
            </li>
          ))}
        </ul>
      )}
      {extra}
      <p className="text-xs text-muted-foreground">{notice}</p>
    </div>
  );
}

export function MessageChecker() {
  const c = useCheck<MessageCheck>();
  const [text, setText] = React.useState("");
  return (
    <form className="space-y-3" aria-label="Check a message" onSubmit={(e) => { e.preventDefault(); void c.check("check-message", { text }); }}>
      <Field label="Paste a message from a client" htmlFor="tool-message" hint="Checked in memory and never stored.">
        <Textarea id="tool-message" rows={4} maxLength={5000} value={text} aria-describedby="tool-message-hint"
          onChange={(e) => { setText(e.target.value); c.reset(); }} />
      </Field>
      <ErrorText>{c.error}</ErrorText>
      <BusyButton type="submit" size="sm" busy={c.busy} disabled={!text.trim()}>Check message</BusyButton>
      {c.result && <Result risk={c.result.risk} findings={c.result.findings} notice={c.result.notice}
        extra={c.result.links.length > 0 && <p className="text-xs text-muted-foreground">Links checked: {c.result.links.map((l) => l.host || "unreadable").join(", ")}</p>} />}
    </form>
  );
}

export function LinkChecker() {
  const c = useCheck<LinkCheck>();
  const [url, setUrl] = React.useState("");
  return (
    <form className="space-y-3" aria-label="Check a link" onSubmit={(e) => { e.preventDefault(); void c.check("check-link", { url }); }}>
      <Field label="Link to check" htmlFor="tool-link" hint="Don't open it first. Paste it here.">
        <Input id="tool-link" inputMode="url" maxLength={2000} value={url} placeholder="https://…" aria-describedby="tool-link-hint"
          onChange={(e) => { setUrl(e.target.value); c.reset(); }} />
      </Field>
      <ErrorText>{c.error}</ErrorText>
      <BusyButton type="submit" size="sm" busy={c.busy} disabled={!url.trim()}>Check link</BusyButton>
      {c.result && <Result risk={c.result.risk} findings={c.result.findings} notice={c.result.notice}
        extra={c.result.host && <p className="text-xs">Goes to <span className="font-mono">{c.result.host}</span></p>} />}
    </form>
  );
}

export function ClientChecker() {
  const c = useCheck<ClientCheck>();
  const [f, setF] = React.useState({ email: "", company: "", website: "", message: "", paysOutsidePlatform: false, paidTestTask: false });
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => { setF((x) => ({ ...x, [k]: v })); c.reset(); };
  const empty = !f.email && !f.company && !f.website && !f.message && !f.paysOutsidePlatform && !f.paidTestTask;
  return (
    <form className="space-y-3" aria-label="Check a new client" onSubmit={(e) => { e.preventDefault(); void c.check("check-client", f); }}>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Their email" htmlFor="tool-c-email"><Input id="tool-c-email" type="email" maxLength={200} value={f.email} onChange={(e) => set("email", e.target.value)} /></Field>
        <Field label="Company they name" htmlFor="tool-c-company"><Input id="tool-c-company" maxLength={120} value={f.company} onChange={(e) => set("company", e.target.value)} /></Field>
        <Field label="Their website" htmlFor="tool-c-site"><Input id="tool-c-site" inputMode="url" maxLength={500} value={f.website} onChange={(e) => set("website", e.target.value)} /></Field>
      </div>
      <Field label="What they asked for (optional)" htmlFor="tool-c-message">
        <Textarea id="tool-c-message" rows={2} maxLength={5000} value={f.message} onChange={(e) => set("message", e.target.value)} />
      </Field>
      <div className="flex flex-col gap-2 text-sm sm:flex-row sm:gap-6">
        <label htmlFor="tool-c-outside" className="flex items-center gap-2"><Checkbox id="tool-c-outside" checked={f.paysOutsidePlatform} onCheckedChange={(v) => set("paysOutsidePlatform", v)} />They want to pay outside the platform</label>
        <label htmlFor="tool-c-test" className="flex items-center gap-2"><Checkbox id="tool-c-test" checked={f.paidTestTask} onCheckedChange={(v) => set("paidTestTask", v)} />They want me to pay for a test or onboarding</label>
      </div>
      <ErrorText>{c.error}</ErrorText>
      <BusyButton type="submit" size="sm" busy={c.busy} disabled={empty}>Check client</BusyButton>
      {c.result && <Result risk={c.result.risk} findings={c.result.findings} notice={c.result.notice} />}
    </form>
  );
}

/** The three checkers side by side (stacked on small screens). */
export function Checkers() {
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Panel title="Is this message a scam?"><MessageChecker /></Panel>
      <Panel title="Is this link safe to open?"><LinkChecker /></Panel>
      <Panel title="Check a new client" className="lg:col-span-2"><ClientChecker /></Panel>
    </div>
  );
}

export function RecoverySteps() {
  const res = useProtectionGet<RecoveryGuide>(`${TOOLS}/recovery`);
  return (
    <Panel title="If something already happened" description="Step-by-step recovery for the most common incidents.">
      <Loadable resource={res} what="recovery steps">
        {(guides) => (
          <ul className="space-y-2">
            {guides.map((g) => (
              <li key={g.id}>
                <details className="rounded-lg border px-3 py-2 text-sm">
                  <summary className="cursor-pointer font-medium">{g.label}</summary>
                  <ol className="mt-2 list-decimal space-y-1 pl-5">{g.steps.map((s) => <li key={s}>{s}</li>)}</ol>
                </details>
              </li>
            ))}
          </ul>
        )}
      </Loadable>
    </Panel>
  );
}

/** Shown when the center itself is off or not open to the account: the free tools never are. */
export function FreeSafetyTools({ intro }: { intro: string }) {
  const templates = useProtectionGet<Templates>(`${TOOLS}/templates`);
  return (
    <section aria-labelledby="free-safety-tools" className="space-y-5">
      <div>
        <h2 id="free-safety-tools" className="text-lg font-semibold">Free safety tools</h2>
        <p className="text-sm text-muted-foreground">{intro}</p>
      </div>
      <Checkers />
      <RecoverySteps />
      <Panel title="Contract templates">
        <Loadable resource={templates} what="templates">
          {(t) => (
            <>
              <Note tone="warn">{t.notice}</Note>
              <ul className="space-y-2">{t.templates.map((x) => <TemplateItem key={x.id} label={x.label} body={x.body} />)}</ul>
            </>
          )}
        </Loadable>
      </Panel>
    </section>
  );
}
