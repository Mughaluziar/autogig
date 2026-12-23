"use client";
import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import {
  CalendarClock, CheckCircle2, ChevronDown, Clock, FileSearch, FolderKanban, Gavel, Hourglass, Layers,
  Loader2, MessageSquare, RotateCcw, Send, Wallet,
} from "lucide-react";
import { SectionHero } from "@/components/shared/section-hero";
import { LoadState } from "@/components/shared/load-state";
import { EmptyPanel, FilterChips, Meta, StatusPill, dueLabel, type Tone } from "@/components/shared/kit";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { StartConversationDialog } from "@/components/messages/inbox";
import { freelancerContracts as demoContracts } from "@/lib/mock-data";
import { API_URL } from "@/lib/api";
import { poolAction, usePool, type PoolContract, type PoolMilestone } from "@/lib/pool";
import { ContractFunding } from "@/components/dashboard/next-steps";
import { cn, formatCurrency, formatDate, formatRelative } from "@/lib/utils";
import OpenSpecsPage from "@/app/freelancer/specs/page";
import MyBidsPage from "@/app/freelancer/bids/page";

/** The contract shape with the brief and dates the server adds (backend/app/routers/pool.py contract_out). */
type Milestone = PoolMilestone & { deliveredAt?: string | null; approvedAt?: string | null; sentBackAt?: string | null };
type Contract = Omit<PoolContract, "milestones"> & {
  createdAt?: string | null; completedAt?: string | null; deadline?: string | null; summary?: string; stack?: string[]; milestones: Milestone[];
};
type Filter = "all" | "active" | "action" | "completed";

/** The frontend-only demo has no milestones: its sample rows are shown read-only. */
const demoRows = (demoContracts as any[]).map((c) => ({ id: c.id, title: c.title, value: c.value, status: "active",
  milestonesDone: c.milestonesDone, milestonesTotal: c.milestonesTotal, milestones: [] })) as unknown as Contract[];

const MILESTONE: Record<string, { label: string; tone: Tone }> = {
  pending: { label: "To deliver", tone: "warning" },
  delivered: { label: "In review", tone: "info" },
  approved: { label: "Approved", tone: "success" },
};
const CONTRACT: Record<string, { label: string; tone: Tone }> = {
  active: { label: "Active", tone: "primary" },
  completed: { label: "Completed", tone: "success" },
};
const TABS = [
  { id: "contracts", label: "My Contracts", icon: FolderKanban },
  { id: "specs", label: "Open Specs", icon: FileSearch },
  { id: "bids", label: "My Bids", icon: Gavel },
] as const;

export default function FreelancerContractsPage() {
  return <React.Suspense><Contracts /></React.Suspense>;
}

function Contracts() {
  const tab = useSearchParams().get("tab") ?? "contracts";
  return (
    <>
      <nav aria-label="Contracts sections" className="-mx-1 mb-4 flex gap-1.5 overflow-x-auto px-1 pb-1 [scrollbar-width:none] sm:mb-5">
        {TABS.map(({ id, label, icon: Icon }) => {
          const on = tab === id;
          return (
            <Link key={id} href={id === "contracts" ? "/freelancer/contracts" : `/freelancer/contracts?tab=${id}`} aria-current={on ? "page" : undefined}
              className={cn("inline-flex h-10 shrink-0 items-center gap-2 rounded-full border px-4 text-sm font-medium transition-colors",
                on ? "border-primary/50 bg-primary/10 text-primary shadow-[0_0_0_1px_hsl(var(--primary)/0.15)]" : "border-border bg-card/70 text-muted-foreground hover:border-primary/40 hover:text-foreground")}>
              <Icon className="size-4" aria-hidden />{label}
            </Link>
          );
        })}
      </nav>
      {tab === "specs" ? <OpenSpecsPage /> : tab === "bids" ? <MyBidsPage /> : <ContractsList />}
    </>
  );
}

