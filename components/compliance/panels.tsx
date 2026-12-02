"use client";
import * as React from "react";
import { CheckCircle2, Download, Link2, Loader2, RefreshCw, ShieldCheck, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { apiFetch, apiGet } from "@/lib/api";
import { toCents, usd } from "@/lib/capital";
import {
  ago, useFetch, usePermissions,
  type AuditEntry, type ChainResult, type Integrity, type Operation, type Readiness, type StaffDispute,
} from "@/lib/compliance";
import { cn, formatDate } from "@/lib/utils";
import { KeyValues, Loading, Nothing, UserLink, useStaffAction } from "./common";

// ---------------------------------------------------------------------------------------------------------- disputes
const KIND = { claim_decision: "Appeal", payout_amount: "Payout shortfall", project: "Client dispute" } as const;

export function DisputesPanel({ onChanged }: { onChanged: () => void }) {
  const [status, setStatus] = React.useState("open");
  const { data, loading, refresh } = useFetch<StaffDispute[]>(`/api/compliance/disputes?status=${status}`);
  const [open, setOpen] = React.useState<StaffDispute | null>(null);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">Reply within 10 days. Overturning a decision proposes a payout that a different approver signs off.</p>
        <div className="w-44"><Select aria-label="Show disputes" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="open">Open</option><option value="resolved">Resolved</option><option value="withdrawn">Withdrawn</option>
        </Select></div>
      </div>
      {loading && !data ? <Loading /> : !data?.length ? <Nothing>No disputes.</Nothing> : (
        <ul className="divide-y rounded-lg border">
          {data.map((d) => {
            const overdue = !["resolved", "withdrawn"].includes(d.status) && Date.parse(d.dueAt) < Date.now();
            return (
              <li key={d.id} className="flex flex-col gap-2 p-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                    <Badge variant="secondary">{KIND[d.kind]}</Badge> {d.orderTitle ?? d.coverageId}
                    <Badge variant={d.status === "resolved" ? "success" : "warning"}>{d.status.replace(/_/g, " ")}</Badge>
                    {overdue && <Badge variant="destructive">past SLA</Badge>}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    <UserLink userId={d.userId} /> · {d.platform}{d.tier && ` · ${d.tier} tier`} · opened {ago(d.createdAt)} by {d.openedBy}
                    · due {formatDate(d.dueAt)}{d.assignedTo && ` · ${d.assignedTo}`}
                  </p>
                </div>
                <Button size="sm" variant="outline" onClick={() => setOpen(d)}>Open ({d.messages.length})</Button>
              </li>
            );
          })}
        </ul>
      )}
      {open && <DisputeDialog dispute={open} onClose={() => setOpen(null)} onChanged={() => { refresh(); onChanged(); }} />}
    </div>
  );
}

