"use client";
import { SummaryBar } from "@/components/shared/summary-bar";
import * as React from "react";
import Link from "next/link";
import { ShieldAlert, ShieldOff } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { EmptyState } from "@/components/shared/empty-state";
import { API_URL } from "@/lib/api";
import { pct, usd } from "@/lib/capital";
import {
  APPROVAL_KIND_LABEL, BASE, COUNT_LABELS, EVENT_TEMPLATES, bpsToPercentInput, day, parseBps, parseCents, readinessDone, useProtectionGet,
  type AdminDashboard, type AdminPartner, type Allocation, type FacilityLimits, type Liquidity, type ProductsResponse, type Reconcile,
  type SponsoredProgramRow,
} from "@/lib/protection";
import {
  BusyButton, CenterContext, DemoTag, ErrorText, Field, Note, Panel, Row, useAct, useIntentKey, useProtectionStaff, type CenterValue,
} from "./common";
import { CommissionButton, LedgerTab, PartnerCallsTab, ReconcileIssues, StatementsTab } from "./admin-books";
import { ClaimsTab, EnrollmentsTab, ProductsTab } from "./admin-insurance";
import { PartnersAdmin } from "./admin-partners";

const APPROVALS_HREF = "/dashboard/compliance?tab=approvals";
type Can = { manage: boolean };

/** Benefits operations: read with protection.view, act with protection.manage. Money decisions stay in compliance approvals. */
export function ProtectionAdmin() {
  const staff = useProtectionStaff();
  const [version, setVersion] = React.useState(0);
  const dashboard = useProtectionGet<AdminDashboard>(staff.view ? `${BASE}/admin/dashboard` : null, version);
  const reconcile = useProtectionGet<Reconcile>(staff.view ? `${BASE}/admin/reconcile` : null, version);
  const refreshAll = React.useCallback(() => setVersion((v) => v + 1), []);
  const center = React.useMemo<CenterValue>(() => ({
    basePath: "/dashboard", version, refreshAll, requestConsent: async () => false, disclosures: [], consents: [],
  }), [version, refreshAll]);

  if (!API_URL) {
    return <EmptyState icon={<ShieldAlert className="size-6" />} title="Needs the backend"
      description="The staff console reads the server's records, so it isn't available in the frontend-only demo." />;
  }
  if (!staff.view) {
    return <EmptyState icon={<ShieldAlert className="size-6" />} title="Staff only"
      description="This console is for staff with the Benefits operations or Auditor role. A platform owner can grant one." />;
  }
  if (!dashboard.loaded) return <p role="status" className="py-10 text-center text-sm text-muted-foreground">Loading benefits operations…</p>;
  if (dashboard.status === 404) {
    return <EmptyState icon={<ShieldOff className="size-6" />} title="The center is switched off"
      description="PROTECTION_CENTER is off on this server, so there is nothing to operate." />;
  }
  if (dashboard.status === 403) {
    return <EmptyState icon={<ShieldAlert className="size-6" />} title="Not available for this account"
      description="The server refused this account: the center isn't open to it, or the protection.view permission is missing." />;
  }
  if (!dashboard.data) {
    return (
      <div role="alert" className="space-y-3 rounded-lg border p-4 text-sm">
        <p>Benefits operations could not be loaded.</p>
        <Button size="sm" onClick={dashboard.refresh}>Try again</Button>
      </div>
    );
  }
  const d = dashboard.data;
  const can: Can = { manage: staff.manage };
  return (
    <CenterContext.Provider value={center}>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Badge variant="warning">Simulated settlement</Badge>
          <Badge variant={d.liveApproved ? "destructive" : "secondary"}>{d.liveApproved ? "Live use approved" : "Live use not approved"}</Badge>
          <Badge variant={d.ledger.ok ? "success" : "destructive"}>Ledger {d.ledger.ok ? "verified" : "has problems"}</Badge>
          {!can.manage && <Badge variant="secondary">Read-only: protection.manage is needed to act</Badge>}
          <Button size="sm" variant="ghost" onClick={refreshAll}>Refresh</Button>
        </div>
        <Tabs defaultValue="overview">
          <div className="-mx-1 overflow-x-auto px-1">
            <TabsList className="w-max">
              <TabsTrigger value="overview">Overview</TabsTrigger>
              <TabsTrigger value="enrollments">Enrollments</TabsTrigger>
              <TabsTrigger value="claims">Claims</TabsTrigger>
              <TabsTrigger value="products">Products</TabsTrigger>
              <TabsTrigger value="insurers">Insurance partners</TabsTrigger>
              <TabsTrigger value="statements">Statements</TabsTrigger>
              <TabsTrigger value="money">Funds</TabsTrigger>
              <TabsTrigger value="ledger">Ledger</TabsTrigger>
              <TabsTrigger value="liquidity">Liquidity facility</TabsTrigger>
              <TabsTrigger value="partners">Partners</TabsTrigger>
              <TabsTrigger value="calls">Partner calls</TabsTrigger>
              <TabsTrigger value="programs">Sponsored programs</TabsTrigger>
              <TabsTrigger value="demo">Demo tools</TabsTrigger>
            </TabsList>
          </div>
          <TabsContent value="overview"><OverviewTab d={d} reconcile={reconcile.data} reconcileLoaded={reconcile.loaded} /></TabsContent>
          <TabsContent value="enrollments"><EnrollmentsTab partners={d.partners} can={can} /></TabsContent>
          <TabsContent value="claims"><ClaimsTab partners={d.partners} /></TabsContent>
          <TabsContent value="insurers"><PartnersAdmin can={can} /></TabsContent>
          <TabsContent value="products"><ProductsTab partners={d.partners} can={can} /></TabsContent>
          <TabsContent value="statements"><StatementsTab partners={d.partners} can={can} /></TabsContent>
          <TabsContent value="money"><FundsTab d={d} can={can} /></TabsContent>
          <TabsContent value="ledger"><LedgerTab funds={d.fundCatalog} /></TabsContent>
          <TabsContent value="liquidity"><LiquidityTab l={d.liquidity} can={can} /></TabsContent>
          <TabsContent value="partners"><PartnersTab partners={d.partners} can={can} /></TabsContent>
          <TabsContent value="calls"><PartnerCallsTab partners={d.partners} /></TabsContent>
          <TabsContent value="programs"><ProgramsTab programs={d.sponsoredPrograms} can={can} /></TabsContent>
          <TabsContent value="demo"><DemoTab partners={d.partners} can={can} /></TabsContent>
        </Tabs>
      </div>
    </CenterContext.Provider>
  );
}

