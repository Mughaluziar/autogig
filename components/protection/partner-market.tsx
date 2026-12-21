"use client";
import * as React from "react";
import { BadgeCheck, Building2, Check, Info, LifeBuoy, ShieldCheck, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { PARTNER, PARTNER_NOTICE, categoryName, priceLabel, useDo, useGet, type PartnerProduct } from "@/lib/insurer";
import { MyApplications } from "./partner-apps";

const NOT_SET = "Set by the provider";

/** Premium partner marketplace: published products of verified insurers. Every figure shown is the provider's own entry. */
export function PartnerMarketplace() {
  const [version, setVersion] = React.useState(0);
  const res = useGet<{ products: PartnerProduct[] }>(`${PARTNER}/products`, version);
  const [cat, setCat] = React.useState("");
  const [compare, setCompare] = React.useState<string[]>([]);
  const [detail, setDetail] = React.useState<PartnerProduct | null>(null);
  const [applying, setApplying] = React.useState<PartnerProduct | null>(null);
  if (!res.loaded) return <p role="status" className="py-6 text-center text-sm text-muted-foreground">Loading insurance partners…</p>;
  if (!res.data) return null; // 404/403: partner marketplace not available for this session
  const all = res.data.products;
  const cats = [...new Set(all.map((p) => p.category))];
  const shown = all.filter((p) => !cat || p.category === cat);
  const compared = compare.map((id) => all.find((p) => p.id === id)).filter((p): p is PartnerProduct => !!p);
  return (
    <div className="space-y-6" data-testid="partner-marketplace">
      <section className="relative overflow-hidden rounded-3xl border bg-gradient-to-br from-violet-600/10 via-background to-emerald-500/10 p-5 sm:p-7">
        <div aria-hidden className="pointer-events-none absolute -right-16 -top-16 size-64 rounded-full bg-violet-500/15 blur-3xl" />
        <div className="relative flex flex-col gap-4 sm:flex-row sm:items-center">
          <span className="flex size-14 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-violet-600 to-emerald-500 text-white shadow-lg"><ShieldCheck className="size-7" /></span>
          <div className="min-w-0">
            <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Protection from licensed partners</p>
            <h2 className="text-xl font-bold tracking-tight sm:text-2xl">Compare, ask and apply with verified insurers</h2>
            <p className="mt-1 text-sm text-muted-foreground">Each provider below was verified by AutoGig staff. Terms, limits and prices are the provider&apos;s own and the provider decides on your application. AutoGig is not an insurer and collects no premium.</p>
          </div>
        </div>
        <p role="note" className="relative mt-4 flex items-start gap-2 rounded-xl border border-warning/40 bg-warning/10 px-3 py-2 text-sm"><Info className="mt-0.5 size-4 shrink-0 text-warning" />{PARTNER_NOTICE}</p>
      </section>

      {all.length === 0 ? (
        <p className="rounded-2xl border border-dashed p-8 text-center text-sm text-muted-foreground">No insurance partner has published a product yet. Nothing can be applied for right now; check back soon.</p>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <Select aria-label="Category" className="w-56" value={cat} onChange={(e) => setCat(e.target.value)}>
              <option value="">All categories</option>{cats.map((c) => <option key={c} value={c}>{categoryName(c)}</option>)}
            </Select>
            <span className="text-xs text-muted-foreground">{compared.length < 2 ? "Tick two or three products to compare coverage side by side." : `${compared.length} selected`}</span>
          </div>
          {compared.length >= 2 && <CompareTable products={compared} onClear={() => setCompare([])} />}
          <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {shown.map((p) => <ProductCard key={p.id} p={p} picked={compare.includes(p.id)} onPick={(v) => setCompare((l) => v ? [...l, p.id].slice(-3) : l.filter((x) => x !== p.id))} onOpen={() => setDetail(p)} onApply={() => setApplying(p)} />)}
          </ul>
        </>
      )}
      <MyApplications version={version} />
      <Support />
      {detail && <DetailDialog p={detail} onClose={() => setDetail(null)} onApply={() => { setApplying(detail); setDetail(null); }} />}
      {applying && <ApplyDialog p={applying} onClose={() => setApplying(null)} onDone={() => { setApplying(null); setVersion((v) => v + 1); }} />}
    </div>
  );
}

function ProductCard({ p, picked, onPick, onOpen, onApply }: { p: PartnerProduct; picked: boolean; onPick: (v: boolean) => void; onOpen: () => void; onApply: () => void }) {
  const chk = p.eligibilityCheck;
  return (
    <li className="flex flex-col rounded-2xl border bg-card p-4 shadow-sm transition-shadow hover:shadow-md">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0"><Badge variant="secondary">{categoryName(p.category)}</Badge><h3 className="mt-2 font-semibold leading-tight">{p.name}</h3></div>
        <label className="flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground"><Checkbox checked={picked} onCheckedChange={onPick} />Compare</label>
      </div>
      <p className="mt-2 flex items-center gap-1.5 text-xs text-muted-foreground"><Building2 className="size-3.5" />{p.provider?.name}{p.provider?.verified && <span className="inline-flex items-center gap-0.5 text-emerald-600"><BadgeCheck className="size-3.5" />Verified</span>}</p>
      <p className="mt-2 line-clamp-3 text-sm text-muted-foreground">{p.coverage?.summary || p.description}</p>
      <p className="mt-3 text-sm"><span className="text-muted-foreground">Price: </span><span className="font-medium">{priceLabel(p.pricing, p.currency)}</span></p>
      {chk && (
        <p className={cn("mt-2 text-xs", chk.eligibleToApply ? "text-emerald-600" : "text-muted-foreground")}>
          {chk.eligibleToApply ? "Your plan lets you apply." : chk.canExpressInterest ? "Your plan doesn't include applications yet. You can express interest." : (chk.reasons[0] ?? "Not available on your plan.")}
        </p>
      )}
      <div className="mt-auto flex gap-2 pt-4">
        <Button size="sm" variant="outline" onClick={onOpen}>Details</Button>
        <Button size="sm" disabled={!chk?.eligibleToApply && !chk?.canExpressInterest} onClick={onApply}>{chk?.eligibleToApply ? "Apply" : "Express interest"}</Button>
      </div>
    </li>
  );
}

function CompareTable({ products, onClear }: { products: PartnerProduct[]; onClear: () => void }) {
  const row = (name: string, f: (p: PartnerProduct) => React.ReactNode) => (
    <tr className="border-t align-top"><th scope="row" className="w-32 bg-muted/30 p-3 text-left text-xs font-medium text-muted-foreground">{name}</th>{products.map((p) => <td key={p.id} className="p-3 text-sm">{f(p)}</td>)}</tr>
  );
  return (
    <div className="overflow-x-auto rounded-2xl border bg-card" aria-label="Plan comparison">
      <div className="flex items-center justify-between p-3"><h3 className="font-semibold">Plan comparison</h3><Button size="sm" variant="ghost" onClick={onClear}><X /> Clear</Button></div>
      <table className="w-full min-w-[34rem]"><thead><tr><th className="w-32" />{products.map((p) => <th key={p.id} className="p-3 text-left text-sm font-semibold">{p.name}<span className="block text-xs font-normal text-muted-foreground">{p.provider?.name}</span></th>)}</tr></thead>
        <tbody>
          {row("Price", (p) => priceLabel(p.pricing, p.currency))}
          {row("Coverage", (p) => <ul className="space-y-1">{(p.coverage?.items ?? []).map((i) => <li key={i.label}>{i.label}{i.limit ? <span className="text-muted-foreground"> · {i.limit}</span> : null}</li>)}{!p.coverage?.items?.length && NOT_SET}</ul>)}
          {row("Exclusions", (p) => p.exclusions?.length ? <ul className="list-disc space-y-1 pl-4">{p.exclusions.map((e) => <li key={e}>{e}</li>)}</ul> : "None listed")}
          {row("Eligibility", (p) => <Eligibility p={p} />)}
          {row("For you", (p) => p.eligibilityCheck?.eligibleToApply ? "Can apply" : p.eligibilityCheck?.canExpressInterest ? "Interest only" : "Not available")}
        </tbody></table>
    </div>
  );
}

function Eligibility({ p }: { p: PartnerProduct }) {
  const e = p.eligibility ?? {};
  const parts = [e.minAge != null || e.maxAge != null ? `Age ${e.minAge ?? "any"} to ${e.maxAge ?? "any"}` : "", e.countries?.length ? `Countries: ${e.countries.join(", ")}` : "", e.roles?.length ? `For: ${e.roles.map((r) => r === "admin" ? "agencies" : "freelancers").join(" and ")}` : "", e.text ?? ""].filter(Boolean);
  return <>{parts.length ? <ul className="space-y-1">{parts.map((x) => <li key={x}>{x}</li>)}</ul> : "No conditions listed"}</>;
}

function DetailDialog({ p: listed, onClose, onApply }: { p: PartnerProduct; onClose: () => void; onApply: () => void }) {
  // Opening the detail loads the product from the API, which is also what records one view per customer per day.
  const fetched = useGet<PartnerProduct>(`${PARTNER}/products/${listed.id}`);
  const p = fetched.data ?? listed;
  const chk = p.eligibilityCheck;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogHeader><DialogTitle>{p.name}</DialogTitle><DialogDescription>{categoryName(p.category)} · {p.provider?.name}</DialogDescription></DialogHeader>
      <div className="max-h-[65vh] space-y-4 overflow-y-auto text-sm">
        <p>{p.description}</p>
        <section><h4 className="font-semibold">Coverage details</h4><p className="text-muted-foreground">{p.coverage?.summary}</p>
          <ul className="mt-1 divide-y rounded-lg border">{(p.coverage?.items ?? []).map((i) => <li key={i.label} className="flex justify-between gap-3 p-2"><span>{i.label}{i.detail && <span className="block text-xs text-muted-foreground">{i.detail}</span>}</span><span className="shrink-0 font-medium">{i.limit || NOT_SET}</span></li>)}</ul></section>
        <section><h4 className="font-semibold">Exclusions</h4>{p.exclusions?.length ? <ul className="list-disc pl-5 text-muted-foreground">{p.exclusions.map((e) => <li key={e}>{e}</li>)}</ul> : <p className="text-muted-foreground">None listed by the provider.</p>}</section>
        <section><h4 className="font-semibold">Eligibility</h4><Eligibility p={p} />
          {chk?.requirements?.length ? <ul className="mt-2 space-y-1">{chk.requirements.map((r) => <li key={r} className="flex gap-2"><Check className="mt-0.5 size-4 shrink-0 text-emerald-500" />{r}</li>)}</ul> : null}
          {chk?.reasons?.length ? <p className="mt-2 text-xs text-muted-foreground">{chk.reasons.join(" ")}</p> : null}</section>
        <section><h4 className="font-semibold">Price</h4><p>{priceLabel(p.pricing, p.currency)}</p>{p.pricing?.note && <p className="text-xs text-muted-foreground">{p.pricing.note}</p>}</section>
        <section><h4 className="font-semibold">Provider</h4><p>{p.provider?.name}{p.provider?.country ? `, ${p.provider.country}` : ""}</p>
          {p.provider?.description && <p className="text-muted-foreground">{p.provider.description}</p>}
          <p className="text-xs text-muted-foreground">Licensed by {p.provider?.licenseAuthority || "the licensing authority"}{p.provider?.licenseNumber ? `, licence ${p.provider.licenseNumber}` : ""}. Verified by AutoGig staff against the documents supplied.</p></section>
        <p className="rounded-lg bg-muted/50 p-2 text-xs">{PARTNER_NOTICE}</p>
      </div>
      <div className="mt-4 flex gap-2"><Button disabled={!chk?.eligibleToApply && !chk?.canExpressInterest} onClick={onApply}>{chk?.eligibleToApply ? "Apply" : "Express interest"}</Button><Button variant="ghost" onClick={onClose}>Close</Button></div>
    </Dialog>
  );
}

