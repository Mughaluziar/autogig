"use client";
import * as React from "react";
import Link from "next/link";
import {
  Activity, ArrowRight, Award, CheckCircle2, CircleDashed, FileText, Gavel, Pencil, Search, Send, Trophy, XCircle, Zap,
} from "lucide-react";
import { SectionHero } from "@/components/shared/section-hero";
import { LoadState } from "@/components/shared/load-state";
import { EmptyPanel, FilterChips, Panel, StatusPill, type Tone } from "@/components/shared/kit";
import { DataTable, type Column } from "@/components/dashboard/data-table";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { freelancerMyBids as demoBids } from "@/lib/mock-data";
import { usePool, type BidCredits, type PoolBid, type PoolContract } from "@/lib/pool";
import { cn, formatCurrency, formatDate, formatRelative } from "@/lib/utils";

type Bid = PoolBid & { updatedAt?: string | null; decidedAt?: string | null };
type Filter = "all" | "submitted" | "awarded" | "rejected";

const STATUS: Record<string, { label: string; tone: Tone; icon: typeof Send }> = {
  submitted: { label: "Submitted", tone: "primary", icon: Send },
  awarded: { label: "Awarded", tone: "success", icon: Trophy },
  rejected: { label: "Not selected", tone: "muted", icon: XCircle },
};
const statusOf = (s: string) => STATUS[s.toLowerCase()] ?? { label: s, tone: "muted" as Tone, icon: CircleDashed };
const edited = (b: Bid) => !!b.updatedAt && !!b.submitted && Date.parse(b.updatedAt) - Date.parse(b.submitted) > 1000;

