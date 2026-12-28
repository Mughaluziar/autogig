import * as React from "react";
import Link from "next/link";
import { cn } from "@/lib/utils";

export type SummaryItem = {
  label: string; value: string; hint?: string; href?: string; tone?: "default" | "success" | "warning" | "destructive";
  /** A small pill beside the label, e.g. "Demo" on simulated figures so a screenshot of one cell can't pass for real money. */
  tag?: string;
};

/**
 * One compact financial/status summary in a single panel, replacing rows of separate oversized KPI cards.
 * The first item is the headline figure; the rest sit beside it and wrap into two columns on phones.
 * `uniform` gives every figure the same weight (no headline), for figures that must not read as one total.
 */
export function SummaryBar({ items, className, uniform = false }: { items: SummaryItem[]; className?: string; uniform?: boolean }) {
  const headline = (i: number) => !uniform && i === 0;
  return (
    <dl className={cn("grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-border sm:grid-flow-col sm:auto-cols-fr",
      uniform
        ? "[&>*:last-child:nth-child(odd)]:col-span-2 sm:[&>*:last-child:nth-child(odd)]:col-span-1"
        : "[&>*:last-child:nth-child(even)]:col-span-2 sm:[&>*:last-child:nth-child(even)]:col-span-1",
      className)} data-testid="summary-bar">
      {items.map((it, i) => {
        const body = (
          <div className={cn("h-full bg-card px-4 py-3", it.href && "hover:bg-accent/40", headline(i) && "col-span-2 sm:col-span-1")}>
            <dt className="flex items-start justify-between gap-2 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
              <span className="min-w-0">{it.label}</span>
              {it.tag && <span className="shrink-0 rounded-full bg-warning/15 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-warning">{it.tag}</span>}
            </dt>
            <dd className={cn("mt-0.5 font-semibold tabular-nums tracking-tight", headline(i) ? "text-2xl" : "text-lg",
              it.tone === "success" && "text-success", it.tone === "warning" && "text-warning", it.tone === "destructive" && "text-destructive")}>{it.value}</dd>
            {it.hint && <p className="mt-0.5 truncate text-xs text-muted-foreground" title={it.hint}>{it.hint}</p>}
          </div>
        );
        return it.href
          ? <Link key={it.label} href={it.href} className={cn("block", headline(i) && "col-span-2 sm:col-span-1")}>{body}</Link>
          : <div key={it.label} className={cn(headline(i) && "col-span-2 sm:col-span-1")}>{body}</div>;
      })}
    </dl>
  );
}
