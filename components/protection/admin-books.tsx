"use client";
/** Staff console: partner statements, manual commissions, reconciliation issues, the protection ledger and partner calls. */
import * as React from "react";
import { FileUp, Plus } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { DataTable, type Column } from "@/components/dashboard/data-table";
import { SummaryBar } from "@/components/shared/summary-bar";
import { usd } from "@/lib/capital";
import {
  BASE, STATEMENT_MAX_BYTES, STATEMENT_RESULT, currentMonth, day, fileSize, parseCents, partnerLabel, useProtectionGet,
  type AdminPartner, type LedgerEntry, type PartnerCall, type PartnerStatement, type ReconcileIssue, type StatementIssue,
  type StatementLine,
} from "@/lib/protection";
import { BusyButton, ErrorText, Field, Loadable, Note, useAct, useCenter } from "./common";

type Can = { manage: boolean };
const SEVERITY_VARIANT: Record<string, "secondary" | "warning" | "destructive"> = { low: "secondary", medium: "warning", high: "destructive", critical: "destructive" };
const kindText = (k: string) => k.replace(/^statement_/, "").replace(/_/g, " ");
const time = (v: string) => {
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? v : d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
};

// ------------------------------------------------------------------------------------------------- reconciliation
/** The reconcile check's issues as one divided list; partner-statement issues name the statement and open it. */
export function ReconcileIssues({ issues }: { issues: ReconcileIssue[] }) {
  const [statement, setStatement] = React.useState<string | null>(null);
  const [filter, setFilter] = React.useState<"all" | "records" | "statements">("all");
  const fromStatements = issues.filter((i) => i.source === "partner_statement").length;
  const shown = issues.filter((i) => filter === "all" || (filter === "statements") === (i.source === "partner_statement"));
  return (
    <div className="space-y-2" data-testid="reconcile-issues">
      {fromStatements > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Select aria-label="Show issues from" className="h-8 w-auto" value={filter} onChange={(e) => setFilter(e.target.value as typeof filter)}>
            <option value="all">All issues ({issues.length})</option>
            <option value="records">Our records ({issues.length - fromStatements})</option>
            <option value="statements">Partner statements ({fromStatements})</option>
          </Select>
        </div>
      )}
      <ul className="divide-y rounded-lg border text-sm">
        {shown.map((i, n) => (
          <li key={`${i.kind}-${i.subject}-${n}`} className="space-y-0.5 px-3 py-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium capitalize">{i.kind.replace(/_/g, " ")}</span>
              <span className="flex items-center gap-1.5">
                {i.source === "partner_statement" && <Badge variant="outline">Statement</Badge>}
                <Badge variant={SEVERITY_VARIANT[i.severity] ?? "destructive"}>{i.severity}</Badge>
              </span>
            </div>
            <p className="text-muted-foreground">{i.detail}</p>
            <p className="flex flex-wrap items-center gap-x-2 font-mono text-xs text-muted-foreground">
              <span>{i.subject}</span>
              {i.source === "partner_statement" && i.statement && (
                <button type="button" className="font-sans text-primary underline-offset-4 hover:underline" onClick={() => setStatement(i.statement!)}>
                  {partnerLabel(i.partner ?? "")} {i.period}{i.line ? `, line ${i.line}` : ""}
                </button>
              )}
            </p>
          </li>
        ))}
      </ul>
      {statement && <StatementDialog statementId={statement} onClose={() => setStatement(null)} />}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------- statements
export function StatementsTab({ partners, can }: { partners: AdminPartner[]; can: Can }) {
  const { version } = useCenter();
  const [partner, setPartner] = React.useState("");
  const res = useProtectionGet<PartnerStatement[]>(`${BASE}/admin/statements${partner ? `?partner=${encodeURIComponent(partner)}` : ""}`, version);
  const [open, setOpen] = React.useState<string | null>(null);
  const [importing, setImporting] = React.useState(false);
  const columns: Column<PartnerStatement>[] = [
    { key: "statement", header: "Statement", render: (s) => <span><span className="font-medium">{partnerLabel(s.partner)}</span> <span className="tabular-nums text-muted-foreground">{s.period}</span></span> },
    { key: "lines", header: "Lines", className: "text-right", render: (s) => <span className="tabular-nums">{s.summary.lines}</span> },
    { key: "matched", header: "Matched", className: "text-right", render: (s) => <span className="tabular-nums">{s.summary.matched}</span> },
    { key: "issues", header: "Issues", className: "text-right", render: (s) => <span className={`tabular-nums ${s.summary.issues ? "text-warning" : ""}`}>{s.summary.issues}</span> },
    { key: "state", header: "State", render: (s) => <Badge variant={s.superseded ? "secondary" : "success"}>{s.superseded ? "Replaced" : "Current"}</Badge> },
    { key: "imported", header: "Imported", render: (s) => <span className="whitespace-nowrap">{day(s.createdAt)} · {s.format.toUpperCase()}</span> },
    { key: "open", header: "", className: "text-right", render: (s) => <Button size="sm" variant="ghost" onClick={(ev) => { ev.stopPropagation(); setOpen(s.id); }}>Open</Button> },
  ];
  return (
    <div className="space-y-4" data-testid="admin-statements">
      <Note>
        A partner&apos;s statement is evidence for a person to look at: importing one never changes a member&apos;s record. Every line is matched
        against AutoGig&apos;s records and back; what doesn&apos;t agree shows in reconciliation until a corrected statement replaces it.
      </Note>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <Field label="Partner" htmlFor="stm-filter">
          <Select id="stm-filter" value={partner} onChange={(e) => setPartner(e.target.value)}>
            <option value="">All partners</option>
            {partners.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
          </Select>
        </Field>
        {can.manage && <Button size="sm" onClick={() => setImporting(true)}><FileUp /> Import statement</Button>}
      </div>
      <Loadable resource={res} what="statements">
        {(rows) => rows.length === 0
          ? <p className="rounded-lg border border-dashed py-8 text-center text-sm text-muted-foreground">No statements imported yet.</p>
          : <DataTable columns={columns} data={rows} onRowClick={(s) => setOpen(s.id)} />}
      </Loadable>
      {open && <StatementDialog statementId={open} onClose={() => setOpen(null)} />}
      {importing && <ImportDialog partners={partners} onClose={() => setImporting(false)} />}
    </div>
  );
}

function StatementSummaryBar({ s }: { s: PartnerStatement }) {
  const totals = Object.entries(s.summary.totalsCents ?? {}).filter(([, v]) => v);
  return (
    <div className="space-y-2">
      <SummaryBar uniform className="sm:grid-flow-row sm:grid-cols-3" items={[
        { label: "Lines", value: String(s.summary.lines) },
        { label: "Matched", value: String(s.summary.matched), tone: "success" },
        { label: "Differ", value: String(s.summary.mismatch), tone: s.summary.mismatch ? "warning" : "default" },
        { label: "Not in our records", value: String(s.summary.unmatched), tone: s.summary.unmatched ? "destructive" : "default" },
        { label: "Unreadable", value: String(s.summary.unreadable) },
        { label: "Issues", value: String(s.summary.issues), tone: s.summary.issues ? "warning" : "success" },
      ]} />
      {totals.length > 0 && (
        <p className="text-xs text-muted-foreground">Totals on the statement: {totals.map(([t, v]) => `${t} ${usd(v)}`).join(" · ")}</p>
      )}
    </div>
  );
}

function IssuesTable({ issues }: { issues: StatementIssue[] }) {
  if (issues.length === 0) return <p className="text-sm text-success">Every line agrees with AutoGig&apos;s records, and nothing is missing.</p>;
  return (
    <div className="overflow-x-auto rounded-lg border">
      <table className="w-full min-w-[480px] text-left text-sm">
        <caption className="sr-only">Statement issues</caption>
        <thead className="bg-muted/40 text-[11px] uppercase tracking-wider text-muted-foreground">
          <tr><th scope="col" className="px-3 py-2 font-medium">Line</th><th scope="col" className="px-3 py-2 font-medium">Issue</th>
            <th scope="col" className="px-3 py-2 font-medium">Detail</th><th scope="col" className="px-3 py-2 text-right font-medium">Severity</th></tr>
        </thead>
        <tbody className="divide-y">
          {issues.map((i, n) => (
            <tr key={`${i.kind}-${i.subject}-${n}`}>
              <td className="px-3 py-2 tabular-nums text-muted-foreground">{i.line ?? "—"}</td>
              <td className="px-3 py-2 capitalize">{kindText(i.kind)}</td>
              <td className="px-3 py-2 text-muted-foreground">{i.detail}</td>
              <td className="px-3 py-2 text-right"><Badge variant={SEVERITY_VARIANT[i.severity] ?? "warning"}>{i.severity}</Badge></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function LinesTable({ lines }: { lines: StatementLine[] }) {
  return (
    <div className="max-h-72 overflow-auto rounded-lg border">
      <table className="w-full min-w-[520px] text-left text-sm">
        <caption className="sr-only">Statement lines</caption>
        <thead className="sticky top-0 bg-card text-[11px] uppercase tracking-wider text-muted-foreground">
          <tr><th scope="col" className="px-3 py-2 font-medium">#</th><th scope="col" className="px-3 py-2 font-medium">Type</th>
            <th scope="col" className="px-3 py-2 font-medium">Reference</th><th scope="col" className="px-3 py-2 text-right font-medium">Amount</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Result</th></tr>
        </thead>
        <tbody className="divide-y">
          {lines.map((l) => {
            const r = l.result ? STATEMENT_RESULT[l.result] : null;
            return (
              <tr key={l.n}>
                <td className="px-3 py-1.5 tabular-nums text-muted-foreground">{l.n}</td>
                <td className="px-3 py-1.5">{l.type || "—"}{l.type === "premium" && <span className="text-muted-foreground"> {l.period}</span>}{l.type === "policy" && <span className="text-muted-foreground"> {l.status}</span>}</td>
                <td className="px-3 py-1.5 font-mono text-xs">{l.reference || "—"}</td>
                <td className="px-3 py-1.5 text-right tabular-nums">{l.amountCents != null ? usd(l.amountCents) : "—"}</td>
                <td className="px-3 py-1.5 text-right" title={l.problem}>{r ? <Badge variant={r.variant}>{r.label}</Badge> : "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function StatementBody({ s }: { s: PartnerStatement }) {
  return (
    <div className="space-y-4">
      <StatementSummaryBar s={s} />
      {s.superseded && <Note tone="warn">A later import replaced this statement{s.supersededAt ? ` on ${day(s.supersededAt)}` : ""}. Its issues no longer show in reconciliation.</Note>}
      {s.supersedes && <p className="text-xs text-muted-foreground">Replaces an earlier import for {s.period}.</p>}
      <section className="space-y-1.5">
        <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Issues</h3>
        <IssuesTable issues={s.issues ?? []} />
      </section>
      {(s.lines?.length ?? 0) > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer font-medium">Lines ({s.lines!.length})</summary>
          <div className="mt-2"><LinesTable lines={s.lines!} /></div>
        </details>
      )}
    </div>
  );
}

function StatementDialog({ statementId, onClose }: { statementId: string; onClose: () => void }) {
  const res = useProtectionGet<PartnerStatement>(`${BASE}/admin/statements/${encodeURIComponent(statementId)}`);
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>{res.data ? `${partnerLabel(res.data.partner)} · ${res.data.period}` : "Partner statement"}</DialogTitle>
        {res.data && <DialogDescription>Imported {day(res.data.createdAt)} as {res.data.format.toUpperCase()}{res.data.simulated ? " · sandbox partner" : ""}</DialogDescription>}
      </DialogHeader>
      <Loadable resource={res} what="the statement">{(s) => <StatementBody s={s} />}</Loadable>
    </Dialog>
  );
}

function ImportDialog({ partners, onClose }: { partners: AdminPartner[]; onClose: () => void }) {
  const { run, busy, error, status, clear } = useAct();
  const [partner, setPartner] = React.useState(partners.find((p) => p.capabilities.includes("insurance"))?.slug ?? partners[0]?.slug ?? "");
  const [period, setPeriod] = React.useState(currentMonth);
  const [format, setFormat] = React.useState<"csv" | "jsonl">("csv");
  const [file, setFile] = React.useState<{ name: string; size: number; content: string } | null>(null);
  const [fileError, setFileError] = React.useState("");
  const [result, setResult] = React.useState<PartnerStatement | null>(null);
  const choose = async (f: File | undefined) => {
    setFile(null); setFileError(""); setResult(null); clear();
    if (!f) return;
    if (f.size === 0 || f.size > STATEMENT_MAX_BYTES) return setFileError(`Choose a statement file up to ${fileSize(STATEMENT_MAX_BYTES)}.`);
    try {
      setFile({ name: f.name, size: f.size, content: await f.text() });
      setFormat(/\.csv$/i.test(f.name) ? "csv" : /\.(jsonl|ndjson|json)$/i.test(f.name) ? "jsonl" : format);
    } catch {
      setFileError("The file could not be read.");
    }
  };
  const send = async (replace: boolean) => {
    if (!file) return;
    setResult(null);
    const r = await run<PartnerStatement>(`${BASE}/admin/statements`, { partner, period, format, content: file.content, replace });
    if (r.ok && r.data) setResult(r.data);
  };
  const valid = !!partner && /^\d{4}-\d{2}$/.test(period) && !!file;
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>Import a partner statement</DialogTitle>
        <DialogDescription>CSV with a header row, or JSON lines. Fields: type (policy, premium, commission, payout), reference, amount_cents or amount, period, status.</DialogDescription>
      </DialogHeader>
      {result ? (
        <div className="space-y-4" data-testid="statement-import-result">
          {result.duplicate
            ? <Note>This exact file was already imported on {day(result.createdAt)}. Nothing changed; here is that import.</Note>
            : <p role="status" className="text-sm text-success">Imported {partnerLabel(result.partner)} {result.period}.</p>}
          <StatementBody s={result} />
          <DialogFooter>
            <Button variant="outline" onClick={() => { setResult(null); setFile(null); }}>Import another</Button>
            <Button onClick={onClose}>Done</Button>
          </DialogFooter>
        </div>
      ) : (
        <form className="space-y-4" aria-label="Import a partner statement" onSubmit={(e) => { e.preventDefault(); void send(false); }}>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Partner" htmlFor="imp-partner">
              <Select id="imp-partner" value={partner} onChange={(e) => { setPartner(e.target.value); clear(); }}>
                {partners.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
              </Select>
            </Field>
            <Field label="Period" htmlFor="imp-period">
              <Input id="imp-period" type="month" value={period} onChange={(e) => { setPeriod(e.target.value); clear(); }} required />
            </Field>
            <Field label="Format" htmlFor="imp-format">
              <Select id="imp-format" value={format} onChange={(e) => setFormat(e.target.value as "csv" | "jsonl")}>
                <option value="csv">CSV</option><option value="jsonl">JSON lines</option>
              </Select>
            </Field>
          </div>
          <Field label="Statement file" htmlFor="imp-file" hint={file ? `${file.name} · ${fileSize(file.size)}` : `Up to ${fileSize(STATEMENT_MAX_BYTES)}.`}>
            <Input id="imp-file" type="file" accept=".csv,.jsonl,.ndjson,.json,.txt,text/csv,application/json" aria-describedby="imp-file-hint"
              onChange={(e) => void choose(e.target.files?.[0])} />
          </Field>
          <ErrorText>{fileError}</ErrorText>
          <ErrorText>{error}</ErrorText>
          {status === 409 && (
            <Note tone="warn" title="A statement for this period is already imported">
              Replacing keeps the earlier import for the audit trail and takes its issues out of reconciliation.
              <BusyButton type="button" size="sm" variant="outline" className="mt-2" busy={busy} onClick={() => void send(true)}>Replace the earlier statement</BusyButton>
            </Note>
          )}
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
            <BusyButton type="submit" busy={busy} disabled={!valid}>Import</BusyButton>
          </DialogFooter>
        </form>
      )}
    </Dialog>
  );
}

// ------------------------------------------------------------------------------------------------- commissions
/** A commission the insurer paid outside its API, booked exactly like a signed commission event. */
export function CommissionButton({ partners }: { partners: AdminPartner[] }) {
  const [open, setOpen] = React.useState(false);
  return (
    <>
      <Button size="sm" variant="outline" onClick={() => setOpen(true)}><Plus /> Record commission</Button>
      {open && <CommissionDialog partners={partners} onClose={() => setOpen(false)} />}
    </>
  );
}

function CommissionDialog({ partners, onClose }: { partners: AdminPartner[]; onClose: () => void }) {
  const { run, busy, error } = useAct();
  const insurers = partners.filter((p) => p.capabilities.includes("insurance"));
  const [f, setF] = React.useState({ partner: insurers[0]?.slug ?? "", reference: "", amount: "", note: "" });
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));
  const cents = parseCents(f.amount);
  const noteOk = f.note.trim().replace(/\s+/g, " ").length >= 10;
  const valid = !!f.partner && !!f.reference.trim() && cents !== null && noteOk;
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>Record a commission received</DialogTitle>
        <DialogDescription>For a commission the insurer paid outside its API. Booked to operations and recorded in the audit log.</DialogDescription>
      </DialogHeader>
      <form className="space-y-3" aria-label="Record a commission" onSubmit={async (e) => {
        e.preventDefault();
        const r = await run(`${BASE}/admin/commissions`, { partner: f.partner, reference: f.reference.trim(), amountCents: cents, note: f.note.trim() });
        if (r.ok) onClose();
      }}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Partner" htmlFor="com-partner">
            <Select id="com-partner" value={f.partner} onChange={(e) => set("partner", e.target.value)}>
              {insurers.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
            </Select>
          </Field>
          <Field label="Amount received (USD)" htmlFor="com-amount">
            <Input id="com-amount" inputMode="decimal" value={f.amount} aria-invalid={f.amount !== "" && cents === null} onChange={(e) => set("amount", e.target.value)} required />
          </Field>
        </div>
        <Field label="Reference" htmlFor="com-ref" hint="enrollment id:period as AutoGig sent it, or the insurer's own reference.">
          <Input id="com-ref" maxLength={120} value={f.reference} aria-describedby="com-ref-hint" onChange={(e) => set("reference", e.target.value)} required />
        </Field>
        <Field label="Where the payment came from" htmlFor="com-note" hint="At least 10 characters, e.g. the remittance advice or bank line.">
          <Textarea id="com-note" rows={2} maxLength={300} value={f.note} aria-describedby="com-note-hint" aria-invalid={f.note !== "" && !noteOk} onChange={(e) => set("note", e.target.value)} required />
        </Field>
        <ErrorText>{error}</ErrorText>
        <DialogFooter>
          <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
          <BusyButton type="submit" busy={busy} disabled={!valid}>Record commission</BusyButton>
        </DialogFooter>
      </form>
    </Dialog>
  );
}

// ------------------------------------------------------------------------------------------------- ledger
const LEDGER_SHOWN = 200;

export function LedgerTab({ funds }: { funds: Record<string, { label: string }> }) {
  const { version } = useCenter();
  const [fund, setFund] = React.useState("");
  const res = useProtectionGet<LedgerEntry[]>(`${BASE}/admin/ledger${fund ? `?fund=${encodeURIComponent(fund)}` : ""}`, version);
  const columns: Column<LedgerEntry & { id: string }>[] = [
    { key: "entry", header: "Entry", render: (e) => <span className="min-w-0"><span className="block font-medium">{e.memo || e.kind}</span><span className="font-mono text-xs text-muted-foreground">#{e.seq} · {e.kind}</span></span> },
    { key: "fund", header: "Fund", render: (e) => funds[e.fund]?.label ?? e.fund },
    { key: "lines", header: "Lines", render: (e) => (
      <ul className="space-y-0.5 text-xs">
        {e.lines.map((l, i) => <li key={i} className="flex justify-between gap-3"><span className="font-mono text-muted-foreground">{l.account}</span><span className="tabular-nums">{usd(l.amount)}</span></li>)}
      </ul>
    ) },
    { key: "at", header: "When", render: (e) => <span className="whitespace-nowrap text-xs">{time(e.at)}</span> },
  ];
  return (
    <div className="space-y-4" data-testid="admin-ledger">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Fund" htmlFor="ldg-fund">
          <Select id="ldg-fund" value={fund} onChange={(e) => setFund(e.target.value)}>
            <option value="">All funds</option>
            {Object.entries(funds).map(([id, f]) => <option key={id} value={id}>{f.label}</option>)}
          </Select>
        </Field>
        <p className="pb-2 text-xs text-muted-foreground">Read-only. Entries are hash-chained; each balances to zero.</p>
      </div>
      <Loadable resource={res} what="the ledger">
        {(rows) => {
          const newest = [...rows].reverse().slice(0, LEDGER_SHOWN).map((e) => ({ ...e, id: String(e.seq) }));
          return (
            <>
              <DataTable columns={columns} data={newest} searchKeys={["memo", "kind", "fund"]} searchPlaceholder="Search entries" />
              {rows.length > LEDGER_SHOWN && <p className="text-xs text-muted-foreground">Showing the newest {LEDGER_SHOWN} of {rows.length} entries.</p>}
            </>
          );
        }}
      </Loadable>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------- partner calls
const CALL_VARIANT: Record<string, "success" | "warning" | "destructive"> = { ok: "success", refused: "warning", unavailable: "destructive" };

export function PartnerCallsTab({ partners }: { partners: AdminPartner[] }) {
  const { version } = useCenter();
  const [partner, setPartner] = React.useState("");
  const res = useProtectionGet<PartnerCall[]>(`${BASE}/admin/partner-calls${partner ? `?partner=${encodeURIComponent(partner)}` : ""}`, version);
  const columns: Column<PartnerCall>[] = [
    { key: "operation", header: "Call", render: (c) => <span className="min-w-0"><span className="block font-mono text-xs font-medium">{c.operation}</span><span className="text-xs text-muted-foreground">{partnerLabel(c.partner)}</span></span> },
    { key: "status", header: "Result", render: (c) => <Badge variant={CALL_VARIANT[c.status] ?? "secondary"}>{c.status}</Badge> },
    { key: "latency", header: "Time", className: "text-right", render: (c) => <span className="tabular-nums">{c.latencyMs} ms</span> },
    { key: "error", header: "Error", render: (c) => <span className="text-xs text-muted-foreground">{c.error || "—"}</span> },
    { key: "mode", header: "Mode", render: (c) => <span className="text-xs">{c.simulated ? "Sandbox" : "Live"}</span> },
    { key: "at", header: "When", render: (c) => <span className="whitespace-nowrap text-xs">{time(c.createdAt)}</span> },
  ];
  return (
    <div className="space-y-4" data-testid="admin-partner-calls">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Partner" htmlFor="calls-partner">
          <Select id="calls-partner" value={partner} onChange={(e) => setPartner(e.target.value)}>
            <option value="">All partners</option>
            {partners.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
          </Select>
        </Field>
        <p className="pb-2 text-xs text-muted-foreground">The latest 200 calls to partner APIs. Payloads are kept as a hash only.</p>
      </div>
      <Loadable resource={res} what="partner calls">
        {(rows) => <DataTable columns={columns} data={rows} searchKeys={["operation", "partner", "status", "error"]} searchPlaceholder="Search calls" />}
      </Loadable>
    </div>
  );
}