function ApplyDialog({ p, onClose, onDone }: { p: PartnerProduct; onClose: () => void; onDone: () => void }) {
  const canApply = !!p.eligibilityCheck?.eligibleToApply;
  const [kind, setKind] = React.useState<"application" | "interest">(canApply ? "application" : "interest");
  const [answers, setAnswers] = React.useState<Record<string, string | boolean>>({});
  const [consent, setConsent] = React.useState(false);
  const [sent, setSent] = React.useState(false);
  const act = useDo();
  const fields = kind === "application" ? p.requiredFields ?? [] : [];
  const missing = fields.some((f) => f.required && (answers[f.key] === undefined || answers[f.key] === ""));
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean: Record<string, unknown> = {};
    for (const f of fields) { const v = answers[f.key]; if (v !== undefined && v !== "") clean[f.key] = f.type === "number" ? Number(v) : v; }
    const r = await act.run(`${PARTNER}/applications`, { productId: p.id, kind, answers: kind === "application" ? clean : {}, consentShare: true });
    if (r.ok) setSent(true);
  };
  return (
    <Dialog open onOpenChange={(o) => !o && (sent ? onDone() : onClose())}>
      <DialogHeader><DialogTitle>{sent ? "Sent to the provider" : kind === "application" ? `Apply: ${p.name}` : `Express interest: ${p.name}`}</DialogTitle>
        <DialogDescription>{sent ? "Track it under My applications. The provider decides; nothing is active until a licensed insurer issues a policy." : `Goes to ${p.provider?.name}. This is not a purchase and no payment is taken.`}</DialogDescription></DialogHeader>
      {sent ? <Button onClick={onDone}>Done</Button> : (
        <form onSubmit={(e) => void submit(e)} className="max-h-[65vh] space-y-3 overflow-y-auto px-0.5">
          {canApply && <div className="flex gap-2" role="radiogroup" aria-label="Type">{(["application", "interest"] as const).map((k) => <Button key={k} type="button" size="sm" variant={kind === k ? "default" : "outline"} aria-pressed={kind === k} onClick={() => setKind(k)}>{k === "application" ? "Full application" : "Interest only"}</Button>)}</div>}
          {!canApply && <p className="text-sm text-muted-foreground">{p.eligibilityCheck?.reasons?.join(" ") || "Your plan doesn't include applications; you can tell the provider you are interested."}</p>}
          {fields.map((f) => (
            <div key={f.key} className="space-y-1.5"><label htmlFor={`af-${f.key}`} className="text-sm font-medium">{f.label}{f.required ? " *" : ""}</label>
              {f.type === "yes_no" ? <Select id={`af-${f.key}`} value={answers[f.key] === undefined ? "" : String(answers[f.key])} onChange={(e) => setAnswers((a) => ({ ...a, [f.key]: e.target.value === "" ? "" : e.target.value === "true" }))}><option value="">Select</option><option value="true">Yes</option><option value="false">No</option></Select>
                : f.type === "choice" ? <Select id={`af-${f.key}`} value={String(answers[f.key] ?? "")} onChange={(e) => setAnswers((a) => ({ ...a, [f.key]: e.target.value }))}><option value="">Select</option>{(f.choices ?? []).map((c) => <option key={c}>{c}</option>)}</Select>
                  : <Input id={`af-${f.key}`} type={f.type === "number" ? "number" : f.type === "date" ? "date" : "text"} value={String(answers[f.key] ?? "")} onChange={(e) => setAnswers((a) => ({ ...a, [f.key]: e.target.value }))} />}</div>
          ))}
          <label className="flex items-start gap-2 text-sm"><Checkbox checked={consent} onCheckedChange={setConsent} className="mt-0.5" />
            <span>I agree to share {kind === "application" ? "these answers and " : ""}my name and account type with {p.provider?.name} so it can respond. I can withdraw at any time.</span></label>
          {act.error && <p role="alert" className="text-sm text-destructive">{act.error}</p>}
          <div className="flex gap-2"><Button type="submit" disabled={!consent || missing || act.busy}>{kind === "application" ? "Send application" : "Send interest"}</Button><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button></div>
        </form>
      )}
    </Dialog>
  );
}

function Support() {
  return (
    <section aria-label="Support" className="flex items-start gap-3 rounded-2xl border bg-card p-4 text-sm">
      <LifeBuoy className="mt-0.5 size-5 shrink-0 text-emerald-500" />
      <div><h2 className="font-semibold">Support and assistance</h2>
        <p className="text-muted-foreground">Message the provider from My applications for questions about a product or application. For help with AutoGig itself, use the Contact page. For a claim on an existing plan, use the claims section of this page. In an emergency contact your local emergency services, not AutoGig.</p></div>
    </section>
  );
}
