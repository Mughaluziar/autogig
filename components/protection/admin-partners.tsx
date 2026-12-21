"use client";
import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { ADMIN, CATEGORIES, PRODUCT_STATUS, PROVIDER_STATUS, categoryName, dateOf, label, toCents, useDo, useGet, type Entitlement, type PartnerProduct } from "@/lib/insurer";
import type { Provider } from "@/components/insurer/onboarding";

type Can = { manage: boolean };
type Doc = { id: string; kind: string; label: string; status: string; note?: string };
type AdminApp = { id: string; providerId: string; productName: string; kind: string; status: string; createdAt?: string };

/** Staff review for insurance partners: providers and licences, products, applications overview, and plan entitlements. */
export function PartnersAdmin({ can }: { can: Can }) {
  const [version, setVersion] = React.useState(0);
  const bump = () => setVersion((v) => v + 1);
  return (
    <div className="space-y-6">
      <p role="note" className="rounded-lg border bg-muted/40 p-3 text-sm">Providers cannot publish products or see customer data until approved here. Approval needs an accepted licence document. Staff never see applicants&apos; answers in the overview.</p>
      <Providers can={can} version={version} onChange={bump} />
      <Products can={can} version={version} onChange={bump} />
      <Applications version={version} />
      <Entitlements can={can} version={version} onChange={bump} />
    </div>
  );
}

const Section = ({ title, children }: { title: string; children: React.ReactNode }) => <section className="space-y-3 rounded-2xl border bg-card p-4"><h3 className="text-base font-semibold">{title}</h3>{children}</section>;

function Decision({ path, can, options, onDone }: { path: string; can: Can; options: string[]; onDone: () => void }) {
  const act = useDo();
  const [reason, setReason] = React.useState("");
  const go = async (d: string) => { const r = await act.run(path, { decision: d, reason }); if (r.ok) { setReason(""); onDone(); } };
  if (!can.manage) return <p className="text-xs text-muted-foreground">You can view but not decide (protection.manage needed).</p>;
  return (
    <div className="space-y-2">
      <Input aria-label="Reason" placeholder="Reason (required to reject or suspend)" value={reason} onChange={(e) => setReason(e.target.value)} />
      <div className="flex flex-wrap gap-2">{options.map((o) => <Button key={o} size="sm" variant={o === "approve" ? "default" : "outline"} disabled={act.busy || (o !== "approve" && !reason.trim())} onClick={() => void go(o)}>{label(o)}</Button>)}</div>
      {act.error && <p role="alert" className="text-sm text-destructive">{act.error}</p>}
    </div>
  );
}