function ContractsList() {
  const { toast } = useToast();
  const router = useRouter();
  const pool = usePool<Contract[]>("/api/pool/my-contracts", demoRows);
  const [ask, setAsk] = React.useState<{ specId: string; title: string; to: string } | null>(null);
  const [notes, setNotes] = React.useState<Record<string, string>>({});
  const [busy, setBusy] = React.useState("");
  const [filter, setFilter] = React.useState<Filter>("all");
  const contracts = React.useMemo(() => [...(pool.data ?? [])].sort((a, b) =>
    (a.status === "active" ? 0 : 1) - (b.status === "active" ? 0 : 1) || (a.deadline ?? "9").localeCompare(b.deadline ?? "9")), [pool.data]);

  const deliver = async (contract: Contract, milestone: Milestone) => {
    const key = `${contract.id}:${milestone.id}`;
    setBusy(key);
    const res = await poolAction(`/api/pool/contracts/${encodeURIComponent(contract.id)}/milestones/${encodeURIComponent(milestone.id)}/deliver`, { note: notes[key] ?? "" });
    setBusy("");
    if (res.error) { toast({ title: "Couldn't mark it delivered", description: res.error }); return; }
    setNotes((n) => { const { [key]: _, ...rest } = n; return rest; });
    toast({ title: "Sent for review", description: `"${milestone.title}" is with your agency.`, variant: "success" });
    pool.reload();
  };

  const all = contracts.flatMap((c) => c.milestones);
  const active = contracts.filter((c) => c.status === "active");
  const needsAction = (c: Contract) => c.status === "active" && c.milestones.some((m) => m.status === "pending");
  const shown = contracts.filter((c) => filter === "all" ? true : filter === "active" ? c.status === "active" : filter === "action" ? needsAction(c) : c.status === "completed");
  const paidOut = all.filter((m) => m.status === "approved").reduce((a, m) => a + (m.amount || 0), 0);

  return (
    <div className="space-y-5" data-testid="my-contracts">
      <SectionHero
        eyebrow="Freelancer pool"
        icon={FolderKanban}
        title="My"
        accent="Contracts"
        description="Contracts awarded to you through the blind-auction process. Deliver each milestone; your agency reviews it."
        pulse={!pool.loading && !pool.error ? [
          { label: "Contract value", value: formatCurrency(contracts.reduce((a, c) => a + (c.value || 0), 0)), icon: Wallet, hint: `${active.length} active`, href: "/freelancer/earnings" },
          { label: "To deliver", value: String(all.filter((m) => m.status === "pending").length), icon: Send, hint: "milestones open", tone: all.some((m) => m.status === "pending") ? "warning" : "default" },
          { label: "Awaiting review", value: String(all.filter((m) => m.status === "delivered").length), icon: Hourglass, hint: "milestones delivered" },
          { label: "Approved", value: formatCurrency(paidOut), icon: CheckCircle2, hint: `${contracts.reduce((a, c) => a + c.milestonesDone, 0)} milestones approved`, tone: paidOut ? "success" : "default", href: "/freelancer/earnings" },
        ] : undefined}
      />

      <LoadState loading={pool.loading} error={pool.error} onRetry={pool.reload} />
      {!pool.loading && !pool.error && (contracts.length ? (
        <>
          <FilterChips label="Filter contracts" value={filter} onChange={setFilter} chips={[
            { id: "all", label: "All", count: contracts.length },
            { id: "action", label: "To deliver", count: contracts.filter(needsAction).length, tone: "warning" },
            { id: "active", label: "Active", count: active.length, tone: "primary" },
            { id: "completed", label: "Completed", count: contracts.filter((c) => c.status === "completed").length, tone: "success" },
          ]} />
          {shown.length === 0 ? (
            <p className="rounded-2xl border border-dashed p-8 text-center text-sm text-muted-foreground">No contracts in this view. <button type="button" className="font-medium text-primary hover:underline" onClick={() => setFilter("all")}>Show all</button></p>
          ) : (
            <ul className="space-y-4" aria-label="Contracts">
              {shown.map((c) => (
                <ContractCard key={c.id} contract={c} busy={busy} notes={notes}
                  onNote={(key, v) => setNotes((n) => ({ ...n, [key]: v }))}
                  onDeliver={(m) => void deliver(c, m)}
                  onAsk={API_URL && c.specId ? () => setAsk({ specId: c.specId, title: c.title, to: "your agency" }) : undefined} />
              ))}
            </ul>
          )}
        </>
      ) : (
        <EmptyPanel icon={FolderKanban} title="No contracts yet"
          action={<>
            <Button asChild variant="gradient"><Link href="/freelancer/contracts?tab=specs"><FileSearch /> Browse open specs</Link></Button>
            <Button asChild variant="outline"><Link href="/freelancer/contracts?tab=bids"><Gavel /> See my bids</Link></Button>
          </>}>
          When an agency awards one of your bids, the contract and its milestones appear here, with deadlines and what to deliver next.
        </EmptyPanel>
      ))}

      <StartConversationDialog target={ask} onClose={() => setAsk(null)}
        onStarted={(id) => { setAsk(null); router.push(`/freelancer/messages?thread=${encodeURIComponent(id)}`); }} />
    </div>
  );
}

