"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  CalendarClock, CheckCircle2, Clock, DollarSign, EyeOff, FileSearch, Gavel, Info, Layers, Loader2, MessageSquare,
  Sparkles, Undo2, Users, Zap,
} from "lucide-react";
import { SectionHero } from "@/components/shared/section-hero";
import { LoadState } from "@/components/shared/load-state";
import { EmptyPanel, FilterChips, Meta, Notice, SearchField, StatusPill, dueLabel, type Chip } from "@/components/shared/kit";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useToast } from "@/components/ui/toast";
import { StartConversationDialog } from "@/components/messages/inbox";
import { freelancerOpenSpecs as demoSpecs } from "@/lib/mock-data";
import { API_URL } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { poolAction, usePool, type BidCredits, type PoolSpec } from "@/lib/pool";
import { cn, formatCurrency, formatDate, formatRelative } from "@/lib/utils";

type Spec = PoolSpec & { createdAt?: string };
type Filter = "all" | "new" | "mine" | "match" | "soon";
type Sort = "deadline" | "newest" | "fewest" | "rate";

const NEW_HOURS = 48;
const isNew = (s: Spec) => !!s.createdAt && Date.now() - Date.parse(s.createdAt) < NEW_HOURS * 3_600_000;
const soon = (s: Spec) => { const d = dueLabel(s.deadline); return !!d && d.tone !== "muted"; };
const lower = (xs: string[] | undefined) => (xs ?? []).map((x) => x.toLowerCase());

