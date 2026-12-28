"use client";
import * as React from "react";
import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { CATEGORIES, INSURER, PRICING_MODELS, toCents, useDo, type CoverageItem, type PartnerProduct, type RequiredField } from "@/lib/insurer";

const FIELD_TYPES = ["text", "number", "date", "yes_no", "choice"] as const;

/** Create or edit a product. Everything entered here (coverage, limits, price) is the provider's own and is reviewed by staff. */
export function ProductForm({ product, onClose, onSaved }: { product: PartnerProduct | null; onClose: () => void; onSaved: () => void }) {
  const act = useDo();
  const [f, setF] = React.useState({
    name: product?.name ?? "", category: product?.category ?? "accident", description: product?.description ?? "", currency: product?.currency ?? "USD",
    summary: product?.coverage?.summary ?? "", minAge: String(product?.eligibility?.minAge ?? ""), maxAge: String(product?.eligibility?.maxAge ?? ""),
    countries: (product?.eligibility?.countries ?? []).join(", "), roles: product?.eligibility?.roles ?? [] as string[], eligText: product?.eligibility?.text ?? "",
    exclusions: (product?.exclusions ?? []).join("\n"), model: product?.pricing?.model ?? "quote_based",
    amount: product?.pricing?.amountCents != null ? String(product.pricing.amountCents / 100) : "", period: product?.pricing?.period ?? "", note: product?.pricing?.note ?? "",
  });
  const [items, setItems] = React.useState<CoverageItem[]>(product?.coverage?.items?.length ? product.coverage.items : [{ label: "", detail: "", limit: "" }]);
  const [fields, setFields] = React.useState<RequiredField[]>(product?.requiredFields ?? []);
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((s) => ({ ...s, [k]: v }));
  const text = (k: "name" | "currency" | "minAge" | "maxAge" | "countries" | "amount", name: string, extra: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <div className="space-y-1.5"><label htmlFor={`pf-${k}`} className="text-sm font-medium">{name}</label>
      <Input id={`pf-${k}`} value={f[k]} onChange={(e) => set(k, e.target.value)} {...extra} /></div>
  );
  const amountBad = f.amount.trim() !== "" && toCents(f.amount) === null;
  const valid = f.name.trim() && f.description.trim() && !amountBad && fields.every((x) => /^[a-z][a-z0-9_]{1,39}$/.test(x.key) && x.label.trim());
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const body = {
      name: f.name.trim(), category: f.category, description: f.description.trim(), currency: f.currency.toUpperCase(),
      coverage: { summary: f.summary, items: items.filter((i) => i.label.trim()) },
      eligibility: { minAge: f.minAge ? Number(f.minAge) : null, maxAge: f.maxAge ? Number(f.maxAge) : null,
        countries: f.countries.split(",").map((c) => c.trim()).filter(Boolean), roles: f.roles, text: f.eligText },
      exclusions: f.exclusions.split("\n").map((l) => l.trim()).filter(Boolean),
      pricing: { model: f.model, amountCents: f.amount.trim() ? toCents(f.amount) : null, period: f.period || null, note: f.note },
      requiredFields: fields.map((x) => ({ ...x, choices: x.type === "choice" ? x.choices ?? [] : [] })),
    };
    const r = product ? await act.run(`${INSURER}/products/${product.id}`, body, "PATCH") : await act.run(`${INSURER}/products`, body);
    if (r.ok) onSaved();
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogHeader><DialogTitle>{product ? "Edit product" : "New product"}</DialogTitle>
        <DialogDescription>Describe only what your company actually offers. Staff review every product before it can be published. Prices and limits are yours and are shown to customers as entered.</DialogDescription></DialogHeader>
      <form onSubmit={(e) => void save(e)} className="max-h-[70vh] space-y-4 overflow-y-auto px-1 pb-1">
        <div className="grid gap-3 sm:grid-cols-2">
          {text("name", "Product name", { maxLength: 120 })}
          <div className="space-y-1.5"><label htmlFor="pf-cat" className="text-sm font-medium">Category</label>
            <Select id="pf-cat" value={f.category} onChange={(e) => set("category", e.target.value)}>{Object.entries(CATEGORIES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></div>
        </div>
        <div className="space-y-1.5"><label htmlFor="pf-desc" className="text-sm font-medium">Description</label><Textarea id="pf-desc" rows={3} maxLength={2000} value={f.description} onChange={(e) => set("description", e.target.value)} /></div>
        <fieldset className="space-y-2"><legend className="text-sm font-semibold">Coverage</legend>
          <Textarea aria-label="Coverage summary" rows={2} placeholder="Coverage summary" value={f.summary} onChange={(e) => set("summary", e.target.value)} />
          {items.map((it, i) => (
            <div key={i} className="grid gap-2 sm:grid-cols-2">
              <Input aria-label={`Coverage item ${i + 1} label`} placeholder="Item" value={it.label} onChange={(e) => setItems((l) => l.map((x, j) => j === i ? { ...x, label: e.target.value } : x))} />
              <Input aria-label={`Coverage item ${i + 1} detail`} placeholder="Detail" value={it.detail ?? ""} onChange={(e) => setItems((l) => l.map((x, j) => j === i ? { ...x, detail: e.target.value } : x))} />
              <Input aria-label={`Coverage item ${i + 1} limit`} placeholder="Limit (as text)" value={it.limit ?? ""} onChange={(e) => setItems((l) => l.map((x, j) => j === i ? { ...x, limit: e.target.value } : x))} />
              <Button type="button" variant="ghost" size="icon" aria-label="Remove coverage item" onClick={() => setItems((l) => l.filter((_, j) => j !== i))}><Trash2 /></Button>
            </div>
          ))}
          <Button type="button" size="sm" variant="outline" onClick={() => setItems((l) => [...l, { label: "", detail: "", limit: "" }])}><Plus /> Add coverage item</Button>
        </fieldset>
        <fieldset className="space-y-2"><legend className="text-sm font-semibold">Eligibility</legend>
          <div className="grid gap-3 sm:grid-cols-3">{text("minAge", "Minimum age", { type: "number", min: 0, max: 120 })}{text("maxAge", "Maximum age", { type: "number", min: 0, max: 120 })}{text("countries", "Countries (codes)", { placeholder: "US, GB" })}</div>
          <div className="flex gap-4 text-sm">{(["admin", "freelancer"] as const).map((r) => (
            <label key={r} className="flex items-center gap-2"><Checkbox checked={f.roles.includes(r)} onCheckedChange={(v) => set("roles", v ? [...f.roles, r] : f.roles.filter((x) => x !== r))} />{r === "admin" ? "Agencies" : "Freelancers"}</label>))}</div>
          <Textarea aria-label="Eligibility text" rows={2} placeholder="Other eligibility conditions" value={f.eligText} onChange={(e) => set("eligText", e.target.value)} />
        </fieldset>
        <div className="space-y-1.5"><label htmlFor="pf-excl" className="text-sm font-semibold">Exclusions (one per line)</label><Textarea id="pf-excl" rows={3} value={f.exclusions} onChange={(e) => set("exclusions", e.target.value)} /></div>
        <fieldset className="space-y-2"><legend className="text-sm font-semibold">Pricing (set by you)</legend>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5"><label htmlFor="pf-model" className="text-sm font-medium">Model</label><Select id="pf-model" value={f.model} onChange={(e) => set("model", e.target.value)}>{Object.entries(PRICING_MODELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></div>
            {text("amount", "Amount (optional)", { inputMode: "decimal", "aria-invalid": amountBad || undefined })}
            <div className="space-y-1.5"><label htmlFor="pf-period" className="text-sm font-medium">Period</label><Select id="pf-period" value={f.period} onChange={(e) => set("period", e.target.value)}><option value="">None</option><option value="month">Month</option><option value="year">Year</option><option value="one_time">One time</option></Select></div>
            {text("currency", "Currency", { maxLength: 3 })}
          </div>
          <Input aria-label="Pricing note" placeholder="Pricing note, e.g. final price depends on underwriting" value={f.note} onChange={(e) => set("note", e.target.value)} />
        </fieldset>
        <fieldset className="space-y-2"><legend className="text-sm font-semibold">Application questions</legend>
          {fields.map((x, i) => (
            <div key={i} className="grid gap-2 sm:grid-cols-2">
              <Input aria-label={`Question ${i + 1} key`} placeholder="key_name" value={x.key} onChange={(e) => setFields((l) => l.map((y, j) => j === i ? { ...y, key: e.target.value } : y))} />
              <Input aria-label={`Question ${i + 1} label`} placeholder="Question" value={x.label} onChange={(e) => setFields((l) => l.map((y, j) => j === i ? { ...y, label: e.target.value } : y))} />
              <Select aria-label={`Question ${i + 1} type`} value={x.type} onChange={(e) => setFields((l) => l.map((y, j) => j === i ? { ...y, type: e.target.value as RequiredField["type"] } : y))}>{FIELD_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}</Select>
              <label className="flex items-center gap-1.5 text-xs"><Checkbox checked={x.required} onCheckedChange={(v) => setFields((l) => l.map((y, j) => j === i ? { ...y, required: v } : y))} />Required</label>
              <Button type="button" variant="ghost" size="icon" aria-label="Remove question" onClick={() => setFields((l) => l.filter((_, j) => j !== i))}><Trash2 /></Button>
              {x.type === "choice" && <Input className="sm:col-span-2" aria-label={`Question ${i + 1} choices`} placeholder="Choices, comma separated" value={(x.choices ?? []).join(", ")} onChange={(e) => setFields((l) => l.map((y, j) => j === i ? { ...y, choices: e.target.value.split(",").map((c) => c.trim()).filter(Boolean) } : y))} />}
            </div>
          ))}
          <Button type="button" size="sm" variant="outline" onClick={() => setFields((l) => [...l, { key: "", label: "", type: "text", required: true }])}><Plus /> Add question</Button>
        </fieldset>
        {act.error && <p role="alert" className="text-sm text-destructive">{act.error}</p>}
        <div className="flex gap-2"><Button type="submit" disabled={!valid || act.busy}>{product ? "Save changes" : "Create draft"}</Button><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button></div>
      </form>
    </Dialog>
  );
}
