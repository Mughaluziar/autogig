"use client";
import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { apiUrl } from "@/lib/api";
import { usd } from "@/lib/capital";
import {
  AGE_BANDS, BASE, CLAIM_DECISION, CLAIM_KINDS, CLAIM_STATUS, OCCUPATIONS, PENDING_LABEL, WORK_SETTINGS, currentMonth, day,
  documentUrl, parseCents, today, useProtectionGet,
  type Claim, type CoverageState, type Enrollment, type InsuranceRecords, type Profile, type ProductsResponse,
} from "@/lib/protection";
import { BusyButton, DemoTag, ErrorText, Field, Loadable, Note, Panel, Row, useAct, useCenter, useIntentKey } from "./common";
import { ProductCatalog, QuoteCard, limitLabel } from "./insurance-catalog";

export function InsuranceSection() {
  const { version } = useCenter();
  const [category, setCategory] = React.useState("");
  const products = useProtectionGet<ProductsResponse>(`${BASE}/insurance/products`, version);
  const records = useProtectionGet<InsuranceRecords>(`${BASE}/insurance/records`, version);
  return (
    <div className="space-y-5">
      <Loadable resource={products} what="insurance plans">
        {(data) => (
          <>
            <ProfileCard profile={data.profile} needsProfile={data.needsProfile} />
            <details className="rounded-lg border bg-muted/30 px-4 py-3 text-sm">
              <summary className="cursor-pointer font-medium">{data.disclosure.title}</summary>
              <p className="mt-2 text-xs leading-relaxed text-muted-foreground">{data.disclosure.text}</p>
            </details>
          </>
        )}
      </Loadable>
      <Loadable resource={records} what="your plans">
        {(data) => <PlansPanel records={data} />}
      </Loadable>
      {products.data && (
        <Panel title="Compare plans" description="From licensed partners. AutoGig is not an insurer: the insurer quotes, issues the policy and decides claims.">
          <label className="mb-4 grid gap-2 text-sm font-medium">Filter coverage
            <Select value={category} onChange={event=>setCategory(event.target.value)}>
              <option value="">All categories</option>
              {products.data.categories.map(c=><option key={c.id} value={c.id}>{c.label}</option>)}
            </Select>
          </label>
          <ProductCatalog key={category} data={products.data} only={category?[category]:undefined} idPrefix="ins" />
        </Panel>
      )}
      {records.data && <ClaimsPanel records={records.data} />}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------- profile
function ProfileCard({ profile, needsProfile }: { profile: Profile; needsProfile: boolean }) {
  const [editing, setEditing] = React.useState(needsProfile);
  const summary = [profile.country && `${profile.country}${profile.region ? `-${profile.region}` : ""}`,
    OCCUPATIONS[profile.occupation], profile.ageBand, WORK_SETTINGS[profile.workSetting],
    profile.dependents ? `${profile.dependents} dependent${profile.dependents === 1 ? "" : "s"}` : ""].filter(Boolean).join(" · ");
  return (
    <Panel title="Your protection profile"
      description="Used to suggest categories and to ask insurers for quotes. It is never used to judge you."
      actions={!needsProfile && <Button size="sm" variant="outline" aria-expanded={editing} onClick={() => setEditing((v) => !v)}>{editing ? "Close" : "Edit"}</Button>}>
      {editing
        ? <ProfileForm key={profile.updatedAt ?? "new"} profile={profile} onSaved={() => setEditing(false)} />
        : <p className="text-sm text-muted-foreground">{summary || "Not filled in yet."}</p>}
    </Panel>
  );
}

function ProfileForm({ profile, onSaved }: { profile: Profile; onSaved: () => void }) {
  const { run, busy, error } = useAct();
  const [form, setForm] = React.useState({
    country: profile.country || "", region: profile.region || "", occupation: profile.occupation || "other",
    ageBand: profile.ageBand || "", workSetting: profile.workSetting || "remote", workVehicle: !!profile.workVehicle,
    dependents: String(profile.dependents ?? 0), expenses: profile.monthlyExpensesCents ? String(profile.monthlyExpensesCents / 100) : "",
  });
  const set = <K extends keyof typeof form>(k: K, v: (typeof form)[K]) => setForm((f) => ({ ...f, [k]: v }));
  const countryOk = /^[A-Za-z]{2}$/.test(form.country);
  const regionOk = /^[A-Za-z0-9]{0,3}$/.test(form.region);
  const deps = Number(form.dependents);
  const depsOk = Number.isInteger(deps) && deps >= 0 && deps <= 12;
  const expenses = form.expenses.trim() ? parseCents(form.expenses, { allowZero: true }) : 0;
  const valid = countryOk && regionOk && depsOk && expenses !== null;
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await run(`${BASE}/profile`, {
      country: form.country.toUpperCase(), region: form.region.toUpperCase(), occupation: form.occupation, ageBand: form.ageBand,
      workSetting: form.workSetting, workVehicle: form.workVehicle, dependents: deps, monthlyExpensesCents: expenses ?? 0,
    }, "PUT");
    if (res.ok) onSaved();
  };
  return (
    <form onSubmit={(e) => void save(e)} className="space-y-4" aria-label="Protection profile">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Country" htmlFor="pp-country" hint="Two letters, for example US or GB.">
          <Input id="pp-country" value={form.country} maxLength={2} autoComplete="country" aria-describedby="pp-country-hint"
            aria-invalid={form.country !== "" && !countryOk} onChange={(e) => set("country", e.target.value)} required />
        </Field>
        <Field label="State or region" htmlFor="pp-region" hint="Up to three letters, for example CA.">
          <Input id="pp-region" value={form.region} maxLength={3} aria-describedby="pp-region-hint" aria-invalid={!regionOk}
            onChange={(e) => set("region", e.target.value)} />
        </Field>
        <Field label="Occupation" htmlFor="pp-occupation">
          <Select id="pp-occupation" value={form.occupation} onChange={(e) => set("occupation", e.target.value)}>
            {Object.entries(OCCUPATIONS).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </Select>
        </Field>
        <Field label="Age band" htmlFor="pp-age">
          <Select id="pp-age" value={form.ageBand} onChange={(e) => set("ageBand", e.target.value)}>
            <option value="">Prefer not to say</option>
            {AGE_BANDS.map((b) => <option key={b} value={b}>{b}</option>)}
          </Select>
        </Field>
        <Field label="Where you work" htmlFor="pp-setting">
          <Select id="pp-setting" value={form.workSetting} onChange={(e) => set("workSetting", e.target.value)}>
            {Object.entries(WORK_SETTINGS).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </Select>
        </Field>
        <Field label="Dependents" htmlFor="pp-deps">
          <Input id="pp-deps" type="number" min={0} max={12} inputMode="numeric" value={form.dependents} aria-invalid={!depsOk}
            onChange={(e) => set("dependents", e.target.value)} />
        </Field>
        <Field label="Monthly expenses (USD, optional)" htmlFor="pp-expenses">
          <Input id="pp-expenses" inputMode="decimal" value={form.expenses} placeholder="2,500" aria-invalid={expenses === null}
            onChange={(e) => set("expenses", e.target.value)} />
        </Field>
        <label htmlFor="pp-vehicle" className="flex items-center gap-2 self-end pb-2 text-sm">
          <Checkbox id="pp-vehicle" checked={form.workVehicle} onCheckedChange={(v) => set("workVehicle", v)} />
          I use a vehicle for work
        </label>
      </div>
      <ErrorText>{error}</ErrorText>
      <BusyButton type="submit" busy={busy} disabled={!valid}>Save profile</BusyButton>
    </form>
  );
}

// ------------------------------------------------------------------------------------------------- plans
const stateVariant = (s?: CoverageState) =>
  !s ? "secondary" : s.covered ? "success" : s.state === "scheduled" ? "default" : s.state === "pending" ? "warning" : "secondary";

function PlansPanel({ records }: { records: InsuranceRecords }) {
  const openQuotes = records.quotes.filter((q) => q.status === "received" && Date.parse(q.expiresAt) > Date.now());
  const plans = [...records.enrollments].sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  return (
    <Panel title="Your plans" description="A plan you picked is not cover until the insurer confirms it. The status below comes from the insurer.">
      {plans.length === 0 ? <p className="text-sm text-muted-foreground">No plans yet. Compare plans below and ask for a quote.</p> : (
        <ul className="space-y-3">{plans.map((e) => <EnrollmentItem key={e.id} enrollment={e} records={records} />)}</ul>
      )}
      {openQuotes.length > 0 && (
        <div className="space-y-2">
          <h4 className="text-sm font-semibold">Quotes you haven't used</h4>
          <div className="grid gap-3 lg:grid-cols-2">{openQuotes.map((q) => <QuoteCard key={q.id} quote={q} idPrefix="open-quote" />)}</div>
        </div>
      )}
    </Panel>
  );
}

function EnrollmentItem({ enrollment: e, records }: { enrollment: Enrollment; records: InsuranceRecords }) {
  const state = e.coverageState;
  const premiums = records.premiums.filter((p) => p.enrollmentId === e.id);
  const docs = records.documents.filter((d) => d.enrollmentId === e.id);
  const issued = !!state && (state.covered || state.state === "scheduled");
  return (
    <li className="space-y-3 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-medium">{e.productName} · {e.coverage.label}</p>
          <p className="text-muted-foreground">{e.partnerName}</p>
        </div>
        <div className="flex flex-wrap gap-1">
          {e.kind === "sponsored" && <Badge variant="secondary">Paid by AutoGig</Badge>}
          <Badge variant={stateVariant(state)}>{state?.label ?? PENDING_LABEL[e.status] ?? e.status}</Badge>
        </div>
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-4">
        <Row label="Limit">{limitLabel(e.coverage.limitCents)}</Row>
        <Row label="Deductible">{e.coverage.deductibleCents ? usd(e.coverage.deductibleCents) : "None"}</Row>
        <Row label={<span className="inline-flex items-center gap-1">Premium <DemoTag /></span>}>
          {e.premiumCollection === "sponsored" ? "Paid by AutoGig" : `${usd(e.premiumCents)} / ${e.period}`}
        </Row>
        <Row label="Starts">{day(e.effectiveDate)}</Row>
        <Row label="Ends">{day(e.expiresOn ?? e.endsOn)}</Row>
        <Row label="Renewal">{day(e.renewalDate)}</Row>
        <Row label="Application">{e.applicationRef ?? "—"}</Row>
        <Row label="Policy">{e.providerRef ?? "Not issued"}</Row>
      </dl>
      {e.reason && <p className="text-muted-foreground">Insurer's reason: {e.reason}</p>}
      {e.lastError && <p className="text-warning">Last status check: {e.lastError}</p>}
      {docs.length > 0 && (
        <div>
          <h5 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Documents from the insurer</h5>
          <ul className="mt-1 space-y-1">
            {docs.map((d) => (
              <li key={d.id}><a className="text-primary underline-offset-4 hover:underline" href={apiUrl(documentUrl(d.id))} download>{d.name}</a>
                <span className="text-xs text-muted-foreground"> · {d.kind} · {day(d.issuedAt)}</span></li>
            ))}
          </ul>
        </div>
      )}
      {premiums.length > 0 && (
        <div>
          <h5 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Premiums</h5>
          <ul className="mt-1 space-y-0.5">
            {premiums.map((p) => (
              <li key={p.id} className="flex flex-wrap justify-between gap-2 tabular-nums">
                <span>{p.period}</span>
                <span>{usd(p.amountCents)} · {p.collectedBy === "autogig_agency_bill" ? (p.remitted ? "Passed on to the insurer" : "Held in trust for the insurer")
                  : p.collectedBy === "platform_sponsored" ? "Paid by AutoGig" : "Paid to the insurer directly"}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <details className="text-xs">
        <summary className="cursor-pointer text-muted-foreground">History</summary>
        <ol className="mt-1 space-y-0.5">
          {e.history.map((h, i) => <li key={i}>{day(h.at)} · {PENDING_LABEL[h.status] ?? h.status.replace(/_/g, " ")} <span className="text-muted-foreground">({h.source.replace(/_/g, " ")})</span></li>)}
        </ol>
      </details>
      <EnrollmentActions enrollment={e} canPayPremium={issued && e.premiumCollection === "agency_bill"} />
    </li>
  );
}

function EnrollmentActions({ enrollment: e, canPayPremium }: { enrollment: Enrollment; canPayPremium: boolean }) {
  const check = useAct();
  const cancel = useAct();
  const premium = useAct();
  const [confirming, setConfirming] = React.useState(false);
  const [period, setPeriod] = React.useState(currentMonth);
  const path = `${BASE}/insurance/enrollments/${encodeURIComponent(e.id)}`;
  const canCheck = ["submitted", "pending_provider", "active"].includes(e.status);
  const canCancel = ["submitted", "pending_provider", "active"].includes(e.status) && e.kind !== "sponsored";
  if (!canCheck && !canCancel && !canPayPremium) return null;
  return (
    <div className="space-y-2 border-t pt-3">
      <div className="flex flex-wrap items-center gap-2">
        {canCheck && <BusyButton size="sm" variant="outline" busy={check.busy} onClick={() => void check.run(`${path}/refresh`)}>Check status with the insurer</BusyButton>}
        {canCancel && !confirming && <Button size="sm" variant="ghost" onClick={() => setConfirming(true)}>Cancel plan</Button>}
        {confirming && (
          <span className="flex flex-wrap items-center gap-2" role="group" aria-label="Confirm cancellation">
            <span>{e.status === "active" ? "Ask the insurer to cancel this policy?" : "Withdraw this application?"}</span>
            <BusyButton size="sm" variant="destructive" busy={cancel.busy}
              onClick={async () => { const r = await cancel.run(`${path}/cancel`); if (r.ok) setConfirming(false); }}>Yes, cancel</BusyButton>
            <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>Keep it</Button>
          </span>
        )}
      </div>
      {canPayPremium && (
        <form className="flex flex-wrap items-end gap-2" aria-label="Record a premium payment"
          onSubmit={(ev) => { ev.preventDefault(); void premium.run(`${path}/premiums`, { period }); }}>
          <Field label="Pay the premium for" htmlFor={`premium-${e.id}`}>
            <Input id={`premium-${e.id}`} type="month" value={period} onChange={(ev) => setPeriod(ev.target.value)} className="w-44" required />
          </Field>
          <BusyButton type="submit" size="sm" busy={premium.busy} disabled={!/^\d{4}-\d{2}$/.test(period)}>Pay {usd(e.premiumCents)} (simulated)</BusyButton>
        </form>
      )}
      <ErrorText>{check.error || cancel.error || premium.error}</ErrorText>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------- claims
function ClaimsPanel({ records }: { records: InsuranceRecords }) {
  const issued = records.enrollments.filter((e) => e.status === "active" || e.status === "cancel_requested");
  return (
    <Panel title="Claims" description="Claims go to the insurer, who reviews and decides them and pays any approved amount directly.">
      {issued.length === 0
        ? <p className="text-sm text-muted-foreground">You can send a claim once an insurer has issued one of your policies.</p>
        : <ClaimForm enrollments={issued} />}
      {records.claims.length > 0 && (
        <ul className="space-y-2">{records.claims.map((c) => <ClaimItem key={c.id} claim={c} />)}</ul>
      )}
    </Panel>
  );
}

function ClaimForm({ enrollments }: { enrollments: Enrollment[] }) {
  const { run, busy, error } = useAct();
  const [key, renew] = useIntentKey();
  const [enrollmentId, setEnrollmentId] = React.useState(enrollments[0]?.id ?? "");
  const [kind, setKind] = React.useState("injury");
  const [date, setDate] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [amount, setAmount] = React.useState("0");
  const cents = parseCents(amount, { allowZero: true });
  const valid = !!enrollmentId && !!date && date <= today() && description.trim().length >= 20 && cents !== null;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await run(`${BASE}/insurance/claims`, {
      enrollmentId, kind, incidentDate: date, description: description.trim(), amountCents: cents, idempotencyKey: key,
    });
    if (res.ok) { renew(); setDate(""); setDescription(""); setAmount("0"); }
  };
  return (
    <form onSubmit={(e) => void submit(e)} className="space-y-4" aria-label="Send a claim to the insurer">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Policy" htmlFor="claim-policy">
          <Select id="claim-policy" value={enrollmentId} onChange={(e) => setEnrollmentId(e.target.value)}>
            {enrollments.map((e) => <option key={e.id} value={e.id}>{e.productName} · {e.providerRef}</option>)}
          </Select>
        </Field>
        <Field label="What happened" htmlFor="claim-kind">
          <Select id="claim-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
            {Object.entries(CLAIM_KINDS).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </Select>
        </Field>
        <Field label="Date it happened" htmlFor="claim-date">
          <Input id="claim-date" type="date" max={today()} value={date} onChange={(e) => setDate(e.target.value)} required />
        </Field>
        <Field label="Amount you are claiming (USD)" htmlFor="claim-amount" hint="Enter 0 if you don't know yet.">
          <Input id="claim-amount" inputMode="decimal" value={amount} aria-invalid={cents === null} aria-describedby="claim-amount-hint"
            onChange={(e) => setAmount(e.target.value)} />
        </Field>
      </div>
      <Field label="Describe what happened" htmlFor="claim-desc" hint="At least 20 characters. The insurer may ask you for more.">
        <Textarea id="claim-desc" rows={3} maxLength={2000} value={description} aria-describedby="claim-desc-hint"
          onChange={(e) => setDescription(e.target.value)} required />
      </Field>
      <ErrorText>{error}</ErrorText>
      <BusyButton type="submit" busy={busy} disabled={!valid}>Send claim to the insurer</BusyButton>
    </form>
  );
}

function ClaimItem({ claim: c }: { claim: Claim }) {
  return (
    <li className="space-y-1 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <p className="font-medium">{c.productName} · {CLAIM_KINDS[c.kind] ?? c.kind}</p>
        <Badge variant={c.decision === "approved" ? "success" : c.decision === "denied" || c.decision === "not_accepted" ? "destructive" : "warning"}>
          {c.decision ? CLAIM_DECISION[c.decision] ?? c.decision : CLAIM_STATUS[c.status] ?? c.status}
        </Badge>
      </div>
      <p className="text-muted-foreground">
        Happened {day(c.incidentDate)} · claimed {usd(c.amountCents)} <DemoTag className="align-middle" />
        {c.partnerClaimRef && ` · insurer reference ${c.partnerClaimRef}`}
      </p>
      {c.insurerPaidCents > 0 && <p>The insurer reports paying {usd(c.insurerPaidCents)} directly to you.</p>}
      {c.note && <p className="text-muted-foreground">Note: {c.note}</p>}
      {c.status === "unavailable" && <Note className="text-xs">The insurer couldn't be reached yet. It is sent again automatically with the same reference.</Note>}
    </li>
  );
}