export default function FreelancerSpecsPage() {
  const { toast } = useToast();
  const router = useRouter();
  const { user } = useAuth();
  const mySkills = React.useMemo(() => lower((user?.profile as { skills?: string[] } | undefined)?.skills), [user?.profile]);
  const pool = usePool<Spec[]>("/api/pool/specs", demoSpecs as unknown as Spec[]);
  const credit = usePool<BidCredits>("/api/pool/bid-credits", null);
  const [target, setTarget] = React.useState<Spec | null>(null);
  const [detail, setDetail] = React.useState<Spec | null>(null);
  const [withdrawing, setWithdrawing] = React.useState<Spec | null>(null);
  const [ask, setAsk] = React.useState<{ specId: string; title: string; to: string } | null>(null);
  const [query, setQuery] = React.useState("");
  const [filter, setFilter] = React.useState<Filter>("all");
  const [sort, setSort] = React.useState<Sort>("deadline");
  const [busy, setBusy] = React.useState(false);

  const specs = pool.data ?? [];
  const matchesOf = React.useCallback((s: Spec) => (s.stack ?? []).filter((t) => mySkills.includes(t.toLowerCase())), [mySkills]);

  const withdraw = async (spec: Spec) => {
    setBusy(true);
    const res = await poolAction(`/api/pool/specs/${encodeURIComponent(spec.id)}/bid`, undefined, "DELETE");
    setBusy(false);
    setWithdrawing(null);
    if (res.error) { toast({ title: "Couldn't withdraw", description: res.error }); return; }
    toast({ title: "Bid withdrawn", description: `"${spec.title}". Bidding on it again later is free.` });
    pool.reload();
  };

  const q = query.trim().toLowerCase();
  const shown = specs
    .filter((s) => !q || s.title.toLowerCase().includes(q) || (s.summary ?? "").toLowerCase().includes(q) || lower(s.stack).some((t) => t.includes(q)))
    .filter((s) => filter === "all" ? true : filter === "new" ? !s.myBid : filter === "mine" ? !!s.myBid : filter === "match" ? matchesOf(s).length > 0 : soon(s))
    .sort((a, b) => sort === "deadline" ? a.deadline.localeCompare(b.deadline)
      : sort === "newest" ? (b.createdAt ?? "").localeCompare(a.createdAt ?? "")
      : sort === "fewest" ? a.bidsIn - b.bidsIn
      : (b.maxRate ?? 0) - (a.maxRate ?? 0));

  const mine = specs.filter((s) => s.myBid);
  const chips: Chip<Filter>[] = [
    { id: "all", label: "All open", count: specs.length },
    { id: "new", label: "Not bid yet", count: specs.length - mine.length },
    { id: "mine", label: "My bids", count: mine.length, tone: "success" },
    ...(mySkills.length ? [{ id: "match" as const, label: "Matches my skills", count: specs.filter((s) => matchesOf(s).length > 0).length, tone: "primary" as const }] : []),
    { id: "soon", label: "Closing soon", count: specs.filter(soon).length, tone: "warning" },
  ];
  const credits = credit.data;

  return (
    <div className="space-y-5" data-testid="open-specs">
      <SectionHero
        eyebrow="Freelancer pool"
        icon={Gavel}
        title="Open"
        accent="Specs"
        description="Work agencies have broadcast to the freelancer pool. Bids are blind: you see how many bids are in, never anyone else's."
        pulse={!pool.loading && !pool.error ? [
          { label: "Open specs", value: String(specs.length), icon: Layers, hint: `${specs.filter(isNew).length} posted in the last 2 days` },
          { label: "Your bids", value: String(mine.length), icon: Gavel, href: "/freelancer/contracts?tab=bids", hint: mine.length ? formatCurrency(mine.reduce((a, s) => a + (s.myBid?.total ?? 0), 0)) + " offered" : "None yet" },
          { label: "Bid credits", value: !credits || !credits.enabled ? "Free" : credits.unlimited ? "Unlimited" : String(credits.left), icon: Zap, href: "/freelancer/billing",
            tone: credits && credits.enabled && !credits.unlimited && credits.left <= 0 ? "warning" : "default", hint: credits?.enabled ? (credits.unlimited ? "Pro plan" : "1 per new spec") : "Bidding costs nothing" },
          { label: "Closing soon", value: String(specs.filter(soon).length), icon: CalendarClock, tone: specs.some(soon) ? "warning" : "default", hint: "Deadline within 3 days" },
        ] : undefined}
      />

      <div className="flex items-start gap-2.5 rounded-2xl border border-primary/20 bg-primary/[0.04] px-4 py-3 text-sm" data-testid="blind-notice">
        <EyeOff className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
        <p className="text-muted-foreground"><span className="font-medium text-foreground">Blind auction.</span> Other freelancers never see your bid, your name or your note, and you never see theirs. Only the agency that posted the spec sees the bids.</p>
      </div>

      <LoadState loading={pool.loading} error={pool.error} onRetry={pool.reload} />
      {!pool.loading && !pool.error && (specs.length ? (
        <>
          <div className="panel space-y-3 p-3 sm:p-4">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <SearchField value={query} onChange={setQuery} placeholder="Search specs..." label="Search specs" className="sm:max-w-sm sm:flex-1" />
              <div className="flex items-center gap-2 sm:ml-auto">
                <Label htmlFor="spec-sort" className="shrink-0 text-xs text-muted-foreground">Sort</Label>
                <Select id="spec-sort" value={sort} onChange={(e) => setSort(e.target.value as Sort)} className="h-10 sm:w-48">
                  <option value="deadline">Deadline, soonest</option>
                  <option value="newest">Newest first</option>
                  <option value="fewest">Fewest bids</option>
                  <option value="rate">Highest max rate</option>
                </Select>
              </div>
            </div>
            <FilterChips label="Filter specs" value={filter} onChange={setFilter} chips={chips} />
          </div>

          {shown.length === 0 ? (
            <p className="rounded-2xl border border-dashed p-8 text-center text-sm text-muted-foreground">
              No specs match. <button type="button" className="font-medium text-primary hover:underline" onClick={() => { setQuery(""); setFilter("all"); }}>Clear search and filters</button>
            </p>
          ) : (
            <ul className="grid gap-3 lg:grid-cols-2" aria-label="Open specs">
              {shown.map((s) => (
                <SpecCard key={s.id} spec={s} matches={matchesOf(s)} hasSkills={mySkills.length > 0}
                  onBid={() => setTarget(s)} onDetail={() => setDetail(s)}
                  onAsk={API_URL ? () => setAsk({ specId: s.id, title: s.title, to: "the agency" }) : undefined}
                  onWithdraw={s.myBid && API_URL ? () => setWithdrawing(s) : undefined} />
              ))}
            </ul>
          )}
        </>
      ) : (
        <EmptyPanel icon={FileSearch} title="No open specs right now"
          action={<><Button asChild variant="outline"><Link href="/freelancer/job-radar">Browse Job Radar</Link></Button><Button asChild variant="ghost"><Link href="/freelancer/profile">Polish your profile</Link></Button></>}>
          When an agency broadcasts a spec it appears here, with how many bids are in. Meanwhile, Job Radar finds work on public marketplaces.
        </EmptyPanel>
      ))}

      <SpecDetail spec={detail} matches={detail ? matchesOf(detail) : []} onClose={() => setDetail(null)}
        onBid={() => { const s = detail; setDetail(null); if (s) setTarget(s); }}
        onAsk={API_URL && detail ? () => { const s = detail; setDetail(null); setAsk({ specId: s.id, title: s.title, to: "the agency" }); } : undefined} />

      <BidDialog spec={target} credits={credit.data} onClose={() => setTarget(null)}
        onPlaced={(total, updated, title) => {
          toast({ title: updated ? "Bid updated" : "Bid placed", description: `${formatCurrency(total)} on "${title}". Other freelancers can't see it.`, variant: "success" });
          setTarget(null); pool.reload(); credit.reload();
        }}
        onRefused={() => credit.reload()} />

      <Dialog open={!!withdrawing} onOpenChange={(v) => !v && !busy && setWithdrawing(null)}>
        <DialogHeader>
          <DialogTitle>Withdraw your bid?</DialogTitle>
          <DialogDescription>Your {withdrawing?.myBid ? formatCurrency(withdrawing.myBid.total) : ""} bid on &ldquo;{withdrawing?.title}&rdquo; is taken out of the agency&apos;s list. You can bid on this spec again while it&apos;s open, at no extra credit.</DialogDescription>
        </DialogHeader>
        <DialogFooter className="flex-col-reverse gap-2 sm:flex-row">
          <Button variant="outline" onClick={() => setWithdrawing(null)} disabled={busy}>Keep my bid</Button>
          <Button variant="destructive" disabled={busy} onClick={() => withdrawing && void withdraw(withdrawing)}>{busy ? <Loader2 className="animate-spin" /> : <Undo2 />} Withdraw bid</Button>
        </DialogFooter>
      </Dialog>

      <StartConversationDialog target={ask} onClose={() => setAsk(null)}
        onStarted={(id) => { setAsk(null); router.push(`/freelancer/messages?thread=${encodeURIComponent(id)}`); }} />
    </div>
  );
}

