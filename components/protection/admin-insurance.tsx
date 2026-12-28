"use client";
/** Staff console: insurance records (enrollments, claims, products). Read with protection.view, act with protection.manage. */
import * as React from "react";
import { Plus, Search, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { DataTable, type Column } from "@/components/dashboard/data-table";
import { usd } from "@/lib/capital";
import {
  BASE, CLAIM_DECISION, CLAIM_KINDS, CLAIM_STATUS, ENROLLMENT_STATUSES, NEEDS_POLICY_REF, OVERRIDE_MIN_REASON, PENDING_LABEL,
  PRODUCT_CATEGORIES, day, parseCents, partnerLabel, useProtectionGet,
  type AdminClaim, type AdminClaimDetail, type AdminEnrollment, type AdminPartner, type AdminProduct, type ClaimStatus,
  type CoverageState, type EnrollmentStatus,
} from "@/lib/protection";
import { BusyButton, ErrorText, Field, Loadable, Note, Row, useAct, useCenter } from "./common";
import { DocumentList } from "./reviewer-evidence";

type Can = { manage: boolean };
const stateVariant = (s?: CoverageState) =>
  !s ? "secondary" : s.covered ? "success" : s.state === "scheduled" ? "default" : s.state === "pending" ? "warning" : "secondary";
const statusText = (s: string) => s.replace(/_/g, " ");
const shortId = (id?: string | null) => (id ? id.slice(0, 10) : "—");
const query = (params: Record<string, string>) => {
  const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v.trim() !== ""));
  return q.toString() ? `?${q}` : "";
};

/** Filters that apply on change; the member email applies on Search (or Enter) so typing doesn't fetch every keystroke. */
function EmailSearch({ id, onSearch }: { id: string; onSearch: (email: string) => void }) {
  const [email, setEmail] = React.useState("");
  return (
    <form className="flex items-end gap-2" role="search" onSubmit={(e) => { e.preventDefault(); onSearch(email.trim()); }}>
      <Field label="Member email" htmlFor={id}>
        <Input id={id} type="email" className="w-52" placeholder="name@example.com" value={email} onChange={(e) => setEmail(e.target.value)} />
      </Field>
      <Button type="submit" size="sm" variant="outline"><Search /> Search</Button>
    </form>
  );
}