function DisputeDialog({ dispute, onClose, onChanged }: { dispute: StaffDispute; onClose: () => void; onChanged: () => void }) {
  const [current, setCurrent] = React.useState(dispute);
  const [text, setText] = React.useState("");
  const [outcome, setOutcome] = React.useState(dispute.kind === "project" ? "closed" : "upheld");
  const [note, setNote] = React.useState("");
  const [payout, setPayout] = React.useState("");
  const { can, userId } = usePermissions();
  const { busy, run } = useStaffAction(onChanged);
  const live = ["open", "under_review", "awaiting_platform"].includes(current.status);
  const own = current.userId === userId;
  const base = `/api/compliance/disputes/${encodeURIComponent(current.id)}`;
  const act = async (path: string, body: unknown, label: string) => {
    const res = await run<StaffDispute>(path, body, label);
    if (res) { setCurrent(res); setText(""); }
  };
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>{KIND[current.kind]}: {current.orderTitle ?? current.coverageId}</DialogTitle>
        <DialogDescription>
          <UserLink userId={current.userId} /> · {current.platform} · {current.status.replace(/_/g, " ")} · due {formatDate(current.dueAt)}
        </DialogDescription>
      </DialogHeader>
      <ol className="max-h-64 space-y-2 overflow-y-auto" aria-label="Messages">
        {current.messages.map((m, i) => (
          <li key={i} className={cn("rounded-lg px-3 py-2 text-sm", m.role === "member" ? "mr-6 bg-muted" : "ml-6 bg-primary/10")}>
            <p className="text-xs font-medium text-muted-foreground">{m.role === "member" ? "Member" : m.author} · {formatDate(m.at)}</p>
            <p className="whitespace-pre-wrap">{m.text}</p>
          </li>
        ))}
      </ol>
      {current.resolution && (
        <p className="mt-3 rounded-md border px-3 py-2 text-sm">
          {current.resolution.outcome} by {current.resolution.by}: {current.resolution.note}
          {current.resolution.amount_cents ? ` · proposed ${usd(current.resolution.amount_cents)}` : ""}
          {current.resolution.paid_cents ? ` · paid ${usd(current.resolution.paid_cents)}` : ""}
        </p>
      )}
      {live && !own && can("compliance.review") && (
        <div className="mt-3 space-y-2">
          <Label htmlFor="staff-reply">Message to the member</Label>
          <Textarea id="staff-reply" rows={2} value={text} onChange={(e) => setText(e.target.value)} />
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={busy || !text.trim()} onClick={() => void act(`${base}/messages`, { text }, "Message sent")}>Send</Button>
            {current.status !== "awaiting_platform" && (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => void act(`${base}/status`, { status: "awaiting_platform" }, "Waiting for the platform")}>
                Wait for the platform
              </Button>
            )}
          </div>
        </div>
      )}
      {live && !own && can("compliance.approve") && (
        <div className="mt-4 space-y-2 rounded-lg border p-3">
          <p className="text-sm font-medium">Decide</p>
          <Select aria-label="Outcome" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
            {current.kind === "project" ? <option value="closed">Close (the platform's outcome decides any claim)</option> : (<>
              <option value="upheld">Uphold the original decision</option>
              <option value="overturned">Overturn and propose a payout</option>
            </>)}
          </Select>
          {outcome === "overturned" && (
            <Input aria-label="Payout in dollars (blank for the most the claim allows)" inputMode="decimal" placeholder="Payout (blank = the most allowed)"
              value={payout} onChange={(e) => setPayout(e.target.value)} />
          )}
          <Textarea aria-label="Decision note" rows={2} placeholder="Explain the decision; the member reads it." value={note}
            onChange={(e) => setNote(e.target.value)} />
          <Button size="sm" disabled={busy || note.trim().length < 10} onClick={() => void act(`${base}/resolve`,
            { outcome, note, ...(outcome === "overturned" && toCents(payout) ? { payoutCents: toCents(payout) } : {}) },
            outcome === "overturned" ? "Payout proposed for approval" : "Decision recorded")}>
            {busy && <Loader2 className="animate-spin" />} Record decision
          </Button>
        </div>
      )}
      {own && <p className="mt-3 text-xs text-muted-foreground">This is your own dispute; someone else works it.</p>}
      <DialogFooter><Button variant="ghost" onClick={onClose}>Close</Button></DialogFooter>
    </Dialog>
  );
}