function SkillChips({ stack, matches, hasSkills }: { stack: string[]; matches: string[]; hasSkills: boolean }) {
  if (!stack.length) return null;
  const m = lower(matches);
  return (
    <div className="flex flex-wrap gap-1.5" aria-label="Skills needed">
      {stack.map((t) => {
        const hit = m.includes(t.toLowerCase());
        return (
          <span key={t} className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset",
            hit ? "bg-primary/10 text-primary ring-primary/25" : "bg-muted text-muted-foreground ring-border")}
            title={hit ? "On your profile" : hasSkills ? "Not on your profile" : undefined}>
            {hit && <CheckCircle2 className="size-3" aria-hidden />}{t}
          </span>
        );
      })}
    </div>
  );
}

function SpecCard({ spec, matches, hasSkills, onBid, onDetail, onAsk, onWithdraw }: {
  spec: Spec; matches: string[]; hasSkills: boolean; onBid: () => void; onDetail: () => void; onAsk?: () => void; onWithdraw?: () => void;
}) {
  const due = dueLabel(spec.deadline);
  return (
    <li className={cn("panel card-hover flex flex-col gap-3.5 p-4 sm:p-5", spec.myBid && "border-success/30 dark:border-success/30")} data-testid="spec-card">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="mb-1 flex flex-wrap items-center gap-1.5">
            {isNew(spec) && <StatusPill tone="info">New</StatusPill>}
            {spec.myBid && <StatusPill tone="success">You bid</StatusPill>}
            {hasSkills && matches.length > 0 && <StatusPill tone="primary">{matches.length} of your skills</StatusPill>}
          </div>
          <button type="button" onClick={onDetail} className="text-left text-base font-semibold leading-snug tracking-tight hover:text-primary">{spec.title}</button>
          {spec.createdAt && <p className="mt-0.5 text-xs text-muted-foreground">Posted {formatRelative(spec.createdAt)}</p>}
        </div>
        <div className="shrink-0 text-right">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Bids in</p>
          <p className="flex items-center justify-end gap-1 text-lg font-bold tabular-nums"><Users className="size-4 text-muted-foreground" aria-hidden />{spec.bidsIn}</p>
        </div>
      </div>

      {spec.summary && <p className="line-clamp-2 text-sm text-muted-foreground">{spec.summary}</p>}
      <SkillChips stack={spec.stack ?? []} matches={matches} hasSkills={hasSkills} />

      <dl className="grid grid-cols-3 gap-2 rounded-xl bg-muted/40 p-2.5 text-center">
        <div><dt className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">Est. hours</dt><dd className="mt-0.5 text-sm font-semibold tabular-nums">{spec.estHours}h</dd></div>
        <div><dt className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">Max rate</dt><dd className="mt-0.5 text-sm font-semibold tabular-nums">{spec.maxRate ? `${formatCurrency(spec.maxRate)}/h` : "Open"}</dd></div>
        <div><dt className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">Deadline</dt><dd className="mt-0.5 text-sm font-semibold">{formatDate(spec.deadline)}</dd></div>
      </dl>
      {due && <Meta icon={Clock} tone={due.tone === "muted" ? undefined : due.tone} className="-mt-1.5">{due.text}</Meta>}

      {spec.myBid && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-success/25 bg-success/[0.06] px-3 py-2">
          <p className="text-sm"><span className="text-muted-foreground">Your bid </span><span className="font-semibold">{formatCurrency(spec.myBid.total)}</span>
            <span className="text-muted-foreground"> · {spec.myBid.hours}h × {formatCurrency(spec.myBid.rate)}/h</span></p>
          <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground"><EyeOff className="size-3" aria-hidden />Only the agency sees it</span>
        </div>
      )}

      <div className="mt-auto grid grid-cols-2 gap-2 pt-1 sm:flex sm:flex-wrap">
        <Button size="sm" variant="gradient" onClick={onBid} className="col-span-1"><Gavel /> {spec.myBid ? "Edit bid" : "Bid"}</Button>
        {onAsk ? <Button size="sm" variant="outline" onClick={onAsk} aria-label={`Ask the agency about ${spec.title}`}><MessageSquare /> Ask</Button>
          : <Button size="sm" variant="outline" onClick={onDetail}><Info /> Details</Button>}
        {onAsk && <Button size="sm" variant="ghost" onClick={onDetail}><Info /> Details</Button>}
        {onWithdraw && <Button size="sm" variant="ghost" className="text-muted-foreground hover:text-destructive sm:ml-auto" onClick={onWithdraw} aria-label={`Withdraw bid on ${spec.title}`}><Undo2 /> Withdraw</Button>}
      </div>
    </li>
  );
}

