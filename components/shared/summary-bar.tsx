import * as React from "react";
import Link from "next/link";
import { cn } from "@/lib/utils";

export type SummaryItem = { label: string; value: string; hint?: string; href?: string; tone?: "default" | "success" | "warning" };

/**
 * One compact financial/status summary in a single panel, replacing rows of separate oversized KPI cards.
 * The first item is the headline figure; the rest sit beside it and wrap into two columns on phones.
 */
export function SummaryBar({ items, className }: { items: SummaryItem[]; className?: string }) {
  return (
    <dl className={cn("grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-border sm:grid-flow-col sm:auto-cols-fr [&>*:last-child:nth-child(even)]:col-span-2 sm:[&>*:last-child:nth-child(even)]:col-span-1", className)} data-testid="summary-bar">
      {items.map((it, i) => {
        const body = (
          <div className={cn("h-full bg-card px-4 py-3", it.href && "hover:bg-accent/40", i === 0 && "col-span-2 sm:col-span-1")}>
            <dt className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">{it.label}</dt>
            <dd className={cn("mt-0.5 font-semibold tabular-nums tracking-tight", i === 0 ? "text-2xl" : "text-lg",
              it.tone === "success" && "text-success", it.tone === "warning" && "text-warning")}>{it.value}</dd>
            {it.hint && <p className="mt-0.5 truncate text-xs text-muted-foreground">{it.hint}</p>}
          </div>
        );
        return it.href ? <Link key={it.label} href={it.href} className={cn("block", i === 0 && "col-span-2 sm:col-span-1")}>{body}</Link> : <div key={it.label} className={cn(i === 0 && "col-span-2 sm:col-span-1")}>{body}</div>;
      })}
    </dl>
  );
}