function Providers({ can, version, onChange }: { can: Can; version: number; onChange: () => void }) {
  const [status, setStatus] = React.useState("pending");
  const list = useGet<{ providers: Provider[] }>(`${ADMIN}/providers${status ? `?status=${status}` : ""}`, version);
  const [open, setOpen] = React.useState<string | null>(null);
  return (
    <Section title="Providers and licences">
      <Select aria-label="Provider status" className="w-48" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All</option>{Object.entries(PROVIDER_STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>
      {!list.loaded ? <p role="status" className="text-sm text-muted-foreground">Loading…</p> : !list.data?.providers.length ? <p className="text-sm text-muted-foreground">No providers with this status.</p> : (
        <ul className="space-y-2">{list.data.providers.map((p) => (
          <li key={p.id} className="rounded-xl border p-3">
            <button className="flex w-full items-center justify-between gap-2 text-left" aria-expanded={open === p.id} onClick={() => setOpen(open === p.id ? null : p.id)}>
              <span><span className="font-medium">{p.legalName}</span><span className="block text-xs text-muted-foreground">{p.country} · {p.licenseAuthority} · {p.licenseNumber}</span></span>
              <Badge variant={p.status === "approved" ? "success" : p.status === "pending" ? "warning" : "secondary"}>{PROVIDER_STATUS[p.status] ?? p.status}</Badge>
            </button>
            {open === p.id && <ProviderDetail id={p.id} can={can} version={version} onChange={onChange} />}
          </li>))}</ul>
      )}
    </Section>
  );
}

function ProviderDetail({ id, can, version, onChange }: { id: string; can: Can; version: number; onChange: () => void }) {
  const d = useGet<{ provider: Provider; documents: Doc[] }>(`${ADMIN}/providers/${id}`, version);
  if (!d.data) return <p className="mt-3 text-sm text-muted-foreground">Loading…</p>;
  const p = d.data.provider;
  return (
    <div className="mt-3 space-y-3 border-t pt-3 text-sm">
      <dl className="grid gap-1 sm:grid-cols-2"><div>Contact: {p.contactName} ({p.contactEmail})</div><div>Website: {p.website || "none"}</div></dl>
      {p.description && <p className="text-muted-foreground">{p.description}</p>}
      <ul className="divide-y rounded-lg border">{d.data.documents.length === 0 ? <li className="p-2 text-muted-foreground">No documents uploaded.</li> : d.data.documents.map((doc) => <DocRow key={doc.id} doc={doc} can={can} onChange={onChange} />)}</ul>
      <Decision path={`${ADMIN}/providers/${id}/decision`} can={can} options={["approve", "reject", "suspend"]} onDone={onChange} />
    </div>
  );
}

function DocRow({ doc, can, onChange }: { doc: Doc; can: Can; onChange: () => void }) {
  const act = useDo();
  const [note, setNote] = React.useState("");
  const review = async (accept: boolean) => { const r = await act.run(`${ADMIN}/documents/${doc.id}/review`, { accept, note }); if (r.ok) onChange(); };
  return (
    <li className="space-y-2 p-2">
      <div className="flex flex-wrap items-center justify-between gap-2"><a className="font-medium text-primary hover:underline" href={`${ADMIN}/documents/${doc.id}/file`} target="_blank" rel="noreferrer">{doc.label}</a>
        <span className="text-xs text-muted-foreground">{label(doc.kind)}</span><Badge variant={doc.status === "accepted" ? "success" : doc.status === "rejected" ? "destructive" : "warning"}>{label(doc.status)}</Badge></div>
      {can.manage && doc.status === "pending" && <div className="flex flex-wrap gap-2"><Input aria-label="Review note" className="min-w-0 flex-1" placeholder="Note (required to reject)" value={note} onChange={(e) => setNote(e.target.value)} />
        <Button size="sm" disabled={act.busy} onClick={() => void review(true)}>Accept</Button><Button size="sm" variant="outline" disabled={act.busy || !note.trim()} onClick={() => void review(false)}>Reject</Button></div>}
      {act.error && <p role="alert" className="text-sm text-destructive">{act.error}</p>}
    </li>
  );
}

function Products({ can, version, onChange }: { can: Can; version: number; onChange: () => void }) {
  const [status, setStatus] = React.useState("in_review");
  const list = useGet<{ products: PartnerProduct[] }>(`${ADMIN}/products${status ? `?status=${status}` : ""}`, version);
  return (
    <Section title="Product review">
      <Select aria-label="Product status" className="w-48" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All</option>{Object.entries(PRODUCT_STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>
      {!list.loaded ? <p role="status" className="text-sm text-muted-foreground">Loading…</p> : !list.data?.products.length ? <p className="text-sm text-muted-foreground">No products with this status.</p> : (
        <ul className="space-y-2">{list.data.products.map((p) => (
          <li key={p.id} className="space-y-2 rounded-xl border p-3 text-sm">
            <div className="flex items-center justify-between gap-2"><span className="font-medium">{p.name}<span className="ml-2 text-xs text-muted-foreground">{categoryName(p.category)} · rev {p.revision}</span></span><Badge variant={p.status === "approved" ? "success" : "secondary"}>{PRODUCT_STATUS[p.status ?? ""] ?? p.status}</Badge></div>
            <p className="text-muted-foreground">{p.description}</p>
            <p className="text-xs text-muted-foreground">Coverage: {p.coverage?.summary || "no summary"} · {p.coverage?.items?.length ?? 0} item(s) · {p.exclusions?.length ?? 0} exclusion(s). Check that nothing promises payouts or guaranteed cover.</p>
            {p.status !== "draft" && <Decision path={`${ADMIN}/products/${p.id}/decision`} can={can} options={["approve", "reject", "suspend"]} onDone={onChange} />}
          </li>))}</ul>
      )}
    </Section>
  );
}

function Applications({ version }: { version: number }) {
  const list = useGet<{ applications: AdminApp[] }>(`${ADMIN}/applications`, version);
  const counts = (list.data?.applications ?? []).reduce<Record<string, number>>((m, a) => ({ ...m, [a.status]: (m[a.status] ?? 0) + 1 }), {});
  return (
    <Section title="Applications overview">
      <p className="text-xs text-muted-foreground">Counts and status only. Applicant identity and answers are visible to the provider alone.</p>
      {!list.data ? <p className="text-sm text-muted-foreground">{list.loaded ? "Not available." : "Loading…"}</p> : (
        <><p className="text-sm">{list.data.applications.length} total{Object.entries(counts).map(([k, v]) => ` · ${label(k)}: ${v}`).join("")}</p>
          <ul className="divide-y rounded-lg border text-sm">{list.data.applications.slice(0, 50).map((a) => <li key={a.id} className="flex justify-between gap-2 p-2"><span>{a.productName} <span className="text-xs text-muted-foreground">({label(a.kind)})</span></span><span>{label(a.status)}{a.createdAt ? ` · ${dateOf(a.createdAt)}` : ""}</span></li>)}</ul></>
      )}
    </Section>
  );
}

const PLAN_NAMES: Record<string, string> = { free: "Basic (Free)", plus: "Plus", pro: "Pro" };
function Entitlements({ can, version, onChange }: { can: Can; version: number; onChange: () => void }) {
  const ents = useGet<{ plans: (Entitlement & { plan: string })[] }>(`${ADMIN}/entitlements`, version);
  const prods = useGet<{ products: PartnerProduct[] }>(`${ADMIN}/products?status=approved`, version);
  return (
    <Section title="Plan entitlements">
      <p className="text-xs text-muted-foreground">Choose which categories and approved products each subscription plan may apply for. Coverage limits are caps you configure, not guarantees. Leave a limit empty to show &quot;Not set&quot;.</p>
      {!ents.data ? <p className="text-sm text-muted-foreground">{ents.loaded ? "Not available." : "Loading…"}</p> : (
        <div className="grid gap-3 lg:grid-cols-3">{ents.data.plans.map((e) => <PlanEditor key={`${e.plan}-${version}`} e={e} products={prods.data?.products ?? []} can={can} onSaved={onChange} />)}</div>
      )}
    </Section>
  );
}

function PlanEditor({ e, products, can, onSaved }: { e: Entitlement & { plan: string }; products: PartnerProduct[]; can: Can; onSaved: () => void }) {
  const act = useDo();
  const [enabled, setEnabled] = React.useState(!!e.enabled);
  const [cats, setCats] = React.useState<string[]>(e.eligibleCategories ?? e.categories ?? []);
  const [ids, setIds] = React.useState<string[]>(e.eligibleProductIds ?? []);
  const [addons, setAddons] = React.useState<string[]>(e.addonProductIds ?? []);
  const [limits, setLimits] = React.useState(Object.entries(e.coverageLimits ?? {}).map(([k, v]) => `${k}: ${v == null ? "" : v / 100}`).join("\n"));
  const [reqs, setReqs] = React.useState((e.applicationRequirements ?? []).join("\n"));
  const [notes, setNotes] = React.useState(e.notes ?? "");
  const toggle = (l: string[], set: (v: string[]) => void, id: string) => set(l.includes(id) ? l.filter((x) => x !== id) : [...l, id]);
  const save = async () => {
    const coverageLimits: Record<string, number | null> = {};
    for (const line of limits.split("\n")) { const [k, ...rest] = line.split(":"); if (k.trim()) coverageLimits[k.trim()] = toCents(rest.join(":")); }
    const r = await act.run(`${ADMIN}/entitlements/${e.plan}`, { enabled, eligibleCategories: cats, eligibleProductIds: ids, addonProductIds: addons, coverageLimits, applicationRequirements: reqs.split("\n").map((l) => l.trim()).filter(Boolean), notes }, "PUT");
    if (r.ok) onSaved();
  };
  return (
    <div className="space-y-3 rounded-xl border p-3 text-sm">
      <div className="flex items-center justify-between"><h4 className="font-semibold">{PLAN_NAMES[e.plan] ?? e.plan}</h4><label className="flex items-center gap-2 text-xs"><Checkbox checked={enabled} onCheckedChange={setEnabled} />Applications enabled</label></div>
      <fieldset><legend className="mb-1 text-xs font-medium text-muted-foreground">Eligible categories</legend><div className="max-h-32 space-y-1 overflow-y-auto">{Object.entries(CATEGORIES).map(([k, v]) => <label key={k} className="flex items-center gap-2 text-xs"><Checkbox checked={cats.includes(k)} onCheckedChange={() => toggle(cats, setCats, k)} />{v}</label>)}</div></fieldset>
      <fieldset><legend className="mb-1 text-xs font-medium text-muted-foreground">Specific approved products / add-ons</legend>
        {products.length === 0 ? <p className="text-xs text-muted-foreground">No approved products yet.</p> : <div className="max-h-32 space-y-1 overflow-y-auto">{products.map((p) => <div key={p.id} className="flex items-center justify-between gap-2 text-xs"><span className="truncate">{p.name}</span><span className="flex shrink-0 gap-2"><label className="flex items-center gap-1"><Checkbox checked={ids.includes(p.id)} onCheckedChange={() => toggle(ids, setIds, p.id)} />Eligible</label><label className="flex items-center gap-1"><Checkbox checked={addons.includes(p.id)} onCheckedChange={() => toggle(addons, setAddons, p.id)} />Add-on</label></span></div>)}</div>}</fieldset>
      <div><label htmlFor={`lim-${e.plan}`} className="text-xs font-medium text-muted-foreground">Coverage limits (name: amount per line)</label><Textarea id={`lim-${e.plan}`} rows={3} value={limits} onChange={(ev) => setLimits(ev.target.value)} /></div>
      <div><label htmlFor={`req-${e.plan}`} className="text-xs font-medium text-muted-foreground">Application requirements (one per line)</label><Textarea id={`req-${e.plan}`} rows={2} value={reqs} onChange={(ev) => setReqs(ev.target.value)} /></div>
      <Input aria-label="Notes" placeholder="Internal notes" value={notes} onChange={(ev) => setNotes(ev.target.value)} />
      {act.error && <p role="alert" className="text-sm text-destructive">{act.error}</p>}
      <Button size="sm" disabled={!can.manage || act.busy} onClick={() => void save()}>Save {PLAN_NAMES[e.plan] ?? e.plan}</Button>
    </div>
  );
}