export default function FreelancerBidsPage() {
  const pool = usePool<Bid[]>("/api/pool/my-bids", demoBids as unknown as Bid[]);
  const contracts = usePool<PoolContract[]>("/api/pool/my-contracts", []);
  const credit = usePool<BidCredits>("/api/pool/bid-credits", null);
  const [filter, setFilter] = React.useState<Filter>("all");
  const [open, setOpen] = React.useState<Bid | null>(null);
  const bids = React.useMemo(() => [...(pool.data ?? [])].sort((a, b) => (b.submitted ?? "").localeCompare(a.submitted ?? "")), [pool.data]);

  const count = (s: string) => bids.filter((b) => b.status.toLowerCase() === s).length;
  const awarded = count("awarded"), rejected = count("rejected"), live = count("submitted");
  const decided = awarded + rejected;
  const contractFor = (b: Bid) => (contracts.data ?? []).find((c) => c.specId === b.specId) ?? null;
  const shown = filter === "all" ? bids : bids.filter((b) => b.status.toLowerCase() === filter);
  const credits = credit.data;

  const columns: Column<Bid>[] = [
    { key: "spec", header: "Spec", render: (r) => (
      <span className="flex min-w-0 flex-col">
        <span className="font-medium">{r.spec}</span>
        {r.note && <span className="line-clamp-1 max-w-xs text-xs font-normal text-muted-foreground">&ldquo;{r.note}&rdquo;</span>}
      </span>
    ) },
    { key: "offer", header: "Offer", render: (r) => <span className="whitespace-nowrap tabular-nums text-muted-foreground">{r.hours}h × {formatCurrency(r.rate)}/h</span> },
    { key: "total", header: "Total", render: (r) => <span className="font-semibold tabular-nums">{formatCurrency(r.total)}</span> },
    { key: "status", header: "Status", render: (r) => <StatusPill tone={statusOf(r.status).tone}>{statusOf(r.status).label}</StatusPill> },
    { key: "submitted", header: "Submitted", render: (r) => <span className="whitespace-nowrap text-muted-foreground">{r.submitted ? formatDate(r.submitted) : "—"}</span> },
    { key: "action", header: "", className: "text-right", render: (r) => {
      const c = r.status === "awarded" ? contractFor(r) : null;
      return c
        ? <Button asChild size="sm" variant="outline" onClick={(e) => e.stopPropagation()}><Link href="/freelancer/contracts">Open contract <ArrowRight /></Link></Button>
        : <Button size="sm" variant="ghost" onClick={(e) => { e.stopPropagation(); setOpen(r); }}>Details</Button>;
    } },
  ];

  return (
    <div className="space-y-5" data-testid="my-bids">
      <SectionHero
        eyebrow="Freelancer pool"
        icon={Gavel}
        title="My"
        accent="Bids"
        description="All your bids across the blind-auction pool: what you offered, where each stands, and the contracts they turned into."
        actions={<Button asChild variant="gradient" className="h-10 rounded-full px-5"><Link href="/freelancer/contracts?tab=specs"><Search /> Find open specs</Link></Button>}
        pulse={!pool.loading && !pool.error ? [
          { label: "Total bids", value: String(bids.length), icon: FileText, hint: `${live} awaiting a decision` },
          { label: "Open bid value", value: formatCurrency(bids.filter((b) => b.status === "submitted").reduce((a, b) => a + (b.total || 0), 0)), icon: Send, href: "/freelancer/contracts?tab=specs", hint: "Edit or withdraw on Open Specs" },
          { label: "Awarded", value: String(awarded), icon: Trophy, href: "/freelancer/contracts", tone: awarded ? "success" : "default",
            hint: decided ? `${Math.round((awarded / decided) * 100)}% of ${decided} decided` : "No decisions yet" },
          { label: "Bid credits", value: !credits || !credits.enabled ? "Free" : credits.unlimited ? "Unlimited" : String(credits.left), icon: Zap, href: "/freelancer/billing",
            tone: credits && credits.enabled && !credits.unlimited && credits.left <= 0 ? "warning" : "default", hint: credits?.enabled ? `${credits.plan} plan` : "Bidding costs nothing" },
        ] : undefined}
      />

      <LoadState loading={pool.loading} error={pool.error} onRetry={pool.reload} />
      {!pool.loading && !pool.error && (bids.length ? (
        <div className="grid gap-5 xl:grid-cols-3">
          <div className="min-w-0 space-y-3 xl:col-span-2">
            <FilterChips label="Filter bids by status" value={filter} onChange={setFilter} chips={[
              { id: "all", label: "All", count: bids.length },
              { id: "submitted", label: "Submitted", count: live, tone: "primary" },
              { id: "awarded", label: "Awarded", count: awarded, tone: "success" },
              { id: "rejected", label: "Not selected", count: rejected },
            ]} />
            <DataTable columns={columns} data={shown} searchKeys={["spec", "note"]} searchPlaceholder="Search bids..." onRowClick={setOpen} />
          </div>
          <div className="space-y-5">
            <AwardedPanel bids={bids.filter((b) => b.status === "awarded")} contractFor={contractFor} />
            <ActivityPanel bids={bids} onOpen={setOpen} />
          </div>
        </div>
      ) : (
        <EmptyPanel icon={Gavel} title="No bids yet"
          action={<Button asChild variant="gradient"><Link href="/freelancer/contracts?tab=specs"><Search /> Browse open specs</Link></Button>}>
          Bid on an open spec and it appears here, with its status and, when an agency awards it, the contract it became.
        </EmptyPanel>
      ))}

      <BidDetail bid={open} contract={open ? contractFor(open) : null} credits={credits} onClose={() => setOpen(null)} />
    </div>
  );
}