// ------------------------------------------------------------------------------------------------- overview
function OverviewTab({ d, reconcile, reconcileLoaded }: { d: AdminDashboard; reconcile: Reconcile | null; reconcileLoaded: boolean }) {
  return (
    <div className="space-y-5">
      <Panel title="Decisions waiting" description="Advances, grants, liquidity draws and sponsored programs are decided in the compliance approval queue, with its separation-of-duties rules."
        actions={<Button size="sm" asChild><Link href={APPROVALS_HREF}>Open approvals</Link></Button>}>
        {d.approvals.length === 0 ? <p className="text-sm text-muted-foreground">Nothing waiting.</p> : (
          <ul className="divide-y text-sm">
            {d.approvals.map((a) => (
              <li key={a.id} className="flex flex-wrap items-start justify-between gap-2 py-2">
                <div>
                  <p className="font-medium">{APPROVAL_KIND_LABEL[a.kind] ?? a.kind}</p>
                  <p className="text-muted-foreground">{a.summary} · {day(a.createdAt)}</p>
                </div>
                <div className="flex items-center gap-2">
                  {a.amountCents != null && <span className="tabular-nums">{usd(a.amountCents)}</span>}
                  <Badge variant="warning">{a.required === 2 ? "Two approvers" : "One approver"}</Badge>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <SummaryBar uniform className="sm:grid-flow-row sm:grid-cols-4"
        items={Object.entries(d.counts).map(([k, v]) => ({ label: COUNT_LABELS[k] ?? k, value: String(v) }))} />
      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Ledger integrity" description="Full replay of the protection journal: hash chain, sequence, balance per entry and fund purity."
          actions={<Badge variant={d.ledger.ok ? "success" : "destructive"}>{d.ledger.ok ? "Verified" : "Problems found"}</Badge>}>
          <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 text-sm">
            <Row label="Entries">{d.ledger.entries}</Row>
            <Row label="Head sequence">{d.ledger.headSeq}</Row>
          </dl>
          {d.ledger.problems.length > 0 && <ul role="alert" className="list-disc space-y-1 pl-5 text-sm text-destructive">{d.ledger.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
        </Panel>
        <Panel title="Reconciliation" description={reconcile ? `Checked ${day(reconcile.checkedAt)}.` : undefined}
          actions={reconcile && <Badge variant={reconcile.ok ? "success" : "warning"}>{reconcile.ok ? "No issues" : `${reconcile.issues.length} to look at`}</Badge>}>
          {!reconcileLoaded ? <p role="status" className="text-sm text-muted-foreground">Checking…</p>
            : !reconcile ? <p role="alert" className="text-sm text-destructive">The reconciliation check could not run.</p>
            : reconcile.issues.length === 0 ? <p className="text-sm text-muted-foreground">Cover, premiums, commissions, grants, savings, the advance book and imported partner statements agree with their records.</p>
            : <ReconcileIssues issues={reconcile.issues} />}
        </Panel>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------- funds
function FundsTab({ d, can }: { d: AdminDashboard; can: Can }) {
  const a = d.assistance;
  const agencyBill = d.partners.filter((p) => p.premiumCollection === "agency_bill");
  return (
    <div className="space-y-5">
      <Panel title="Funds" description="Each fund is kept apart in the protection ledger. Premiums are never AutoGig's money; savings are a mirror of the bank partner's balances.">
        <div className="grid gap-3 md:grid-cols-2">
          {Object.entries(d.fundCatalog).map(([id, f]) => {
            const totals = Object.entries(d.funds[id] ?? {});
            return (
              <div key={id} className="space-y-1.5 rounded-lg border p-3 text-sm">
                <div className="flex items-start justify-between gap-2"><p className="font-medium">{f.label}</p><Badge variant="secondary">{f.custody.replace(/_/g, " ")}</Badge></div>
                <p className="text-xs text-muted-foreground">{f.note}</p>
                {totals.length === 0 ? <p className="text-xs text-muted-foreground">No entries yet.</p> : (
                  <dl className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 text-xs">
                    {totals.map(([acct, cents]) => <Row key={acct} label={<span className="font-mono">{acct}</span>}>{usd(cents)}</Row>)}
                  </dl>
                )}
              </div>
            );
          })}
        </div>
      </Panel>
      <Panel title="Emergency assistance budget" description={`Grants approved for ${a.month}. Grants are decided in the approval queue.`}>
        <SummaryBar items={[
          { label: "Free to grant", value: usd(a.cashCents), tag: "Demo" },
          { label: "Approved, not paid yet", value: usd(a.reservedCents), tag: "Demo" },
          { label: "Granted this month", value: `${usd(a.grantedThisMonthCents)} of ${usd(a.monthlyBudgetCents)}`, tag: "Demo" },
          { label: "Paid in total", value: usd(a.paidCents), tag: "Demo" },
          { label: "Funded in total", value: usd(a.fundedCents), tag: "Demo" },
        ]} />
        {can.manage && (
          <div className="grid gap-5 border-t pt-4 lg:grid-cols-2">
            <BudgetForm current={a.monthlyBudgetCents} />
            <FundForm path={`${BASE}/admin/assistance/fund`} title="Add money to the program" sources />
          </div>
        )}
      </Panel>
      <Panel title="Commissions" description="Expected from partners when a premium is paid; booked to operations when the partner pays."
        actions={can.manage && <CommissionButton partners={d.partners} />}>
        <SummaryBar uniform items={[
          { label: "Expected", value: usd(d.commissions.expectedCents), tag: "Demo" },
          { label: "Received", value: usd(d.commissions.receivedCents), tag: "Demo" },
          { label: "Different from expected", value: String(d.commissions.variance) },
          { label: "Still outstanding", value: String(d.commissions.outstanding) },
        ]} />
        {d.commissions.byPartner.length > 0 && (
          <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 text-sm">
            {d.commissions.byPartner.map((p) => <Row key={p.partner} label={p.partner}>{usd(p.receivedCents)} of {usd(p.expectedCents)}</Row>)}
          </dl>
        )}
        {can.manage && agencyBill.length > 0 && <RemitForm partners={agencyBill} />}
      </Panel>
      {can.manage && (
        <Panel title="Protection operations" description="Platform money that pays sponsored premiums. Separate from premiums held for carriers.">
          <FundForm path={`${BASE}/admin/operations/fund`} title="Fund operations" />
        </Panel>
      )}
    </div>
  );
}

function BudgetForm({ current }: { current: number }) {
  const { run, busy, error } = useAct();
  const [value, setValue] = React.useState(String(current / 100));
  const cents = parseCents(value, { allowZero: true });
  return (
    <form className="space-y-2" aria-label="Monthly assistance budget" onSubmit={(e) => { e.preventDefault(); void run(`${BASE}/admin/assistance/budget`, { monthlyBudgetCents: cents }, "PUT"); }}>
      <Field label="Monthly budget (USD)" htmlFor="adm-budget">
        <Input id="adm-budget" inputMode="decimal" value={value} aria-invalid={cents === null} onChange={(e) => setValue(e.target.value)} />
      </Field>
      <ErrorText>{error}</ErrorText>
      <BusyButton type="submit" size="sm" busy={busy} disabled={cents === null}>Save budget</BusyButton>
    </form>
  );
}

function FundForm({ path, title, sources }: { path: string; title: string; sources?: boolean }) {
  const { run, busy, error } = useAct();
  const [key, renew] = useIntentKey();
  const [amount, setAmount] = React.useState("");
  const [source, setSource] = React.useState("platform");
  const cents = parseCents(amount);
  const id = path.replace(/\W+/g, "-");
  return (
    <form className="space-y-2" aria-label={title} onSubmit={async (e) => {
      e.preventDefault();
      const r = await run(path, { amountCents: cents, source, idempotencyKey: key });
      if (r.ok) { renew(); setAmount(""); }
    }}>
      <p className="text-sm font-medium">{title}</p>
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Amount (USD)" htmlFor={`${id}-amount`}>
          <Input id={`${id}-amount`} inputMode="decimal" className="w-36" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </Field>
        {sources && (
          <Field label="Source" htmlFor={`${id}-source`}>
            <Select id={`${id}-source`} value={source} onChange={(e) => setSource(e.target.value)}>
              <option value="platform">Platform</option><option value="sponsor">Sponsor</option><option value="donation">Donation</option>
            </Select>
          </Field>
        )}
        <BusyButton type="submit" size="sm" busy={busy} disabled={cents === null}>Add (simulated)</BusyButton>
      </div>
      <ErrorText>{error}</ErrorText>
    </form>
  );
}

function RemitForm({ partners }: { partners: AdminPartner[] }) {
  const { run, busy, error } = useAct();
  const [partner, setPartner] = React.useState(partners[0]?.slug ?? "");
  const [result, setResult] = React.useState("");
  return (
    <form className="flex flex-wrap items-end gap-2 border-t pt-4" aria-label="Pass premiums on to a carrier" onSubmit={async (e) => {
      e.preventDefault();
      setResult("");
      const r = await run<{ remittedCents: number; premiums: number }>(`${BASE}/admin/commissions/remit`, { partner });
      if (r.ok && r.data) setResult(r.data.premiums ? `Passed on ${usd(r.data.remittedCents)} for ${r.data.premiums} period(s).` : "Nothing held for this carrier.");
    }}>
      <Field label="Pass held premiums on to" htmlFor="adm-remit">
        <Select id="adm-remit" value={partner} onChange={(e) => setPartner(e.target.value)}>
          {partners.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
        </Select>
      </Field>
      <BusyButton type="submit" size="sm" busy={busy} disabled={!partner}>Remit premiums (simulated)</BusyButton>
      <ErrorText>{error}</ErrorText>
      {result && <p role="status" className="w-full text-sm text-muted-foreground">{result}</p>}
    </form>
  );
}

// ------------------------------------------------------------------------------------------------- liquidity
function LiquidityTab({ l, can }: { l: Liquidity; can: Can }) {
  const lim = l.facility.limits;
  const checks = [
    ["Facility matches its allocations", l.integrity.facilityMatchesAllocations],
    ["Allocations match the pool", l.integrity.allocationsMatchPool],
    ["Advance book matches its records", l.integrity.bookMatchesRecords],
  ] as const;
  return (
    <div className="space-y-5">
      <Note tone="warn">{l.notice}</Note>
      <Panel title="Safety Net lending facility" description={`Draws crypto-pool capital (${l.facility.pool}) into the Safety Net advance book. Every draw is a compliance approval.`}
        actions={<Badge variant={l.facility.status === "active" ? "success" : "warning"}>{l.facility.status === "active" ? "Active" : "Paused"}</Badge>}>
        {l.alerts.length > 0 && <ul role="alert" className="list-disc space-y-1 pl-5 text-sm text-warning">{l.alerts.map((a) => <li key={a}>{a}</li>)}</ul>}
        <SummaryBar uniform items={[
          { label: "Drawn from the pool", value: usd(l.book.drawnCents), tag: "Demo" },
          { label: "Free for new offers", value: usd(l.book.availableForOffersCents), hint: `Loss reserve needed: ${usd(l.book.reserveNeededCents)}`, tag: "Demo" },
          { label: "Out with members", value: usd(l.book.outstandingCents), hint: `${usd(l.book.reservedCents)} reserved for offers`, tag: "Demo" },
          { label: "Room to draw more", value: usd(l.pool.headroomCents), hint: `Pool NAV ${usd(l.pool.navCents)}; exposure ${pct(l.pool.exposureBps)}`, tag: "Demo" },
        ]} />
        <div className="grid gap-5 lg:grid-cols-2">
          <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 text-sm">
            <Row label="Most of pool NAV">{pct(lim.max_nav_bps)}</Row>
            <Row label="Absolute cap">{usd(lim.cap_cents)}</Row>
            <Row label="Pool keeps liquid">{pct(lim.pool_reserve_bps)} of NAV</Row>
            <Row label="Most per member">{pct(lim.member_cap_bps)} of drawn ({usd(l.book.memberCapCents)})</Row>
            <Row label="Utilisation">{pct(l.book.utilizationBps)}</Row>
            <Row label="Fees / losses">{usd(l.book.feesCents)} / {usd(l.book.lossesCents)}</Row>
            <Row label="Agreements">{Object.entries(l.book.agreements).map(([k, v]) => `${v} ${k}`).join(", ")}</Row>
          </dl>
          <ul className="space-y-1 text-sm">
            {checks.map(([label, ok]) => (
              <li key={label} className="flex items-center justify-between gap-2"><span>{label}</span><Badge variant={ok ? "success" : "destructive"}>{ok ? "OK" : "Mismatch"}</Badge></li>
            ))}
          </ul>
        </div>
        {can.manage && <FacilityStatus status={l.facility.status} />}
      </Panel>
      {can.manage && (
        <div className="grid gap-5 lg:grid-cols-2">
          <Panel title="Request a draw" description="Creates an approval; nothing moves until it is approved in the compliance queue."><DrawForm /></Panel>
          <Panel title="Limits"><LimitsForm key={JSON.stringify(lim)} limits={lim} /></Panel>
        </div>
      )}
      <Panel title="Allocations" actions={<DemoTag />}>
        {l.allocations.length === 0 ? <p className="text-sm text-muted-foreground">No draws yet.</p> : (
          <ul className="space-y-2">{l.allocations.map((a) => <AllocationItem key={a.id} a={a} can={can} />)}</ul>
        )}
      </Panel>
    </div>
  );
}

function FacilityStatus({ status }: { status: "active" | "paused" }) {
  const { run, busy, error } = useAct();
  const next = status === "active" ? "paused" : "active";
  return (
    <div className="space-y-1 border-t pt-3">
      <BusyButton size="sm" variant={next === "paused" ? "outline" : "default"} busy={busy} onClick={() => void run(`${BASE}/admin/liquidity/status`, { status: next })}>
        {next === "paused" ? "Pause new offers from the facility" : "Make the facility active"}
      </BusyButton>
      <ErrorText>{error}</ErrorText>
    </div>
  );
}

function DrawForm() {
  const { run, busy, error } = useAct();
  const [amount, setAmount] = React.useState("");
  const [note, setNote] = React.useState("");
  const [sent, setSent] = React.useState(false);
  const cents = parseCents(amount);
  return (
    <form className="space-y-3" aria-label="Request a liquidity draw" onSubmit={async (e) => {
      e.preventDefault();
      setSent(false);
      const r = await run(`${BASE}/admin/liquidity/draws`, { amountCents: cents, note: note.trim() });
      if (r.ok) { setSent(true); setAmount(""); setNote(""); }
    }}>
      <Field label="Amount (USD)" htmlFor="adm-draw" hint="At least $1,000. Two approvers from $25,000.">
        <Input id="adm-draw" inputMode="decimal" value={amount} aria-describedby="adm-draw-hint" onChange={(e) => setAmount(e.target.value)} />
      </Field>
      <Field label="Note" htmlFor="adm-draw-note"><Input id="adm-draw-note" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      <ErrorText>{error}</ErrorText>
      {sent && <p role="status" className="text-sm text-success">Sent to the approval queue. <Link className="underline" href={APPROVALS_HREF}>Open approvals</Link></p>}
      <BusyButton type="submit" size="sm" busy={busy} disabled={cents === null || cents < 100_000}>Request draw</BusyButton>
    </form>
  );
}

function LimitsForm({ limits }: { limits: FacilityLimits }) {
  const { run, busy, error } = useAct();
  const [v, setV] = React.useState({
    max_nav_bps: bpsToPercentInput(limits.max_nav_bps), cap_cents: String(limits.cap_cents / 100),
    pool_reserve_bps: bpsToPercentInput(limits.pool_reserve_bps), member_cap_bps: bpsToPercentInput(limits.member_cap_bps),
  });
  const parsed = {
    max_nav_bps: parseBps(v.max_nav_bps), cap_cents: parseCents(v.cap_cents, { allowZero: true }),
    pool_reserve_bps: parseBps(v.pool_reserve_bps), member_cap_bps: parseBps(v.member_cap_bps),
  };
  const ok = Object.values(parsed).every((x) => x !== null);
  const field = (k: keyof typeof v, label: string, hint: string) => (
    <Field label={label} htmlFor={`adm-lim-${k}`} hint={hint}>
      <Input id={`adm-lim-${k}`} inputMode="decimal" value={v[k]} aria-invalid={parsed[k] === null} aria-describedby={`adm-lim-${k}-hint`}
        onChange={(e) => setV((x) => ({ ...x, [k]: e.target.value }))} />
    </Field>
  );
  return (
    <form className="space-y-3" aria-label="Facility limits" onSubmit={(e) => { e.preventDefault(); if (ok) void run(`${BASE}/admin/liquidity/limits`, parsed, "PUT"); }}>
      <div className="grid gap-3 sm:grid-cols-2">
        {field("max_nav_bps", "Most of pool NAV (%)", "0 to 50%.")}
        {field("cap_cents", "Absolute cap (USD)", "Up to $1,000,000.")}
        {field("pool_reserve_bps", "Pool keeps liquid (%)", "10 to 90% of NAV.")}
        {field("member_cap_bps", "Most per member (%)", "0 to 10% of drawn capital.")}
      </div>
      <ErrorText>{error}</ErrorText>
      <BusyButton type="submit" size="sm" busy={busy} disabled={!ok}>Save limits</BusyButton>
    </form>
  );
}

function AllocationItem({ a, can }: { a: Allocation; can: Can }) {
  const { run, busy, error } = useAct();
  const [returning, setReturning] = React.useState(false);
  const [amount, setAmount] = React.useState(String(a.principalCents / 100));
  const [note, setNote] = React.useState("");
  const cents = parseCents(amount, { allowZero: true });
  return (
    <li className="space-y-2 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-medium">{usd(a.principalCents)} from {a.pool}</p>
          <p className="text-muted-foreground">{day(a.createdAt)} · by {a.requestedBy?.email || a.requestedBy?.id}{a.note && ` · ${a.note}`}</p>
          {a.returnedCents != null && <p className="text-muted-foreground">Returned {usd(a.returnedCents)}{a.returnedAt && ` on ${day(a.returnedAt)}`}</p>}
          {a.reason && <p className="text-destructive">{a.reason}</p>}
        </div>
        <Badge variant={a.status === "deployed" ? "success" : a.status === "pending_approval" ? "warning" : "secondary"}>{a.status.replace(/_/g, " ")}</Badge>
      </div>
      {can.manage && (a.status === "deployed" || a.status === "returning") && (
        returning ? (
          <form className="flex flex-wrap items-end gap-2" aria-label="Return capital to the pool" onSubmit={async (e) => {
            e.preventDefault();
            const r = await run(`${BASE}/admin/liquidity/allocations/${encodeURIComponent(a.id)}/return`, { returnedCents: cents, note: note.trim() });
            if (r.ok) setReturning(false);
          }}>
            <Field label="Amount returned (USD)" htmlFor={`ret-${a.id}`}>
              <Input id={`ret-${a.id}`} inputMode="decimal" className="w-40" value={amount} aria-invalid={cents === null} onChange={(e) => setAmount(e.target.value)} />
            </Field>
            <Field label="Note" htmlFor={`ret-note-${a.id}`}><Input id={`ret-note-${a.id}`} maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
            <BusyButton type="submit" size="sm" busy={busy} disabled={cents === null}>Return to the pool</BusyButton>
            <Button type="button" size="sm" variant="ghost" onClick={() => setReturning(false)}>Cancel</Button>
          </form>
        ) : <Button size="sm" variant="outline" onClick={() => setReturning(true)}>Return capital…</Button>
      )}
      {returning && <p className="text-xs text-muted-foreground">Less than the principal passes the loss to the pool's holders; more passes on part of the book's fee income.</p>}
      <ErrorText>{error}</ErrorText>
    </li>
  );
}

// ------------------------------------------------------------------------------------------------- partners
function PartnersTab({ partners, can }: { partners: AdminPartner[]; can: Can }) {
  return (
    <div className="space-y-3">
      <Note>Live use needs every readiness item and PROTECTION_LIVE_APPROVED, which production refuses in this release.</Note>
      {partners.map((p) => <PartnerCard key={p.slug} partner={p} can={can} />)}
    </div>
  );
}

function PartnerCard({ partner: p, can }: { partner: AdminPartner; can: Can }) {
  const status = useAct();
  const items = Object.entries(p.readiness);
  const done = items.filter(([, v]) => readinessDone(v)).length;
  return (
    <Panel title={p.name} description={`${p.kind} · ${p.capabilities.join(", ")} · ${p.adapter} adapter${p.commissionBps ? ` · commission ${pct(p.commissionBps)}` : ""}${p.premiumCollection ? ` · premiums ${p.premiumCollection.replace(/_/g, " ")}` : ""}`}
      actions={<>
        <Badge variant={p.status === "suspended" ? "destructive" : "secondary"}>{p.status}</Badge>
        <Badge variant={p.liveAllowed ? "success" : "secondary"}>{p.liveAllowed ? "Live allowed" : "Sandbox only"}</Badge>
      </>}>
      <p className="text-sm text-muted-foreground">Calls: {p.health.calls}, failed: {p.health.failed}. Readiness {done} of {items.length}.</p>
      {p.liveBlockers.length > 0 && <ul className="list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">{p.liveBlockers.map((b) => <li key={b}>{b}</li>)}</ul>}
      <details className="text-sm">
        <summary className="cursor-pointer font-medium">Readiness checklist</summary>
        <ul className="mt-2 grid gap-2 md:grid-cols-2">
          {items.map(([item, v]) => <ReadinessItem key={item} slug={p.slug} item={item} value={v} can={can} />)}
        </ul>
      </details>
      {can.manage && (
        <div className="space-y-1">
          <BusyButton size="sm" variant="outline" busy={status.busy}
            onClick={() => void status.run(`${BASE}/admin/partners/${encodeURIComponent(p.slug)}/status`, { status: p.status === "suspended" ? "active" : "suspended" })}>
            {p.status === "suspended" ? "Reactivate partner" : "Suspend partner"}
          </BusyButton>
          <ErrorText>{status.error}</ErrorText>
        </div>
      )}
    </Panel>
  );
}

function ReadinessItem({ slug, item, value, can }: { slug: string; item: string; value: AdminPartner["readiness"][string]; can: Can }) {
  const { run, busy, error } = useAct();
  const isDone = readinessDone(value);
  const [reference, setReference] = React.useState(typeof value === "object" && value ? value.reference ?? "" : "");
  const id = `ready-${slug}-${item}`;
  const label = item.replace(/_/g, " ");
  return (
    <li className="space-y-1.5 rounded-md border p-2">
      <div className="flex items-center gap-2">
        <Checkbox id={id} checked={isDone} onCheckedChange={(on) => { if (can.manage && !busy) void run(`${BASE}/admin/partners/${encodeURIComponent(slug)}/readiness`, { item, done: on, reference }); }}
          className={can.manage ? "" : "pointer-events-none opacity-60"} />
        <label htmlFor={id} className="capitalize">{label}</label>
      </div>
      {can.manage && !isDone && (
        <Input aria-label={`Reference for ${label}`} placeholder="Reference (contract, ticket, link)" maxLength={120} value={reference} className="h-8 text-xs"
          onChange={(e) => setReference(e.target.value)} />
      )}
      {typeof value === "object" && value?.reference && <p className="text-xs text-muted-foreground">Ref: {value.reference}{value.at && ` · ${day(value.at)}`}</p>}
      <ErrorText>{error}</ErrorText>
    </li>
  );
}

// ------------------------------------------------------------------------------------------------- sponsored programs
function ProgramsTab({ programs, can }: { programs: SponsoredProgramRow[]; can: Can }) {
  return (
    <div className="space-y-5">
      <Panel title="Sponsored programs" description="AutoGig pays a basic policy for members whose verified work meets the rule. New programs need two approvers.">
        {programs.length === 0 ? <p className="text-sm text-muted-foreground">No programs yet.</p> : (
          <ul className="space-y-2">{programs.map((p) => <ProgramItem key={p.id} program={p} can={can} />)}</ul>
        )}
      </Panel>
      {can.manage && <Panel title="Propose a program" description="Only accident, liability, cyber and equipment cover can be sponsored. Health-type cover never can (MEWA risk)."><ProgramForm /></Panel>}
    </div>
  );
}

function ProgramItem({ program: p, can }: { program: SponsoredProgramRow; can: Can }) {
  const { run, busy, error } = useAct();
  const rule = Object.values(p.rule ?? {})[0] ?? 0;
  const set = (status: string) => void run(`${BASE}/admin/sponsored/${encodeURIComponent(p.id)}/status`, { status });
  return (
    <li className="space-y-2 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-medium">{p.name}</p>
          <p className="text-muted-foreground">{p.productName} ({p.option}) · {p.partner} · members with {usd(rule)}+ verified in 90 days · budget {usd(p.monthlyBudgetCents)} a month</p>
          {p.description && <p className="text-muted-foreground">{p.description}</p>}
        </div>
        <Badge variant={p.status === "active" ? "success" : p.status === "pending_approval" ? "warning" : "secondary"}>{p.status.replace(/_/g, " ")}</Badge>
      </div>
      {can.manage && (p.status === "active" || p.status === "paused") && (
        <div className="flex flex-wrap gap-2">
          {p.status === "active" ? <BusyButton size="sm" variant="outline" busy={busy} onClick={() => set("paused")}>Pause</BusyButton>
            : <BusyButton size="sm" busy={busy} onClick={() => set("active")}>Resume</BusyButton>}
          <BusyButton size="sm" variant="ghost" busy={busy} onClick={() => set("ended")}>End program</BusyButton>
        </div>
      )}
      {p.status === "pending_approval" && <p className="text-xs"><Link className="text-primary underline" href={APPROVALS_HREF}>Waiting in the approval queue</Link></p>}
      <ErrorText>{error}</ErrorText>
    </li>
  );
}

function ProgramForm() {
  const { run, busy, error } = useAct();
  // The member catalog is filtered by the viewer's own protection profile; when it is empty, ids are typed by hand.
  const products = useProtectionGet<ProductsResponse>(`${BASE}/insurance/products`);
  const sponsorable = new Set((products.data?.categories ?? []).filter((c) => c.sponsorable).map((c) => c.id));
  const choices = (products.data?.products ?? []).filter((p) => sponsorable.has(p.category));
  const [f, setF] = React.useState({ name: "", productId: "", option: "", minVerified: "500", budget: "1000", description: "" });
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));
  const chosen = choices.find((p) => p.id === f.productId);
  const minCents = parseCents(f.minVerified, { allowZero: true });
  const budgetCents = parseCents(f.budget);
  const [sent, setSent] = React.useState(false);
  const ok = !!f.productId && !!f.option && minCents !== null && budgetCents !== null;
  return (
    <form className="space-y-3" aria-label="Propose a sponsored program" onSubmit={async (e) => {
      e.preventDefault();
      setSent(false);
      const r = await run(`${BASE}/admin/sponsored`, { name: f.name.trim(), productId: f.productId, option: f.option, minVerifiedCents90d: minCents,
        monthlyBudgetCents: budgetCents, description: f.description.trim() });
      if (r.ok) setSent(true);
    }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name" htmlFor="prog-name"><Input id="prog-name" maxLength={80} value={f.name} onChange={(e) => set("name", e.target.value)} /></Field>
        {choices.length > 0 ? (
          <>
            <Field label="Plan" htmlFor="prog-product">
              <Select id="prog-product" value={f.productId} onChange={(e) => { set("productId", e.target.value); set("option", ""); }}>
                <option value="">Choose a plan</option>
                {choices.map((p) => <option key={p.id} value={p.id}>{p.name} · {p.partnerName}</option>)}
              </Select>
            </Field>
            <Field label="Coverage option" htmlFor="prog-option">
              <Select id="prog-option" value={f.option} disabled={!chosen} onChange={(e) => set("option", e.target.value)}>
                <option value="">Choose an option</option>
                {chosen?.options.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
              </Select>
            </Field>
          </>
        ) : (
          <>
            <Field label="Plan id" htmlFor="prog-product" hint="For example sandbox_broker:accident.">
              <Input id="prog-product" value={f.productId} aria-describedby="prog-product-hint" onChange={(e) => set("productId", e.target.value)} />
            </Field>
            <Field label="Coverage option key" htmlFor="prog-option" hint="For example basic.">
              <Input id="prog-option" value={f.option} aria-describedby="prog-option-hint" onChange={(e) => set("option", e.target.value)} />
            </Field>
          </>
        )}
        <Field label="Verified work needed in 90 days (USD)" htmlFor="prog-min">
          <Input id="prog-min" inputMode="decimal" value={f.minVerified} aria-invalid={minCents === null} onChange={(e) => set("minVerified", e.target.value)} />
        </Field>
        <Field label="Monthly budget (USD)" htmlFor="prog-budget">
          <Input id="prog-budget" inputMode="decimal" value={f.budget} aria-invalid={budgetCents === null} onChange={(e) => set("budget", e.target.value)} />
        </Field>
      </div>
      <Field label="Description for members" htmlFor="prog-desc">
        <Textarea id="prog-desc" rows={2} maxLength={400} value={f.description} onChange={(e) => set("description", e.target.value)} />
      </Field>
      <ErrorText>{error}</ErrorText>
      {sent && <p role="status" className="text-sm text-success">Proposed. Two approvers decide it in the <Link className="underline" href={APPROVALS_HREF}>approval queue</Link>.</p>}
      <BusyButton type="submit" size="sm" busy={busy} disabled={!ok}>Propose program</BusyButton>
    </form>
  );
}

// ------------------------------------------------------------------------------------------------- demo tools
function DemoTab({ partners, can }: { partners: AdminPartner[]; can: Can }) {
  if (!can.manage) return <p className="text-sm text-muted-foreground">The demo tools need protection.manage.</p>;
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Panel title="Send a simulated partner event"
        description="Signs the event with the sandbox partner's derived secret and sends it through the real webhook receiver. Off in production.">
        <EventForm partners={partners} />
      </Panel>
      <Panel title="Run scheduled jobs" description="Polls insurers, sends queued claims, sweeps savings, pays approved grants and checks the facility, as the scheduler would.">
        <RunJobs />
      </Panel>
    </div>
  );
}

const pretty = (v: unknown) => JSON.stringify(v, null, 2);

function EventForm({ partners }: { partners: AdminPartner[] }) {
  const { run, busy, error } = useAct();
  const types = Object.keys(EVENT_TEMPLATES);
  const [partner, setPartner] = React.useState(partners.find((p) => p.slug === "sandbox_broker")?.slug ?? partners[0]?.slug ?? "");
  const [type, setType] = React.useState(types[0]);
  const [data, setData] = React.useState(pretty(EVENT_TEMPLATES[types[0]]));
  const [result, setResult] = React.useState<string>("");
  let parsed: Record<string, unknown> | null = null;
  try {
    const value: unknown = JSON.parse(data);
    parsed = value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : null;
  } catch {
    parsed = null;
  }
  return (
    <form className="space-y-3" aria-label="Simulated partner event" onSubmit={async (e) => {
      e.preventDefault();
      setResult("");
      const r = await run(`${BASE}/admin/events`, { partner, type, data: parsed });
      if (r.ok) setResult(pretty(r.data));
    }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Partner" htmlFor="evt-partner">
          <Select id="evt-partner" value={partner} onChange={(e) => setPartner(e.target.value)}>
            {partners.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
          </Select>
        </Field>
        <Field label="Event" htmlFor="evt-type">
          <Select id="evt-type" value={type} onChange={(e) => { setType(e.target.value); setData(pretty(EVENT_TEMPLATES[e.target.value] ?? {})); }}>
            {types.map((t) => <option key={t} value={t}>{t}</option>)}
          </Select>
        </Field>
      </div>
      <Field label="Event data (JSON)" htmlFor="evt-data" hint="Copy references (application_ref, provider_ref, claim_ref, reference) from the member's records.">
        <Textarea id="evt-data" rows={8} className="font-mono text-xs" value={data} aria-invalid={parsed === null} aria-describedby="evt-data-hint"
          onChange={(e) => setData(e.target.value)} />
      </Field>
      {parsed === null && <ErrorText>Enter a JSON object.</ErrorText>}
      <ErrorText>{error}</ErrorText>
      <BusyButton type="submit" size="sm" busy={busy} disabled={!partner || parsed === null}>Send event</BusyButton>
      {result && <pre role="status" className="max-h-48 overflow-auto rounded-md bg-muted/40 p-2 text-xs">{result}</pre>}
    </form>
  );
}

function RunJobs() {
  const { run, busy, error } = useAct();
  const [result, setResult] = React.useState("");
  return (
    <div className="space-y-3">
      <BusyButton size="sm" busy={busy} onClick={async () => { setResult(""); const r = await run(`${BASE}/admin/run-jobs`); if (r.ok) setResult(pretty(r.data)); }}>Run jobs now</BusyButton>
      <ErrorText>{error}</ErrorText>
      {result && <pre role="status" className="max-h-48 overflow-auto rounded-md bg-muted/40 p-2 text-xs">{result}</pre>}
    </div>
  );
}