// ------------------------------------------------------------------------------------------------- enrollments
export function EnrollmentsTab({ partners, can }: { partners: AdminPartner[]; can: Can }) {
  const { version } = useCenter();
  const [f, setF] = React.useState({ status: "", partner: "", kind: "", email: "" });
  const res = useProtectionGet<AdminEnrollment[]>(`${BASE}/admin/enrollments${query({ ...f, limit: "200" })}`, version);
  const [open, setOpen] = React.useState<AdminEnrollment | null>(null);
  const insurers = partners.filter((p) => p.capabilities.includes("insurance"));
  const columns: Column<AdminEnrollment>[] = [
    { key: "product", header: "Plan", render: (e) => <span className="min-w-0"><span className="block font-medium">{e.productName}</span><span className="text-xs text-muted-foreground">{e.coverage.label}</span></span> },
    { key: "member", header: "Member", render: (e) => <span className="font-mono text-xs">{shortId(e.userId)}</span> },
    { key: "partner", header: "Partner", render: (e) => e.partnerName || partnerLabel(e.partner) },
    { key: "status", header: "Status", render: (e) => <Badge variant={stateVariant(e.coverageState)}>{e.coverageState?.label ?? PENDING_LABEL[e.status] ?? statusText(e.status)}</Badge> },
    { key: "policy", header: "Policy", render: (e) => <span className="font-mono text-xs">{e.providerRef ?? "—"}</span> },
    { key: "dates", header: "Cover", render: (e) => <span className="whitespace-nowrap text-xs">{day(e.effectiveDate)} – {day(e.expiresOn)}</span> },
    { key: "open", header: "", className: "text-right", render: (e) => <Button size="sm" variant="ghost" onClick={(ev) => { ev.stopPropagation(); setOpen(e); }}>Open</Button> },
  ];
  return (
    <div className="space-y-4" data-testid="admin-enrollments">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Status" htmlFor="enr-status">
          <Select id="enr-status" value={f.status} onChange={(e) => setF((x) => ({ ...x, status: e.target.value }))}>
            <option value="">Any status</option>
            {ENROLLMENT_STATUSES.map((s) => <option key={s} value={s}>{statusText(s)}</option>)}
          </Select>
        </Field>
        <Field label="Partner" htmlFor="enr-partner">
          <Select id="enr-partner" value={f.partner} onChange={(e) => setF((x) => ({ ...x, partner: e.target.value }))}>
            <option value="">Any partner</option>
            {insurers.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
          </Select>
        </Field>
        <Field label="Kind" htmlFor="enr-kind">
          <Select id="enr-kind" value={f.kind} onChange={(e) => setF((x) => ({ ...x, kind: e.target.value }))}>
            <option value="">Personal and sponsored</option><option value="personal">Personal</option><option value="sponsored">Sponsored</option>
          </Select>
        </Field>
        <EmailSearch id="enr-email" onSearch={(email) => setF((x) => ({ ...x, email }))} />
      </div>
      <Loadable resource={res} what="enrollments">
        {(rows) => <DataTable columns={columns} data={rows} onRowClick={setOpen} />}
      </Loadable>
      {open && <EnrollmentDialog enrollment={(res.data ?? []).find((e) => e.id === open.id) ?? open} can={can} onClose={() => setOpen(null)} />}
    </div>
  );
}

function EnrollmentFacts({ e }: { e: AdminEnrollment }) {
  return (
    <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 text-sm">
      <Row label="Member">{<span className="font-mono text-xs">{e.userId}</span>}</Row>
      <Row label="Partner">{e.partnerName || partnerLabel(e.partner)}</Row>
      <Row label="Kind">{e.kind === "sponsored" ? "Sponsored by AutoGig" : "Personal"}</Row>
      <Row label="Coverage">{e.coverage.label}</Row>
      <Row label="Premium">{e.premiumCollection === "sponsored" ? "Paid by AutoGig" : `${usd(e.premiumCents)} / ${e.period}`}</Row>
      <Row label="Application">{e.applicationRef ?? "—"}</Row>
      <Row label="Policy reference">{e.providerRef ?? "Not issued"}</Row>
      <Row label="Effective">{day(e.effectiveDate)}</Row>
      <Row label="Expires">{day(e.expiresOn)}</Row>
      <Row label="Record status">{statusText(e.status)}</Row>
    </dl>
  );
}

function EnrollmentDialog({ enrollment: e, can, onClose }: { enrollment: AdminEnrollment; can: Can; onClose: () => void }) {
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>{e.productName}</DialogTitle>
        <DialogDescription>
          <Badge variant={stateVariant(e.coverageState)}>{e.coverageState?.label ?? statusText(e.status)}</Badge>
        </DialogDescription>
      </DialogHeader>
      <div className="space-y-4">
        <EnrollmentFacts e={e} />
        {e.overrideReason && <Note title="Last manual override">{e.overrideReason}</Note>}
        {e.lastError && <p className="text-sm text-warning">Last status check: {e.lastError}</p>}
        <details className="text-sm">
          <summary className="cursor-pointer font-medium">History ({e.history.length})</summary>
          <ol className="mt-2 divide-y rounded-lg border text-xs">
            {e.history.map((h, i) => (
              <li key={i} className="flex justify-between gap-2 px-3 py-1.5"><span>{statusText(h.status)}</span>
                <span className="text-muted-foreground">{day(h.at)} · {statusText(h.source)}</span></li>
            ))}
          </ol>
        </details>
        {can.manage ? <OverrideForm key={e.id + e.status} enrollment={e} onDone={onClose} />
          : <p className="text-xs text-muted-foreground">Recording a status the insurer confirmed outside its API needs protection.manage.</p>}
      </div>
    </Dialog>
  );
}