function SpecDetail({ spec, matches, onClose, onBid, onAsk }: { spec: Spec | null; matches: string[]; onClose: () => void; onBid: () => void; onAsk?: () => void }) {
  if (!spec) return null;
  const due = dueLabel(spec.deadline);
  const budget = spec.maxRate ? spec.maxRate * spec.estHours : null;
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <div className="flex flex-wrap gap-1.5 pr-8">{isNew(spec) && <StatusPill tone="info">New</StatusPill>}{spec.myBid && <StatusPill tone="success">You bid</StatusPill>}<StatusPill tone="muted">{spec.bidsIn} bid{spec.bidsIn === 1 ? "" : "s"} in</StatusPill></div>
        <DialogTitle className="pr-8">{spec.title}</DialogTitle>
        {spec.createdAt && <DialogDescription>Posted {formatRelative(spec.createdAt)} · open for bids</DialogDescription>}
      </DialogHeader>
      <div className="space-y-4 text-sm">
        {spec.summary ? <p className="whitespace-pre-wrap text-foreground/90">{spec.summary}</p> : <p className="text-muted-foreground">The agency didn&apos;t add a summary. Use Ask to get details before you bid.</p>}
        <SkillChips stack={spec.stack ?? []} matches={matches} hasSkills />
        <dl className="grid grid-cols-2 gap-2">
          {[
            { k: "Estimated effort", v: `${spec.estHours} hours`, icon: Clock },
            { k: "Agency's max rate", v: spec.maxRate ? `${formatCurrency(spec.maxRate)}/hour` : "Not set", icon: DollarSign },
            { k: "Deadline", v: `${formatDate(spec.deadline)}${due ? ` · ${due.text}` : ""}`, icon: CalendarClock },
            { k: "Budget ceiling", v: budget ? formatCurrency(budget) : "Open", icon: Sparkles },
          ].map((r) => (
            <div key={r.k} className="rounded-xl border bg-muted/30 p-2.5">
              <dt className="flex items-center gap-1.5 text-[11px] uppercase tracking-wider text-muted-foreground"><r.icon className="size-3.5" aria-hidden />{r.k}</dt>
              <dd className="mt-0.5 font-medium">{r.v}</dd>
            </div>
          ))}
        </dl>
        {spec.myBid && (
          <div className="rounded-xl border border-success/25 bg-success/[0.06] p-3">
            <p className="font-medium">Your bid: {formatCurrency(spec.myBid.total)} <span className="font-normal text-muted-foreground">({spec.myBid.hours}h × {formatCurrency(spec.myBid.rate)}/h)</span></p>
            {spec.myBid.note && <p className="mt-1 whitespace-pre-wrap text-muted-foreground">&ldquo;{spec.myBid.note}&rdquo;</p>}
          </div>
        )}
        <p className="flex items-start gap-1.5 text-xs text-muted-foreground"><EyeOff className="mt-0.5 size-3.5 shrink-0" aria-hidden />Blind auction: the number of bids is all anyone sees. Amounts, names and notes go only to the agency.</p>
      </div>
      <DialogFooter className="flex-col-reverse gap-2 sm:flex-row">
        {onAsk && <Button variant="outline" onClick={onAsk}><MessageSquare /> Ask the agency</Button>}
        <Button variant="gradient" onClick={onBid}><Gavel /> {spec.myBid ? "Edit bid" : "Place a bid"}</Button>
      </DialogFooter>
    </Dialog>
  );
}

