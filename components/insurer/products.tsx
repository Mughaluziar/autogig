"use client";
import * as React from "react";
import { Plus } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { INSURER, PRODUCT_STATUS, categoryName, priceLabel, useDo, useGet, type PartnerProduct } from "@/lib/insurer";
import { ProductForm } from "./product-form";
import { useMe } from "./onboarding";

export function InsurerProducts() {
  const [version, setVersion] = React.useState(0);
  const me = useMe(version);
  const list = useGet<{ products: PartnerProduct[] }>(`${INSURER}/products`, version);
  const [editing, setEditing] = React.useState<PartnerProduct | "new" | null>(null);
  const act = useDo();
  const refresh = () => setVersion((v) => v + 1);
  const canPublish = !!me.data?.canPublish;
  const step = async (id: string, action: "submit" | "publish" | "unpublish") => { const r = await act.run(`${INSURER}/products/${id}/${action}`); if (r.ok) refresh(); };
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div><h1 className="text-2xl font-bold tracking-tight">Products</h1>
          <p className="text-sm text-muted-foreground">Draft, submit for staff review, then publish approved products. Editing an approved product returns it to draft.</p></div>
        <Button disabled={!me.data?.provider} onClick={() => setEditing("new")}><Plus /> New product</Button>
      </div>
      {me.loaded && !me.data?.provider && <p role="note" className="rounded-lg border bg-muted/40 p-3 text-sm">Register your company on the Overview page before adding products.</p>}
      {me.loaded && me.data?.provider && !canPublish && <p role="note" className="rounded-lg border border-warning/40 bg-warning/10 p-3 text-sm">Your company is not verified yet. You can draft and submit products, but publishing is locked until staff approve your company.</p>}
      {act.error && <p role="alert" className="text-sm text-destructive">{act.error}</p>}
      {!list.loaded ? <p role="status" className="text-sm text-muted-foreground">Loading products…</p>
        : !list.data || list.data.products.length === 0 ? <p className="rounded-xl border border-dashed p-8 text-center text-sm text-muted-foreground">No products yet.</p> : (
          <ul className="grid gap-3 md:grid-cols-2">
            {list.data.products.map((p) => (
              <li key={p.id} className="space-y-3 rounded-2xl border bg-card p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0"><p className="truncate font-semibold">{p.name}</p><p className="text-xs text-muted-foreground">{categoryName(p.category)} · revision {p.revision}</p></div>
                  <div className="flex shrink-0 flex-col items-end gap-1">
                    <Badge variant={p.status === "approved" ? "success" : p.status === "rejected" || p.status === "suspended" ? "destructive" : "secondary"}>{PRODUCT_STATUS[p.status ?? "draft"]}</Badge>
                    {p.published && <Badge variant="outline">Published</Badge>}
                  </div>
                </div>
                <p className="text-sm text-muted-foreground">Price shown to customers: {priceLabel(p.pricing, p.currency)}</p>
                {p.reviewNote && <p className="rounded-lg bg-muted/50 p-2 text-xs">Reviewer note: {p.reviewNote}</p>}
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="outline" disabled={p.status === "in_review"} onClick={() => setEditing(p)}>Edit</Button>
                  {p.status === "draft" && <Button size="sm" disabled={act.busy} onClick={() => void step(p.id, "submit")}>Submit for review</Button>}
                  {p.status === "approved" && !p.published && <Button size="sm" disabled={!canPublish || act.busy} onClick={() => void step(p.id, "publish")}>Publish</Button>}
                  {p.published && <Button size="sm" variant="outline" disabled={act.busy} onClick={() => void step(p.id, "unpublish")}>Unpublish</Button>}
                </div>
              </li>
            ))}
          </ul>
        )}
      {editing && <ProductForm product={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); refresh(); }} />}
    </div>
  );
}