/** A status the insurer confirmed outside its API: reason required, audited, and never cover without the policy reference. */
function OverrideForm({ enrollment: e, onDone }: { enrollment: AdminEnrollment; onDone: () => void }) {
  const { run, busy, error } = useAct();
  const choices = ENROLLMENT_STATUSES.filter((s) => s !== e.status);
  const [status, setStatus] = React.useState<EnrollmentStatus>(choices[0]);
  const [reason, setReason] = React.useState("");
  const [providerRef, setProviderRef] = React.useState(e.providerRef ?? "");
  const [effectiveDate, setEffectiveDate] = React.useState(e.effectiveDate ?? "");
  const [expiresOn, setExpiresOn] = React.useState(e.expiresOn ?? "");
  const needsRef = NEEDS_POLICY_REF.includes(status);
  const reasonOk = reason.trim().replace(/\s+/g, " ").length >= OVERRIDE_MIN_REASON;
  const refOk = !needsRef || (providerRef.trim() !== "" && effectiveDate !== "");
  const datesOk = !needsRef || !expiresOn || !effectiveDate || expiresOn > effectiveDate;
  return (
    <form className="space-y-3 border-t pt-4" aria-label="Record an insurer-confirmed status" onSubmit={async (ev) => {
      ev.preventDefault();
      const r = await run(`${BASE}/admin/enrollments/${encodeURIComponent(e.id)}/status`, {
        status, reason: reason.trim(), ...(needsRef ? { providerRef: providerRef.trim(), effectiveDate, expiresOn } : {}),
      });
      if (r.ok) onDone();
    }}>
      <p className="text-sm font-medium">Record a status the insurer confirmed</p>
      <Field label="New status" htmlFor="ovr-status">
        <Select id="ovr-status" value={status} onChange={(ev) => setStatus(ev.target.value as EnrollmentStatus)}>
          {choices.map((s) => <option key={s} value={s}>{statusText(s)}</option>)}
        </Select>
      </Field>
      {needsRef && (
        <>
          <Note>Cover can&apos;t be marked {statusText(status)} without the insurer&apos;s policy reference and effective date.</Note>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Policy reference" htmlFor="ovr-ref">
              <Input id="ovr-ref" maxLength={80} value={providerRef} aria-invalid={!providerRef.trim()} onChange={(ev) => setProviderRef(ev.target.value)} required />
            </Field>
            <Field label="Effective date" htmlFor="ovr-eff">
              <Input id="ovr-eff" type="date" value={effectiveDate} aria-invalid={!effectiveDate} onChange={(ev) => setEffectiveDate(ev.target.value)} required />
            </Field>
            <Field label="Expires (optional)" htmlFor="ovr-exp">
              <Input id="ovr-exp" type="date" min={effectiveDate || undefined} value={expiresOn} aria-invalid={!datesOk} onChange={(ev) => setExpiresOn(ev.target.value)} />
            </Field>
          </div>
          {!datesOk && <ErrorText>The expiry date must be after the effective date.</ErrorText>}
        </>
      )}
      <Field label="Reason and the insurer's evidence" htmlFor="ovr-reason"
        hint={`At least ${OVERRIDE_MIN_REASON} characters: who at the insurer confirmed it, and how. Recorded in the audit log; the member is told the new status.`}>
        <Textarea id="ovr-reason" rows={3} maxLength={500} value={reason} aria-describedby="ovr-reason-hint" aria-invalid={reason !== "" && !reasonOk}
          onChange={(ev) => setReason(ev.target.value)} required />
      </Field>
      <ErrorText>{error}</ErrorText>
      <DialogFooter className="mt-2">
        <BusyButton type="submit" busy={busy} disabled={!reasonOk || !refOk || !datesOk}>Record status</BusyButton>
      </DialogFooter>
    </form>
  );
}

// ------------------------------------------------------------------------------------------------- claims
const CLAIM_STATUSES = Object.keys(CLAIM_STATUS) as ClaimStatus[];
const claimBadge = (c: AdminClaim) => (
  <Badge variant={c.decision === "approved" ? "success" : c.decision === "denied" || c.decision === "not_accepted" ? "destructive" : c.decision ? "default" : "warning"}>
    {c.decision ? CLAIM_DECISION[c.decision] ?? c.decision : CLAIM_STATUS[c.status] ?? c.status}
  </Badge>
);