function ContractCard({ contract: c, busy, notes, onNote, onDeliver, onAsk }: {
  contract: Contract; busy: string; notes: Record<string, string>; onNote: (key: string, v: string) => void;
  onDeliver: (m: Milestone) => void; onAsk?: () => void;
}) {
  const [open, setOpen] = React.useState(c.status === "active");
  const [brief, setBrief] = React.useState(false);
  const st = CONTRACT[c.status] ?? { label: c.status, tone: "muted" as Tone };
  const due = c.status === "active" ? dueLabel(c.deadline) : null;
  const next = c.milestones.find((m) => m.status === "pending");
  const inReview = c.milestones.filter((m) => m.status === "delivered").length;
  const approvedValue = c.milestones.filter((m) => m.status === "approved").reduce((a, m) => a + (m.amount || 0), 0);
  const callout = c.status === "completed"
    ? { tone: "success" as Tone, icon: CheckCircle2, text: `Completed${c.completedAt ? ` on ${formatDate(c.completedAt)}` : ""}. Every milestone was approved.` }
    : next ? { tone: (next.rejectionNote ? "warning" : "primary") as Tone, icon: next.rejectionNote ? RotateCcw : Send, text: next.rejectionNote ? `Next: rework "${next.title}" and deliver it again.` : `Next: deliver "${next.title}" (${formatCurrency(next.amount)}).` }
    : inReview ? { tone: "info" as Tone, icon: Hourglass, text: `${inReview} milestone${inReview === 1 ? " is" : "s are"} with your agency for review.` }
    : null;

  return (
    <li className={cn("panel overflow-hidden", c.status === "completed" && "opacity-95")} data-testid="contract-card">
      <div className="space-y-4 p-4 sm:p-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            <div className="mb-1 flex flex-wrap items-center gap-1.5">
              <StatusPill tone={st.tone} pulse={c.status === "active"}>{st.label}</StatusPill>
              {due && due.tone !== "muted" && <StatusPill tone={due.tone}>{due.text}</StatusPill>}
            </div>
            <h3 className="text-lg font-semibold leading-snug tracking-tight">{c.title}</h3>
            <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1">
              {c.deadline && <Meta icon={CalendarClock}>Deadline {formatDate(c.deadline)}{due && due.tone === "muted" ? ` · ${due.text}` : ""}</Meta>}
              {c.createdAt && <Meta icon={Clock}>Awarded {formatRelative(c.createdAt)}</Meta>}
              {c.hours ? <Meta icon={Layers}>{c.hours}h × {formatCurrency(c.rate)}/h</Meta> : null}
            </div>
          </div>
          <div className="flex items-center justify-between gap-3 sm:flex-col sm:items-end sm:justify-start">
            <div className="sm:text-right">
              <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Contract value</p>
              <p className="text-2xl font-bold tabular-nums tracking-tight">{formatCurrency(c.value)}</p>
            </div>
            {onAsk && <Button size="sm" variant="outline" onClick={onAsk}><MessageSquare /> Message agency</Button>}
          </div>
        </div>

        <div>
          <div className="mb-1.5 flex items-center justify-between text-xs text-muted-foreground">
            <span>{c.milestonesDone}/{c.milestonesTotal} milestones approved</span>
            <span className="tabular-nums">{formatCurrency(approvedValue)} of {formatCurrency(c.value)}</span>
          </div>
          <MilestoneBar milestones={c.milestones} total={c.milestonesTotal} done={c.milestonesDone} />
        </div>

        {callout && (
          <div className={cn("flex items-start gap-2 rounded-xl border px-3 py-2.5 text-sm",
            callout.tone === "success" ? "border-success/30 bg-success/[0.06]" : callout.tone === "warning" ? "border-warning/35 bg-warning/[0.07]" : callout.tone === "info" ? "border-sky-500/30 bg-sky-500/[0.06]" : "border-primary/25 bg-primary/[0.05]")}>
            <callout.icon className={cn("mt-0.5 size-4 shrink-0", callout.tone === "success" ? "text-success" : callout.tone === "warning" ? "text-warning" : callout.tone === "info" ? "text-sky-600 dark:text-sky-400" : "text-primary")} aria-hidden />
            <span>{callout.text}</span>
          </div>
        )}

        {c.status === "active" && <ContractFunding id={c.id} title={c.title} />}

        {(c.summary || (c.stack ?? []).length > 0) && (
          <div>
            <button type="button" onClick={() => setBrief((v) => !v)} aria-expanded={brief} className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline">
              <ChevronDown className={cn("size-4 transition-transform", brief && "rotate-180")} aria-hidden /> {brief ? "Hide the brief" : "Show the brief"}
            </button>
            {brief && (
              <div className="mt-2 space-y-2 rounded-xl border bg-muted/30 p-3 text-sm">
                {c.summary && <p className="whitespace-pre-wrap text-foreground/90">{c.summary}</p>}
                {(c.stack ?? []).length > 0 && <div className="flex flex-wrap gap-1.5">{c.stack!.map((t) => <span key={t} className="rounded-full bg-background px-2 py-0.5 text-[11px] font-medium ring-1 ring-border">{t}</span>)}</div>}
              </div>
            )}
          </div>
        )}
      </div>

      {c.milestones.length > 0 && (
        <div className="border-t border-border/60">
          <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
            className="flex w-full items-center justify-between px-4 py-3 text-left text-sm font-semibold hover:bg-muted/30 sm:px-5">
            <span>Milestones <span className="font-normal text-muted-foreground">· {c.milestones.length}</span></span>
            <ChevronDown className={cn("size-4 text-muted-foreground transition-transform", open && "rotate-180")} aria-hidden />
          </button>
          {open && (
            <ol className="divide-y border-t border-border/60">
              {c.milestones.map((m, i) => {
                const key = `${c.id}:${m.id}`;
                const ms = MILESTONE[m.status] ?? { label: m.status, tone: "muted" as Tone };
                return (
                  <li key={m.id} className="space-y-2.5 px-4 py-3.5 sm:px-5" data-testid="milestone-row">
                    <div className="flex items-start gap-3">
                      <span className={cn("mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold",
                        m.status === "approved" ? "bg-success text-success-foreground" : m.status === "delivered" ? "bg-sky-500/15 text-sky-600 dark:text-sky-400" : "bg-muted text-muted-foreground")}>
                        {m.status === "approved" ? <CheckCircle2 className="size-3.5" aria-hidden /> : i + 1}
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="font-medium">{m.title} <span className="font-normal text-muted-foreground">· {formatCurrency(m.amount)}</span></p>
                          <StatusPill tone={ms.tone}>{ms.label}</StatusPill>
                        </div>
                        <p className="mt-0.5 text-xs text-muted-foreground">
                          {m.approvedAt ? `Approved ${formatDate(m.approvedAt)}` : m.deliveredAt && m.status === "delivered" ? `Delivered ${formatRelative(m.deliveredAt)}` : m.sentBackAt && m.status === "pending" ? `Sent back ${formatRelative(m.sentBackAt)}` : m.status === "pending" ? "Not delivered yet" : ""}
                        </p>
                      </div>
                    </div>
                    {m.rejectionNote && m.status === "pending" && <p className="ml-9 rounded-lg border border-warning/30 bg-warning/10 p-2.5 text-xs"><b>Changes requested:</b> {m.rejectionNote}</p>}
                    {m.deliveryNote && m.status !== "pending" && <p className="ml-9 rounded-lg bg-muted/50 p-2.5 text-xs text-muted-foreground"><span className="font-medium text-foreground">Your delivery note:</span> {m.deliveryNote}</p>}
                    {m.status === "pending" && c.status === "active" && API_URL && (
                      <div className="ml-9 flex flex-col gap-2 sm:flex-row sm:items-start">
                        <Textarea rows={2} maxLength={2000} placeholder="Delivery note: what you did, where to find it (optional)" aria-label={`Delivery note for ${m.title}`}
                          value={notes[key] ?? ""} onChange={(e) => onNote(key, e.target.value)} className="min-h-[72px]" />
                        <Button size="sm" variant="gradient" className="h-10 shrink-0" disabled={busy === key} onClick={() => onDeliver(m)}>
                          {busy === key ? <Loader2 className="animate-spin" /> : <CheckCircle2 />} Mark delivered
                        </Button>
                      </div>
                    )}
                    {m.status === "delivered" && <p className="ml-9 text-xs text-muted-foreground">Waiting for your agency to review.</p>}
                  </li>
                );
              })}
            </ol>
          )}
        </div>
      )}
    </li>
  );
}

/** One segment per milestone, coloured by its status; falls back to a plain bar when the list isn't there (demo). */
function MilestoneBar({ milestones, total, done }: { milestones: Milestone[]; total: number; done: number }) {
  if (!milestones.length) {
    const pct = total ? (done / total) * 100 : 0;
    return <div className="h-2 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-success" style={{ width: `${pct}%` }} /></div>;
  }
  const sum = milestones.reduce((a, m) => a + (m.amount || 0), 0) || 1;
  return (
    <div className="flex h-2 gap-0.5 overflow-hidden rounded-full" role="img" aria-label={`${done} of ${total} milestones approved`}>
      {milestones.map((m) => (
        <span key={m.id} title={`${m.title}: ${MILESTONE[m.status]?.label ?? m.status}`}
          className={cn("h-full min-w-[6px]", m.status === "approved" ? "bg-success" : m.status === "delivered" ? "bg-sky-500" : "bg-muted")}
          style={{ flexGrow: (m.amount || 0) / sum, flexBasis: 0 }} />
      ))}
    </div>
  );
}