// --------------------------------------------------------------------------------------------------------- audit log
export function AuditPanel() {
  const { can } = usePermissions();
  const { toast } = useToast();
  const [filters, setFilters] = React.useState({ action: "", userId: "" });
  const [applied, setApplied] = React.useState(filters);
  const [pages, setPages] = React.useState<AuditEntry[][]>([]);
  const [next, setNext] = React.useState<number | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [chain, setChain] = React.useState<ChainResult | null>(null);
  const query = new URLSearchParams({ ...(applied.action && { action: applied.action }), ...(applied.userId && { userId: applied.userId }) });
  const load = React.useCallback(async (before?: number) => {
    setLoading(true);
    const q = new URLSearchParams(query);
    if (before) q.set("before", String(before));
    const res = await apiGet<{ entries: AuditEntry[]; nextBefore: number | null }>(`/api/compliance/audit?${q}`);
    setLoading(false);
    if (!res) return;
    setPages((p) => (before ? [...p, res.entries] : [res.entries]));
    setNext(res.nextBefore);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query.toString()]);
  React.useEffect(() => { void load(); }, [load]);
  const verify = async () => setChain(await apiGet<ChainResult>("/api/compliance/audit/verify"));
  const exportCsv = async () => {
    const res = await apiFetch(`/api/compliance/audit/export.csv?${query}`).catch(() => null);
    if (!res?.ok) return toast({ title: "Export failed" });
    const url = URL.createObjectURL(await res.blob());
    const a = Object.assign(document.createElement("a"), { href: url, download: "compliance-audit.csv" });
    a.click();
    URL.revokeObjectURL(url);
  };
  const entries = pages.flat();
  return (
    <div className="space-y-3">
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); setApplied(filters); }}>
        <div className="space-y-1"><Label htmlFor="audit-action" className="text-xs">Action starts with</Label>
          <Input id="audit-action" className="h-9 w-48" placeholder="approval. / advance. / flag." value={filters.action}
            onChange={(e) => setFilters((f) => ({ ...f, action: e.target.value }))} /></div>
        <div className="space-y-1"><Label htmlFor="audit-user" className="text-xs">Person (user id)</Label>
          <Input id="audit-user" className="h-9 w-48" value={filters.userId} onChange={(e) => setFilters((f) => ({ ...f, userId: e.target.value }))} /></div>
        <Button size="sm" type="submit">Filter</Button>
        <div className="ml-auto flex flex-wrap gap-2">
          {can("audit.export") && <Button size="sm" variant="outline" type="button" onClick={() => void verify()}><Link2 /> Verify hash chain</Button>}
          {can("audit.export") && <Button size="sm" variant="outline" type="button" onClick={() => void exportCsv()}><Download /> Export CSV</Button>}
        </div>
      </form>
      {chain && (
        <p className={cn("flex items-center gap-2 rounded-md border px-3 py-2 text-sm", chain.ok ? "border-success/40 bg-success/10" : "border-destructive/40 bg-destructive/10")}>
          {chain.ok ? <CheckCircle2 className="size-4 text-success" /> : <XCircle className="size-4 text-destructive" />}
          {chain.ok ? `All ${chain.checked} entries check out; nothing was edited, removed or reordered.` : chain.problem}
        </p>
      )}
      {loading && !entries.length ? <Loading /> : !entries.length ? <Nothing>No entries match.</Nothing> : (
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full text-sm">
            <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
              <tr><th className="px-3 py-2">#</th><th className="px-3 py-2">When</th><th className="px-3 py-2">Who</th>
                <th className="px-3 py-2">Action</th><th className="px-3 py-2">Subject</th><th className="px-3 py-2">Detail</th></tr>
            </thead>
            <tbody className="divide-y">
              {entries.map((e) => (
                <tr key={e.seq} className="align-top">
                  <td className="px-3 py-2 font-mono text-xs text-muted-foreground" title={`hash ${e.hash}`}>{e.seq}</td>
                  <td className="whitespace-nowrap px-3 py-2 text-xs">{e.at.slice(0, 19).replace("T", " ")}</td>
                  <td className="px-3 py-2 text-xs">{e.actor.kind === "system" ? <Badge variant="secondary">system</Badge> : e.actor.email || <UserLink userId={e.actor.id} />}</td>
                  <td className="px-3 py-2"><code className="text-xs">{e.action}</code></td>
                  <td className="px-3 py-2 text-xs">{e.subject.type}{e.subject.user_id && <> · <UserLink userId={e.subject.user_id} /></>}</td>
                  <td className="max-w-md px-3 py-2"><KeyValues data={e.detail} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {next && <Button size="sm" variant="outline" disabled={loading} onClick={() => void load(next)}>{loading && <Loader2 className="animate-spin" />} Load older</Button>}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------- providers and ledger
export function ProvidersPanel({ onChanged }: { onChanged: () => void }) {
  const { can } = usePermissions();
  const { data, loading, refresh } = useFetch<{ readiness: Readiness; operations: { byStatus: Record<string, number> };
    recent: Operation[]; events: { id: string; provider: string; type: string; status: string; createdAt: string }[] }>("/api/compliance/providers");
  const [integrity, setIntegrity] = React.useState<Integrity | null>(null);
  const [checking, setChecking] = React.useState(false);
  const { busy, run } = useStaffAction(() => { refresh(); onChanged(); });
  const check = async () => {
    setChecking(true);
    setIntegrity(await apiGet<Integrity>("/api/compliance/ledger-integrity"));
    setChecking(false);
  };
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="flex items-center gap-2 text-base"><ShieldCheck className="size-4" /> Ledger integrity</CardTitle>
          <CardDescription>Replays the journal and checks it against the cached balances and the early-payment records.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          <Button size="sm" variant="outline" disabled={checking} onClick={() => void check()}>
            {checking ? <Loader2 className="animate-spin" /> : <RefreshCw />} Run checks
          </Button>
          {integrity && (
            <ul className="space-y-1 text-sm">
              {integrity.checks.map((c) => (
                <li key={c.key} className="flex items-start gap-2">
                  {c.ok ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" /> : <XCircle className="mt-0.5 size-4 shrink-0 text-destructive" />}
                  <span><span className="font-medium">{c.label}.</span> <span className="text-muted-foreground">{c.detail}</span></span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
      {loading && !data ? <Loading /> : data && (<>
        <div className="grid gap-3 md:grid-cols-3">
          {data.readiness.capabilities.map((c) => (
            <Card key={c.capability}>
              <CardContent className="space-y-2 p-4">
                <p className="flex items-center justify-between text-sm font-semibold capitalize">{c.capability.replace("_", " ")}
                  <Badge variant={c.mode === "live" ? "success" : c.mode === "blocked" ? "destructive" : "warning"}>{c.mode}</Badge></p>
                <p className="text-xs text-muted-foreground">Provider: {c.provider}</p>
                <ul className="space-y-1 text-xs">{c.checks.map((k) => (
                  <li key={k.id} className="flex items-start gap-1.5">
                    {k.ok ? <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-success" /> : <XCircle className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />}
                    <span>{k.label}: <span className="text-muted-foreground">{k.detail}</span></span>
                  </li>))}</ul>
              </CardContent>
            </Card>
          ))}
        </div>
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-2">
            <div>
              <CardTitle className="text-base">Provider operations</CardTitle>
              <CardDescription>Money movements a payment partner executes; settled at once by the simulated provider.</CardDescription>
            </div>
            {can("finance.configure") && (
              <div className="flex gap-2">
                <Button size="sm" variant="outline" disabled={busy} onClick={() => void run("/api/compliance/providers/dispatch", {}, "Dispatched")}>Dispatch now</Button>
                <Button size="sm" variant="outline" disabled={busy} onClick={() => void run("/api/compliance/run-jobs", {}, "Scheduled jobs ran")}>Run scheduled jobs</Button>
              </div>
            )}
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="flex flex-wrap gap-1.5 text-xs">{Object.entries(data.operations.byStatus).filter(([, n]) => n).map(([s, n]) => (
              <Badge key={s} variant={s === "failed" || s === "returned" ? "destructive" : "secondary"}>{s} {n}</Badge>))}</p>
            {!data.recent.length ? <Nothing>No operations yet.</Nothing> : (
              <ul className="divide-y rounded-lg border text-sm">
                {data.recent.map((o) => (
                  <li key={o.id} className="flex flex-col gap-1 p-3 sm:flex-row sm:items-center sm:justify-between">
                    <span className="min-w-0">
                      <span className="font-medium">{o.kind === "payout" ? "Payout" : "Collection"} {usd(o.amountCents)}</span>
                      <span className="text-xs text-muted-foreground"> · {o.subject.type} · <UserLink userId={o.userId} /> · {o.memo} · {ago(o.createdAt)}
                        {o.lastError && ` · ${o.lastError}`}</span>
                    </span>
                    <span className="flex items-center gap-2">
                      <Badge variant={o.status === "settled" ? "success" : ["failed", "returned"].includes(o.status) ? "destructive" : "secondary"}>{o.status}</Badge>
                      {o.status === "failed" && can("finance.configure") && (
                        <Button size="sm" variant="outline" disabled={busy}
                          onClick={() => void run(`/api/compliance/providers/operations/${encodeURIComponent(o.id)}/retry`, {}, "Queued again")}>Retry</Button>
                      )}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {data.events.length > 0 && (
              <details className="text-xs"><summary className="cursor-pointer font-medium">Recent webhook events ({data.events.length})</summary>
                <ul className="mt-2 space-y-0.5 text-muted-foreground">{data.events.map((e) => (
                  <li key={e.id}>{e.provider} · <code>{e.type}</code> · {e.status} · {ago(e.createdAt)}</li>))}</ul>
              </details>
            )}
          </CardContent>
        </Card>
      </>)}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------------------- staff
type StaffView = { owners: string[]; members: { userId: string; email: string; staffRoles: string[] }[];
  roles: Record<string, { label: string; permissions: string[] }>; permissions: Record<string, string> };

export function StaffPanel() {
  const { can } = usePermissions();
  const { data, loading, refresh } = useFetch<StaffView>("/api/compliance/staff");
  const [editing, setEditing] = React.useState<{ userId: string; roles: string[] } | null>(null);
  const { busy, run } = useStaffAction(refresh);
  if (loading && !data) return <Loading />;
  if (!data) return <Nothing>Couldn&apos;t load the staff list.</Nothing>;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-2">
        {Object.entries(data.roles).map(([key, role]) => (
          <div key={key} className="rounded-lg border p-3 text-sm">
            <p className="font-medium">{role.label}</p>
            <ul className="mt-1 list-disc pl-5 text-xs text-muted-foreground">{role.permissions.map((p) => <li key={p}>{data.permissions[p] ?? p}</li>)}</ul>
          </div>
        ))}
      </div>
      <div className="rounded-lg border">
        <p className="border-b px-3 py-2 text-sm font-medium">Owners (all permissions)</p>
        <ul className="divide-y text-sm">{data.owners.map((o) => <li key={o} className="px-3 py-2">{o}</li>)}</ul>
        <p className="border-y px-3 py-2 text-sm font-medium">Staff</p>
        {!data.members.length ? <p className="px-3 py-3 text-sm text-muted-foreground">No staff yet.</p> : (
          <ul className="divide-y text-sm">{data.members.map((m) => (
            <li key={m.userId} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
              <span>{m.email} <span className="text-xs text-muted-foreground">({m.staffRoles.map((r) => data.roles[r]?.label ?? r).join(", ")})</span></span>
              {can("staff.manage") && <Button size="sm" variant="outline" onClick={() => setEditing({ userId: m.userId, roles: m.staffRoles })}>Change</Button>}
            </li>))}</ul>
        )}
      </div>
      {can("staff.manage") && <Button size="sm" onClick={() => setEditing({ userId: "", roles: [] })}>Grant a staff role</Button>}
      {editing && (
        <Dialog open onOpenChange={(v) => !v && setEditing(null)}>
          <DialogHeader>
            <DialogTitle>Staff roles</DialogTitle>
            <DialogDescription>Recorded in the audit log. Two-person approvals need two different staff members.</DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <div className="space-y-1.5"><Label htmlFor="staff-user">Account (user id)</Label>
              <Input id="staff-user" value={editing.userId} onChange={(e) => setEditing({ ...editing, userId: e.target.value.trim() })} /></div>
            {Object.entries(data.roles).map(([key, role]) => (
              <label key={key} className="flex items-center gap-2 text-sm">
                <Checkbox checked={editing.roles.includes(key)} onCheckedChange={(on) => setEditing({
                  ...editing, roles: on ? [...editing.roles, key] : editing.roles.filter((r) => r !== key) })} />
                {role.label}
              </label>
            ))}
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setEditing(null)}>Cancel</Button>
            <Button disabled={busy || !editing.userId} onClick={async () => {
              if (await run(`/api/compliance/staff/${encodeURIComponent(editing.userId)}`, { roles: editing.roles }, "Staff roles saved")) setEditing(null);
            }}>Save</Button>
          </DialogFooter>
        </Dialog>
      )}
    </div>
  );
}