export function ClaimsTab({ partners }: { partners: AdminPartner[] }) {
  const { version } = useCenter();
  const [f, setF] = React.useState({ status: "", partner: "", email: "" });
  const res = useProtectionGet<AdminClaim[]>(`${BASE}/admin/claims${query({ ...f, limit: "200" })}`, version);
  const [open, setOpen] = React.useState<string | null>(null);
  const insurers = partners.filter((p) => p.capabilities.includes("insurance"));
  const columns: Column<AdminClaim>[] = [
    { key: "claim", header: "Claim", render: (c) => <span className="min-w-0"><span className="block font-medium">{c.productName}</span><span className="text-xs text-muted-foreground">{CLAIM_KINDS[c.kind] ?? c.kind}</span></span> },
    { key: "member", header: "Member", render: (c) => <span className="font-mono text-xs">{shortId(c.userId)}</span> },
    { key: "partner", header: "Partner", render: (c) => c.partnerName || partnerLabel(c.partner) },
    { key: "status", header: "Status", render: claimBadge },
    { key: "amount", header: "Claimed", className: "text-right", render: (c) => <span className="tabular-nums">{usd(c.amountCents)}</span> },
    { key: "docs", header: "Files", className: "text-right", render: (c) => <span className="tabular-nums">{c.documents ?? 0}</span> },
    { key: "incident", header: "Happened", render: (c) => <span className="whitespace-nowrap">{day(c.incidentDate)}</span> },
    { key: "open", header: "", className: "text-right", render: (c) => <Button size="sm" variant="ghost" onClick={(ev) => { ev.stopPropagation(); setOpen(c.id); }}>Open</Button> },
  ];
  return (
    <div className="space-y-4" data-testid="admin-claims">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Status" htmlFor="clm-status">
          <Select id="clm-status" value={f.status} onChange={(e) => setF((x) => ({ ...x, status: e.target.value }))}>
            <option value="">Any status</option>
            {CLAIM_STATUSES.map((s) => <option key={s} value={s}>{CLAIM_STATUS[s]}</option>)}
          </Select>
        </Field>
        <Field label="Partner" htmlFor="clm-partner">
          <Select id="clm-partner" value={f.partner} onChange={(e) => setF((x) => ({ ...x, partner: e.target.value }))}>
            <option value="">Any partner</option>
            {insurers.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
          </Select>
        </Field>
        <EmailSearch id="clm-email" onSearch={(email) => setF((x) => ({ ...x, email }))} />
      </div>
      <p className="text-xs text-muted-foreground">The list leaves out what members wrote. Opening a claim shows it and is recorded in the audit log.</p>
      <Loadable resource={res} what="claims">
        {(rows) => <DataTable columns={columns} data={rows} onRowClick={(c) => setOpen(c.id)} />}
      </Loadable>
      {open && <ClaimDialog claimId={open} onClose={() => setOpen(null)} />}
    </div>
  );
}

function ClaimDialog({ claimId, onClose }: { claimId: string; onClose: () => void }) {
  const res = useProtectionGet<AdminClaimDetail>(`${BASE}/admin/claims/${encodeURIComponent(claimId)}`);
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <Loadable resource={res} what="the claim">
        {({ claim: c, documents, enrollment }) => (
          <div className="space-y-4" data-testid="admin-claim-detail">
            <DialogHeader className="mb-0">
              <DialogTitle>{c.productName} · {CLAIM_KINDS[c.kind] ?? c.kind}</DialogTitle>
              <DialogDescription>{claimBadge(c)}</DialogDescription>
            </DialogHeader>
            <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 text-sm">
              <Row label="Member"><span className="font-mono text-xs">{c.userId}</span></Row>
              <Row label="Happened">{day(c.incidentDate)}</Row>
              <Row label="Claimed">{usd(c.amountCents)}</Row>
              <Row label="Insurer paid">{c.insurerPaidCents ? usd(c.insurerPaidCents) : "—"}</Row>
              <Row label="Insurer reference">{c.partnerClaimRef ?? "Not sent yet"}</Row>
              <Row label="Filed">{day(c.createdAt)}</Row>
            </dl>
            <section>
              <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">What the member wrote</h3>
              <p className="whitespace-pre-wrap rounded-lg border bg-muted/30 px-3 py-2 text-sm">{c.description || "—"}</p>
              {c.note && <p className="mt-1 text-xs text-muted-foreground">Insurer&apos;s note: {c.note}</p>}
            </section>
            <section>
              <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Supporting files ({documents.length})</h3>
              <DocumentList documents={documents} empty="No files attached." />
            </section>
            <section>
              <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Policy</h3>
              {enrollment ? (
                <div className="space-y-2 rounded-lg border p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                    <span className="font-medium">{enrollment.productName} · {enrollment.coverage.label}</span>
                    <Badge variant={stateVariant(enrollment.coverageState)}>{enrollment.coverageState?.label ?? statusText(enrollment.status)}</Badge>
                  </div>
                  <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 text-sm">
                    <Row label="Policy reference">{enrollment.providerRef ?? "Not issued"}</Row>
                    <Row label="Cover">{day(enrollment.effectiveDate)} – {day(enrollment.expiresOn)}</Row>
                  </dl>
                </div>
              ) : <p className="text-sm text-muted-foreground">The plan record wasn&apos;t found.</p>}
            </section>
          </div>
        )}
      </Loadable>
    </Dialog>
  );
}

