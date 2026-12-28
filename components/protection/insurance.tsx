"use client";
import * as React from "react";
import { Download, Paperclip, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { apiCall, apiUrl } from "@/lib/api";
import { usd } from "@/lib/capital";
import { fileToBase64 } from "@/lib/credit";
import {
  AGE_BANDS, BASE, CLAIM_DECISION, CLAIM_KINDS, CLAIM_STATUS, DOC_ACCEPT, DOC_TYPES, MAX_CLAIM_DOCS, MAX_DOC_BYTES, OCCUPATIONS,
  PENDING_LABEL, WORK_SETTINGS, claimFileUrl, claimOpenForDocuments, currentMonth, day, documentUrl, fileSize, parseCents, today, useProtectionGet,
  type Claim, type CoverageState, type Enrollment, type InsuranceRecords, type Profile, type ProductsResponse,
} from "@/lib/protection";
import { BusyButton, DemoTag, ErrorText, Field, Loadable, Note, OFFLINE, Panel, Row, describe, useAct, useCenter, useIntentKey } from "./common";
import { ProductCatalog, QuoteCard, limitLabel } from "./insurance-catalog";
import { PartnerMarketplace } from "./partner-market";

export function InsuranceSection() {
  const { version } = useCenter();
  const products = useProtectionGet<ProductsResponse>(`${BASE}/insurance/products`, version);
  const records = useProtectionGet<InsuranceRecords>(`${BASE}/insurance/records`, version);
  return (
    <div className="space-y-5">
      <PartnerMarketplace />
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
        <Panel title="Compare plans" description="Simulated plans. AutoGig is not an insurer and no insurer is connected yet.">
          <ProductCatalog data={products.data} idPrefix="ins" />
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

/** Claims take the same supporting files as assistance requests: PDF, PNG or JPEG, up to 2 MB each, at most five per claim. */
const fileProblem = (f: File) => (f.size === 0 || f.size > MAX_DOC_BYTES || !DOC_TYPES.includes(f.type)
  ? `${f.name}: use a PDF, PNG or JPEG up to ${MAX_DOC_BYTES / (1024 * 1024)} MB.` : "");
const asDocument = async (f: File) => ({ label: f.name.slice(0, 80), contentBase64: await fileToBase64(f) });

function ClaimForm({ enrollments }: { enrollments: Enrollment[] }) {
  const { run, busy, error } = useAct();
  const [key, renew] = useIntentKey();
  const [files, setFiles] = React.useState<File[]>([]);
  const [reading, setReading] = React.useState(false);
  const [readError, setReadError] = React.useState("");
  const problems = files.map(fileProblem).filter(Boolean);
  const filesOk = problems.length === 0 && files.length <= MAX_CLAIM_DOCS;
  const [enrollmentId, setEnrollmentId] = React.useState(enrollments[0]?.id ?? "");
  const [kind, setKind] = React.useState("injury");
  const [date, setDate] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [amount, setAmount] = React.useState("0");
  const cents = parseCents(amount, { allowZero: true });
  const valid = !!enrollmentId && !!date && date <= today() && description.trim().length >= 20 && cents !== null && filesOk;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setReadError("");
    let documents: { label: string; contentBase64: string }[];
    setReading(true);
    try {
      documents = await Promise.all(files.map(asDocument));
    } catch {
      setReadError("One of the files could not be read. Remove it and try again.");
      return;
    } finally {
      setReading(false);
    }
    const res = await run(`${BASE}/insurance/claims`, {
      enrollmentId, kind, incidentDate: date, description: description.trim(), amountCents: cents, idempotencyKey: key, documents,
    });
    if (res.ok) { renew(); setDate(""); setDescription(""); setAmount("0"); setFiles([]); }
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
      <fieldset className="space-y-2" data-testid="claim-documents">
        <legend className="text-sm font-medium">Supporting documents (optional)</legend>
        <p id="claim-files-hint" className="text-xs text-muted-foreground">
          Up to {MAX_CLAIM_DOCS} files, PDF, PNG or JPEG, {MAX_DOC_BYTES / (1024 * 1024)} MB each: receipts, photos, a police or incident report.
          Stored encrypted; only you, the insurer and authorised reviewers can open them. This is a demo: don&apos;t upload real medical or identity documents.
        </p>
        <Input id="claim-files" type="file" multiple accept={DOC_ACCEPT} aria-describedby="claim-files-hint" aria-label="Choose supporting documents"
          onChange={(e) => {
            const chosen = Array.from(e.target.files ?? []);
            e.target.value = "";
            setFiles((xs) => [...xs, ...chosen].slice(0, MAX_CLAIM_DOCS + 1));
          }} />
        {files.length > 0 && (
          <ul className="divide-y rounded-lg border text-sm">
            {files.map((f, i) => (
              <li key={`${f.name}-${i}`} className="flex items-center justify-between gap-2 px-3 py-1.5">
                <span className="flex min-w-0 items-center gap-1.5"><Paperclip className="size-3.5 shrink-0" aria-hidden /><span className="truncate">{f.name}</span></span>
                <span className="flex shrink-0 items-center gap-1">
                  <span className={`text-xs tabular-nums ${fileProblem(f) ? "text-destructive" : "text-muted-foreground"}`}>{fileSize(f.size)}</span>
                  <Button type="button" variant="ghost" size="icon" aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))}><Trash2 /></Button>
                </span>
              </li>
            ))}
          </ul>
        )}
        {!filesOk && <ErrorText>{files.length > MAX_CLAIM_DOCS ? `At most ${MAX_CLAIM_DOCS} files per claim.` : problems.join(" ")}</ErrorText>}
      </fieldset>
      <ErrorText>{readError || error}</ErrorText>
      <BusyButton type="submit" busy={busy || reading} disabled={!valid}>Send claim to the insurer</BusyButton>
    </form>
  );
}

