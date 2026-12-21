"use client";
import { INSURER, useGet } from "@/lib/insurer";

type Row = { productId: string; name: string; views: number; applications: number; interests: number; byStatus?: Record<string, number>; claims: number };
export function InsurerAnalytics() {
  const res = useGet<{ products: Row[]; totals: Record<string, number> }>(`${INSURER}/analytics`);
  if (!res.loaded) return <p role="status" className="text-sm text-muted-foreground">Loading…</p>;
  if (!res.data) return <p role="alert" className="text-sm">Analytics could not be loaded (they are available to verified partners).</p>;
  const t = res.data.totals ?? {};
  const tiles = [["Views", t.views], ["Applications", t.applications], ["Expressions of interest", t.interests], ["Claims", t.claims]];
  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-bold tracking-tight">Analytics</h1>
      <p className="text-sm text-muted-foreground">Real counts from AutoGig: one view per customer per day. No conversion estimates or revenue are shown because none are collected here.</p>
      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">{tiles.map(([k, v]) => <div key={k as string} className="rounded-2xl border bg-card p-4"><dt className="text-xs text-muted-foreground">{k}</dt><dd className="mt-1 text-2xl font-bold tabular-nums">{v ?? 0}</dd></div>)}</dl>
      <div className="overflow-x-auto rounded-2xl border bg-card">
        <table className="w-full text-sm"><thead className="text-left text-xs text-muted-foreground"><tr><th className="p-3">Product</th><th className="p-3">Views</th><th className="p-3">Applications</th><th className="p-3">Interest</th><th className="p-3">Claims</th></tr></thead>
          <tbody>{res.data.products.map((r) => <tr key={r.productId} className="border-t"><td className="p-3 font-medium">{r.name}</td><td className="p-3 tabular-nums">{r.views}</td><td className="p-3 tabular-nums">{r.applications}</td><td className="p-3 tabular-nums">{r.interests}</td><td className="p-3 tabular-nums">{r.claims}</td></tr>)}
            {res.data.products.length === 0 && <tr><td className="p-4 text-muted-foreground" colSpan={5}>No products yet.</td></tr>}</tbody></table>
      </div>
    </div>
  );
}