// ------------------------------------------------------------------------------------------------- products
type OptionDraft = { key: string; label: string; limit: string; premium: string; deductible: string };
const toDraft = (o: AdminProduct["options"][number]): OptionDraft => ({
  key: o.key, label: o.label, limit: String(o.limitCents / 100), premium: String(o.basePremiumCents / 100), deductible: String(o.deductibleCents / 100),
});
const EMPTY_OPTION: OptionDraft = { key: "", label: "", limit: "0", premium: "", deductible: "0" };

export function ProductsTab({ partners, can }: { partners: AdminPartner[]; can: Can }) {
  const { version } = useCenter();
  const res = useProtectionGet<AdminProduct[]>(`${BASE}/admin/products`, version);
  const [editing, setEditing] = React.useState<AdminProduct | "new" | null>(null);
  const premiums = (p: AdminProduct) => {
    const v = p.options.map((o) => o.basePremiumCents);
    return v.length ? (Math.min(...v) === Math.max(...v) ? usd(v[0]) : `${usd(Math.min(...v))}–${usd(Math.max(...v))}`) : "—";
  };
  const columns: Column<AdminProduct>[] = [
    { key: "name", header: "Product", render: (p) => <span className="min-w-0"><span className="block font-medium">{p.name}</span><span className="font-mono text-xs text-muted-foreground">{p.productId}</span></span> },
    { key: "category", header: "Category", render: (p) => PRODUCT_CATEGORIES[p.category] ?? p.category },
    { key: "partner", header: "Partner", render: (p) => partnerLabel(p.partner) },
    { key: "options", header: "Options", render: (p) => <span className="whitespace-nowrap tabular-nums">{p.options.length} · {premiums(p)}</span> },
    { key: "status", header: "Status", render: (p) => <Badge variant={p.status === "active" ? "success" : "secondary"}>{p.status === "active" ? "Offered" : "Hidden"}</Badge> },
    { key: "source", header: "Source", render: (p) => <span className="text-xs text-muted-foreground">{p.source === "staff" ? "Added by staff" : "Partner catalogue"}</span> },
    { key: "open", header: "", className: "text-right", render: (p) => <Button size="sm" variant="ghost" onClick={(ev) => { ev.stopPropagation(); setEditing(p); }}>{can.manage ? "Edit" : "View"}</Button> },
  ];
  return (
    <div className="space-y-4" data-testid="admin-products">
      <Note>Hiding a product stops new quotes only; existing policies are never touched. Prices of a partner&apos;s own product come from the partner.</Note>
      <Loadable resource={res} what="products">
        {(rows) => (
          <DataTable columns={columns} data={rows} searchKeys={["name", "productId", "category", "partner"]} searchPlaceholder="Search products"
            onRowClick={setEditing}
            toolbar={can.manage && <Button size="sm" onClick={() => setEditing("new")}><Plus /> Add product</Button>} />
        )}
      </Loadable>
      {editing && <ProductDialog product={editing === "new" ? null : editing} partners={partners} can={can} onClose={() => setEditing(null)} />}
    </div>
  );
}