function ClaimItem({ claim: c }: { claim: Claim }) {
  const docs = c.documents ?? 0;
  return (
    <li className="space-y-1 rounded-lg border p-3 text-sm" data-testid="claim-item">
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
      {!!c.files?.length && (
        <ul className="space-y-1 border-t pt-2" aria-label="Your claim files">
          {c.files.map((f) => (
            <li key={f.id} className="flex items-center justify-between gap-2">
              <span className="min-w-0 truncate">{f.label} <span className="text-muted-foreground">({fileSize(f.size)})</span></span>
              <a className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border px-3 text-xs font-medium hover:bg-accent"
                href={apiUrl(claimFileUrl(f.id))} download aria-label={`Download ${f.label}`}>
                <Download className="size-3.5" aria-hidden /> Download
              </a>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-2">
        <span className="flex items-center gap-1.5 text-muted-foreground"><Paperclip className="size-3.5" aria-hidden />
          {docs === 0 ? "No documents attached" : `${docs} document${docs === 1 ? "" : "s"} attached`}</span>
        {claimOpenForDocuments(c) && docs < MAX_CLAIM_DOCS && <AddClaimDocument claimId={c.id} />}
      </div>
    </li>
  );
}

/** Add one supporting file to a claim the insurer hasn't decided yet. */
function AddClaimDocument({ claimId }: { claimId: string }) {
  const { refreshAll } = useCenter();
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  const [added, setAdded] = React.useState("");
  const inputId = React.useId();
  const add = async (file: File) => {
    setError(""); setAdded("");
    const problem = fileProblem(file);
    if (problem) return setError(problem);
    setBusy(true);
    try {
      const res = await apiCall(`${BASE}/insurance/claims/${encodeURIComponent(claimId)}/documents`, await asDocument(file));
      if (!res) setError(OFFLINE);
      else if (res.status >= 400) setError(describe(res.data, res.status));
      else { setAdded(`${file.name} added.`); refreshAll(); }
    } catch {
      setError(`${file.name}: the file could not be read.`);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-1">
      <input id={inputId} type="file" accept={DOC_ACCEPT} className="peer sr-only" disabled={busy} onChange={(e) => {
        const file = e.target.files?.[0];
        e.target.value = "";
        if (file) void add(file);
      }} />
      <label htmlFor={inputId} className={`inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md border px-3 text-xs font-medium hover:bg-accent peer-focus-visible:ring-2 peer-focus-visible:ring-ring ${busy ? "pointer-events-none opacity-60" : ""}`}>
        <Paperclip className="size-3.5" aria-hidden /> {busy ? "Adding…" : "Add document"}
      </label>
      <ErrorText>{error}</ErrorText>
      {added && <p role="status" className="text-xs text-success">{added}</p>}
    </div>
  );
}