const outOfCredits = (c: BidCredits | null) => Boolean(c && c.enabled && !c.unlimited && c.left <= 0);

/** Place or edit a bid: hours × rate, an optional note, and what it costs in credits (the server decides). */
function BidDialog({ spec, credits, onClose, onPlaced, onRefused }: {
  spec: Spec | null; credits: BidCredits | null; onClose: () => void;
  onPlaced: (total: number, updated: boolean, title: string) => void; onRefused: () => void;
}) {
  const [hours, setHours] = React.useState("");
  const [rate, setRate] = React.useState("");
  const [note, setNote] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  React.useEffect(() => {
    if (!spec) return;
    setHours(String(spec.myBid?.hours ?? spec.estHours));
    setRate(spec.myBid ? String(spec.myBid.rate) : "");
    setNote(spec.myBid?.note ?? "");
    setError("");
  }, [spec]);
  if (!spec) return null;
  // Editing, or bidding again on a spec you already paid a credit for, is free (the server decides; this only explains).
  const free = Boolean(spec.myBid || credits?.used.some((u) => u.specId === spec.id));
  const total = (Number(hours) || 0) * (Number(rate) || 0);
  const overMax = !!spec.maxRate && Number(rate) > spec.maxRate;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!API_URL) { setError("Bidding needs the backend, which isn't connected in this demo build."); return; }
    const h = Number(hours), r = Number(rate);
    if (!Number.isInteger(h) || h < 1) { setError("Enter whole hours, at least 1."); return; }
    if (!(r > 0)) { setError("Enter your hourly rate."); return; }
    setBusy(true); setError("");
    const res = await poolAction(`/api/pool/specs/${encodeURIComponent(spec.id)}/bid`, { hours: h, rate: r, note });
    setBusy(false);
    if (res.error) { setError(res.error); onRefused(); return; }
    onPlaced(res.data.total, !!res.data.updated, spec.title);
  };

  return (
    <Dialog open onOpenChange={(v) => !v && !busy && onClose()}>
      <DialogHeader>
        <DialogTitle>{spec.myBid ? "Edit your bid" : "Place a bid"}</DialogTitle>
        <DialogDescription>{spec.title}: about {spec.estHours} hours.{spec.maxRate ? ` The agency's maximum rate is ${formatCurrency(spec.maxRate)}/h.` : ""}</DialogDescription>
      </DialogHeader>
      <form onSubmit={submit} className="space-y-3.5">
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <Label htmlFor="bid-hours">Hours</Label>
            <Input id="bid-hours" type="number" min={1} step={1} inputMode="numeric" value={hours} onChange={(e) => setHours(e.target.value)} required />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="bid-rate">Rate (USD/hour)</Label>
            <Input id="bid-rate" type="number" min={0.01} step="0.01" inputMode="decimal" value={rate} onChange={(e) => setRate(e.target.value)} required
              aria-invalid={overMax || undefined} className={cn(overMax && "border-warning focus-visible:ring-warning")} />
          </div>
        </div>
        <div className="flex items-center justify-between rounded-xl bg-muted/50 px-3.5 py-2.5">
          <span className="text-sm text-muted-foreground">Total</span>
          <span className="text-xl font-bold tabular-nums">{formatCurrency(total)}</span>
        </div>
        {overMax && <p className="text-xs text-warning">Above the agency&apos;s {formatCurrency(spec.maxRate!)}/h maximum: the server will refuse it.</p>}
        <div className="space-y-1.5">
          <div className="flex items-baseline justify-between"><Label htmlFor="bid-note">Note to the agency (optional)</Label><span className="text-xs tabular-nums text-muted-foreground">{note.length}/1000</span></div>
          <Textarea id="bid-note" rows={3} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} placeholder="How you'd approach it, and when you can start." />
        </div>
        <CreditLine credits={credits} free={free} />
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><EyeOff className="size-3.5 shrink-0" aria-hidden />Only the agency sees your amount and note.</p>
        {error && <Notice kind="error">{error}</Notice>}
        <DialogFooter className="flex-col-reverse gap-2 sm:flex-row">
          <Button type="button" variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" variant="gradient" disabled={busy || (!free && outOfCredits(credits))}>{busy ? <><Loader2 className="animate-spin" /> Saving…</> : spec.myBid ? "Update bid" : "Place bid"}</Button>
        </DialogFooter>
      </form>
    </Dialog>
  );
}

/** What placing this bid costs, from the server's own count. */
function CreditLine({ credits, free }: { credits: BidCredits | null; free: boolean }) {
  if (!credits || !credits.enabled) return null;
  if (credits.unlimited) return <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><Zap className="size-3.5 text-primary" /> Pro plan: unlimited bids.</p>;
  if (free) return <p className="text-xs text-muted-foreground">No credit needed: you already used one on this spec.</p>;
  if (credits.left <= 0) {
    return (
      <Notice kind="warning">
        You&apos;re out of bid credits. <Link href="/freelancer/billing" className="font-medium text-primary hover:underline">Get more bids or upgrade</Link> to keep bidding.
      </Notice>
    );
  }
  return (
    <p className="text-xs text-muted-foreground">
      Uses 1 of your {credits.left} bid credit{credits.left === 1 ? "" : "s"}. <Link href="/freelancer/billing" className="text-primary hover:underline">Plans &amp; credits</Link>
    </p>
  );
}