function ProductDialog({ product, partners, can, onClose }: { product: AdminProduct | null; partners: AdminPartner[]; can: Can; onClose: () => void }) {
  const { run, busy, error } = useAct();
  const insurers = partners.filter((p) => p.capabilities.includes("insurance"));
  const creating = product === null;
  const optionsEditable = creating || product.source === "staff";
  const readOnly = !can.manage;
  const [f, setF] = React.useState({
    partner: product?.partner ?? insurers[0]?.slug ?? "", code: product?.code ?? "", category: product?.category ?? "accident",
    name: product?.name ?? "", description: product?.description ?? "", exclusions: product?.exclusions ?? "",
    waitingDays: String(product?.waitingDays ?? 0), manual: product?.manual ?? false,
    jurisdictions: (product?.jurisdictions ?? []).join(", "), status: product?.status ?? "active",
  });
  const [options, setOptions] = React.useState<OptionDraft[]>(product ? product.options.map(toDraft) : [{ ...EMPTY_OPTION }]);
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((x) => ({ ...x, [k]: v }));
  const setOption = (i: number, k: keyof OptionDraft, v: string) => setOptions((xs) => xs.map((o, j) => (j === i ? { ...o, [k]: v } : o)));
  const days = Number(f.waitingDays);
  const daysOk = Number.isInteger(days) && days >= 0 && days <= 365;
  const juris = f.jurisdictions.split(/[\s,]+/).map((j) => j.trim().toUpperCase()).filter(Boolean);
  const jurisOk = juris.every((j) => j.length >= 2 && j.length <= 6);
  const parsedOptions = options.map((o) => ({
    key: o.key.trim(), label: o.label.trim(), limitCents: parseCents(o.limit, { allowZero: true }),
    basePremiumCents: parseCents(o.premium), deductibleCents: parseCents(o.deductible, { allowZero: true }),
  }));
  const optionsOk = !optionsEditable || (parsedOptions.length >= 1 && parsedOptions.length <= 6
    && parsedOptions.every((o) => o.key && o.label && o.limitCents !== null && o.basePremiumCents !== null && o.deductibleCents !== null)
    && new Set(parsedOptions.map((o) => o.key)).size === parsedOptions.length);
  const codeOk = !creating || /^[a-z0-9_]{1,40}$/.test(f.code.trim().toLowerCase());
  const valid = f.name.trim().length >= 3 && daysOk && jurisOk && optionsOk && codeOk && (!creating || !!f.partner);
  const submit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    const common = {
      name: f.name.trim(), description: f.description.trim(), exclusions: f.exclusions.trim(), waitingDays: days, manual: f.manual,
      jurisdictions: juris.length ? juris : null,
    };
    const r = creating
      ? await run(`${BASE}/admin/products`, { ...common, partner: f.partner, code: f.code.trim().toLowerCase(), category: f.category, options: parsedOptions })
      : await run(`${BASE}/admin/products/${encodeURIComponent(product.id)}`, { ...common, status: f.status, ...(optionsEditable ? { options: parsedOptions } : {}) }, "PATCH");
    if (r.ok) onClose();
  };
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>{creating ? "Add a product" : product.name}</DialogTitle>
        <DialogDescription>{creating ? "For a partner whose sandbox lists it but whose adapter doesn't yet." : <span className="font-mono text-xs">{product.productId}</span>}</DialogDescription>
      </DialogHeader>
      <form className="space-y-4" aria-label={creating ? "Add a product" : "Edit product"} onSubmit={(ev) => void submit(ev)}>
        <fieldset disabled={readOnly} className="space-y-4">
          {creating && (
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Partner" htmlFor="prd-partner">
                <Select id="prd-partner" value={f.partner} onChange={(ev) => set("partner", ev.target.value)}>
                  {insurers.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
                </Select>
              </Field>
              <Field label="Code" htmlFor="prd-code" hint="Letters, digits, underscores.">
                <Input id="prd-code" maxLength={40} value={f.code} aria-invalid={f.code !== "" && !codeOk} aria-describedby="prd-code-hint" onChange={(ev) => set("code", ev.target.value)} required />
              </Field>
              <Field label="Category" htmlFor="prd-category">
                <Select id="prd-category" value={f.category} onChange={(ev) => set("category", ev.target.value)}>
                  {Object.entries(PRODUCT_CATEGORIES).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
                </Select>
              </Field>
            </div>
          )}
          <Field label="Name" htmlFor="prd-name">
            <Input id="prd-name" maxLength={120} value={f.name} aria-invalid={f.name !== "" && f.name.trim().length < 3} onChange={(ev) => set("name", ev.target.value)} required />
          </Field>
          <Field label="Description" htmlFor="prd-desc">
            <Textarea id="prd-desc" rows={2} maxLength={600} value={f.description} onChange={(ev) => set("description", ev.target.value)} />
          </Field>
          <Field label="Exclusions" htmlFor="prd-excl">
            <Textarea id="prd-excl" rows={2} maxLength={600} value={f.exclusions} onChange={(ev) => set("exclusions", ev.target.value)} />
          </Field>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Waiting period (days)" htmlFor="prd-wait">
              <Input id="prd-wait" inputMode="numeric" value={f.waitingDays} aria-invalid={!daysOk} onChange={(ev) => set("waitingDays", ev.target.value)} />
            </Field>
            <Field label="Jurisdictions" htmlFor="prd-juris" hint="US-CA, US-*, GB. Blank: the partner's.">
              <Input id="prd-juris" value={f.jurisdictions} aria-invalid={!jurisOk} aria-describedby="prd-juris-hint" onChange={(ev) => set("jurisdictions", ev.target.value)} />
            </Field>
            {!creating && (
              <Field label="Status" htmlFor="prd-status">
                <Select id="prd-status" value={f.status} onChange={(ev) => set("status", ev.target.value as "active" | "hidden")}>
                  <option value="active">Offered to members</option><option value="hidden">Hidden (no new quotes)</option>
                </Select>
              </Field>
            )}
          </div>
          <label htmlFor="prd-manual" className="flex items-center gap-2 text-sm">
            <Checkbox id="prd-manual" checked={f.manual} onCheckedChange={(v) => set("manual", v)} />
            Manual underwriting (the insurer answers by hand)
          </label>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Coverage options</legend>
            {!optionsEditable && <p className="text-xs text-muted-foreground">Options of a partner&apos;s own product come from the partner and can&apos;t be changed here.</p>}
            <div className="overflow-x-auto">
              <table className="w-full min-w-[520px] text-left text-sm">
                <thead className="text-[11px] uppercase tracking-wider text-muted-foreground">
                  <tr><th className="py-1 pr-2 font-medium">Key</th><th className="py-1 pr-2 font-medium">Label</th><th className="py-1 pr-2 font-medium">Limit $</th>
                    <th className="py-1 pr-2 font-medium">Premium $</th><th className="py-1 pr-2 font-medium">Deductible $</th><th className="py-1"><span className="sr-only">Remove</span></th></tr>
                </thead>
                <tbody className="divide-y">
                  {options.map((o, i) => (
                    <tr key={i}>
                      {(["key", "label", "limit", "premium", "deductible"] as const).map((k) => (
                        <td key={k} className="py-1 pr-2">
                          <Input aria-label={`Option ${i + 1} ${k}`} className="h-8" value={o[k]} disabled={!optionsEditable}
                            inputMode={k === "key" || k === "label" ? undefined : "decimal"} maxLength={k === "label" ? 80 : 20}
                            onChange={(ev) => setOption(i, k, ev.target.value)} />
                        </td>
                      ))}
                      <td className="py-1 text-right">
                        {optionsEditable && options.length > 1 && (
                          <Button type="button" size="icon" variant="ghost" aria-label={`Remove option ${i + 1}`} onClick={() => setOptions((xs) => xs.filter((_, j) => j !== i))}><Trash2 /></Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {optionsEditable && options.length < 6 && (
              <Button type="button" size="sm" variant="outline" onClick={() => setOptions((xs) => [...xs, { ...EMPTY_OPTION }])}><Plus /> Add option</Button>
            )}
            {optionsEditable && !optionsOk && <p className="text-xs text-warning">Each option needs a unique key, a label and a positive premium.</p>}
          </fieldset>
        </fieldset>
        <ErrorText>{error}</ErrorText>
        <DialogFooter>
          <Button type="button" variant="ghost" onClick={onClose}>{readOnly ? "Close" : "Cancel"}</Button>
          {!readOnly && <BusyButton type="submit" busy={busy} disabled={!valid}>{creating ? "Add product" : "Save changes"}</BusyButton>}
        </DialogFooter>
      </form>
    </Dialog>
  );
}