function AwardedPanel({ bids, contractFor }: { bids: Bid[]; contractFor: (b: Bid) => PoolContract | null }) {
  return (
    <Panel icon={Award} tone="success" title="Awarded contracts" description="Bids an agency picked, and how the work is going.">
      {bids.length === 0 ? (
        <p className="rounded-xl border border-dashed p-4 text-center text-sm text-muted-foreground">None yet. When an agency awards a bid, its contract shows here.</p>
      ) : (
        <ul className="space-y-2">
          {bids.map((b) => {
            const c = contractFor(b);
            const pct = c && c.milestonesTotal ? (c.milestonesDone / c.milestonesTotal) * 100 : 0;
            return (
              <li key={b.id}>
                <Link href="/freelancer/contracts" className="block rounded-xl border bg-background/50 p-3 transition-colors hover:border-success/40 hover:bg-success/[0.04]">
                  <div className="flex items-start justify-between gap-2">
                    <p className="min-w-0 truncate text-sm font-medium">{b.spec}</p>
                    <span className="shrink-0 text-sm font-semibold tabular-nums">{formatCurrency(c?.value ?? b.total)}</span>
                  </div>
                  {c ? (
                    <>
                      <p className="mt-0.5 text-xs text-muted-foreground">{c.milestonesDone}/{c.milestonesTotal} milestones approved · {c.status}</p>
                      <Progress value={pct} className="mt-2 h-1.5" indicatorClassName="bg-success" />
                    </>
                  ) : <p className="mt-0.5 text-xs text-muted-foreground">Contract is being set up.</p>}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

type Event = { id: string; at: string; icon: typeof Send; tone: Tone; text: React.ReactNode; bid: Bid };

/** Placed, edited and decided, newest first, from the dates on each bid. */
function ActivityPanel({ bids, onOpen }: { bids: Bid[]; onOpen: (b: Bid) => void }) {
  const events: Event[] = [];
  for (const b of bids) {
    if (b.submitted) events.push({ id: `${b.id}:p`, at: b.submitted, icon: Send, tone: "primary", text: <>You bid {formatCurrency(b.total)} on <strong className="font-medium text-foreground">{b.spec}</strong></>, bid: b });
    if (edited(b) && b.updatedAt) events.push({ id: `${b.id}:e`, at: b.updatedAt, icon: Pencil, tone: "info", text: <>You edited your bid on <strong className="font-medium text-foreground">{b.spec}</strong></>, bid: b });
    if (b.decidedAt && b.status === "awarded") events.push({ id: `${b.id}:a`, at: b.decidedAt, icon: Trophy, tone: "success", text: <><strong className="font-medium text-foreground">{b.spec}</strong> was awarded to you</>, bid: b });
    if (b.decidedAt && b.status === "rejected") events.push({ id: `${b.id}:r`, at: b.decidedAt, icon: XCircle, tone: "muted", text: <>Another bid was chosen for <strong className="font-medium text-foreground">{b.spec}</strong>, or the spec closed</>, bid: b });
  }
  events.sort((a, b) => b.at.localeCompare(a.at));
  return (
    <Panel icon={Activity} tone="info" title="Activity">
      {events.length === 0 ? <p className="text-sm text-muted-foreground">Nothing yet.</p> : (
        <ol className="relative space-y-3 before:absolute before:bottom-2 before:left-[13px] before:top-2 before:w-px before:bg-border">
          {events.slice(0, 8).map((e) => (
            <li key={e.id} className="relative flex gap-3">
              <span className={cn("relative z-10 flex size-7 shrink-0 items-center justify-center rounded-full ring-4 ring-card",
                e.tone === "success" ? "bg-success/15 text-success" : e.tone === "primary" ? "bg-primary/15 text-primary" : e.tone === "info" ? "bg-sky-500/15 text-sky-600 dark:text-sky-400" : "bg-muted text-muted-foreground")}>
                <e.icon className="size-3.5" aria-hidden />
              </span>
              <button type="button" onClick={() => onOpen(e.bid)} className="min-w-0 flex-1 text-left">
                <span className="block text-sm text-muted-foreground">{e.text}</span>
                <span className="block text-[11px] text-muted-foreground/80">{formatRelative(e.at)}</span>
              </button>
            </li>
          ))}
        </ol>
      )}
    </Panel>
  );
}

function BidDetail({ bid, contract, credits, onClose }: { bid: Bid | null; contract: PoolContract | null; credits: BidCredits | null; onClose: () => void }) {
  if (!bid) return null;
  const st = statusOf(bid.status);
  const used = credits?.used.find((u) => u.specId === bid.specId);
  const creditText = !used ? null : used.credit === "plan" ? "Covered by your Pro plan" : used.credit === "refunded" ? "1 bid credit, refunded (the spec closed without a hire)" : "1 bid credit";
  const steps = [
    { label: "Bid placed", at: bid.submitted, done: true, icon: Send },
    ...(edited(bid) ? [{ label: "Bid edited", at: bid.updatedAt, done: true, icon: Pencil }] : []),
    { label: bid.status === "awarded" ? "Awarded to you" : bid.status === "rejected" ? "Not selected" : "Waiting for the agency's decision",
      at: bid.decidedAt, done: bid.status !== "submitted", icon: bid.status === "awarded" ? Trophy : bid.status === "rejected" ? XCircle : CircleDashed },
  ];
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <div className="pr-8"><StatusPill tone={st.tone}>{st.label}</StatusPill></div>
        <DialogTitle className="pr-8">{bid.spec}</DialogTitle>
        <DialogDescription>Only the agency that posted this spec sees your bid.</DialogDescription>
      </DialogHeader>
      <div className="space-y-4 text-sm">
        <dl className="grid grid-cols-3 gap-2 rounded-xl bg-muted/40 p-3 text-center">
          <div><dt className="text-[10px] uppercase tracking-wider text-muted-foreground">Hours</dt><dd className="font-semibold tabular-nums">{bid.hours}h</dd></div>
          <div><dt className="text-[10px] uppercase tracking-wider text-muted-foreground">Rate</dt><dd className="font-semibold tabular-nums">{formatCurrency(bid.rate)}/h</dd></div>
          <div><dt className="text-[10px] uppercase tracking-wider text-muted-foreground">Total</dt><dd className="text-base font-bold tabular-nums">{formatCurrency(bid.total)}</dd></div>
        </dl>
        {bid.note && <div><p className="text-xs font-medium text-muted-foreground">Your note</p><p className="mt-1 whitespace-pre-wrap rounded-xl border bg-background/50 p-3">{bid.note}</p></div>}
        <ol className="space-y-2.5">
          {steps.map((s) => (
            <li key={s.label} className="flex items-center gap-2.5">
              <span className={cn("flex size-6 items-center justify-center rounded-full", s.done ? "bg-primary/10 text-primary" : "bg-muted text-muted-foreground")}><s.icon className="size-3.5" aria-hidden /></span>
              <span className="flex-1">{s.label}</span>
              {s.at && <span className="text-xs text-muted-foreground">{formatDate(s.at)}</span>}
            </li>
          ))}
        </ol>
        {creditText && <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><Zap className="size-3.5 text-primary" aria-hidden />{creditText}</p>}
        {contract && (
          <div className="rounded-xl border border-success/25 bg-success/[0.06] p-3">
            <p className="flex items-center gap-1.5 font-medium"><CheckCircle2 className="size-4 text-success" aria-hidden /> Contract {contract.status} · {formatCurrency(contract.value)}</p>
            <p className="mt-0.5 text-xs text-muted-foreground">{contract.milestonesDone}/{contract.milestonesTotal} milestones approved</p>
          </div>
        )}
      </div>
      <DialogFooter className="flex-col-reverse gap-2 sm:flex-row">
        <Button variant="outline" onClick={onClose}>Close</Button>
        {contract ? <Button asChild variant="gradient"><Link href="/freelancer/contracts">Open contract <ArrowRight /></Link></Button>
          : bid.status === "submitted" ? <Button asChild variant="gradient"><Link href="/freelancer/contracts?tab=specs"><Pencil /> Edit or withdraw</Link></Button> : null}
      </DialogFooter>
    </Dialog>
  );
}
