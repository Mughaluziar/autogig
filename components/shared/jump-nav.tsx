"use client";
import * as React from "react";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

export type JumpItem = { id: string; label: string; icon: LucideIcon; tone?: "danger"; badge?: string };

/**
 * In-page navigation for long settings pages: a sticky list beside the sections on desktop and a sticky, sideways
 * scrolling chip bar above them on phones. The section in view is highlighted; choosing one scrolls to it.
 */
export function JumpNav({ items, label }: { items: JumpItem[]; label: string }) {
  const [active, setActive] = React.useState(items[0]?.id ?? "");
  const bar = React.useRef<HTMLDivElement>(null);
  const ids = items.map((i) => i.id).join(",");

  React.useEffect(() => {
    const els = ids.split(",").map((id) => document.getElementById(id)).filter((el): el is HTMLElement => !!el);
    if (!els.length || typeof IntersectionObserver === "undefined") return;
    const seen = new Map<string, number>();
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) seen.set(e.target.id, e.isIntersecting ? e.intersectionRatio : 0);
      const best = els.find((el) => (seen.get(el.id) ?? 0) > 0);
      if (best) setActive(best.id);
    }, { rootMargin: "-80px 0px -55% 0px", threshold: [0, 0.01, 0.25] });
    els.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, [ids]);

  // Keep the active chip visible in the phone bar.
  React.useEffect(() => {
    bar.current?.querySelector<HTMLElement>(`[data-jump="${active}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [active]);

  const go = (id: string) => {
    setActive(id);
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  return (
    <>
      {/* Phones and tablets */}
      <div ref={bar} className="sticky top-0 z-20 -mx-3 border-b bg-background/85 px-3 py-2 backdrop-blur-xl sm:-mx-4 sm:px-4 md:-mx-5 md:px-5 lg:hidden">
        <nav aria-label={label} className="flex gap-1.5 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
          {items.map((it) => (
            <button key={it.id} type="button" data-jump={it.id} onClick={() => go(it.id)} aria-current={active === it.id ? "true" : undefined}
              className={cn("inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full border px-3 text-sm font-medium transition-colors",
                active === it.id ? "border-primary/50 bg-primary/10 text-primary" : "border-border bg-card/70 text-muted-foreground",
                it.tone === "danger" && active !== it.id && "text-destructive/80")}>
              <it.icon className="size-4" aria-hidden />{it.label}
            </button>
          ))}
        </nav>
      </div>
      {/* Desktop */}
      <nav aria-label={label} className="hidden lg:sticky lg:top-0 lg:block lg:self-start">
        <ul className="panel space-y-0.5 p-2">
          {items.map((it) => (
            <li key={it.id}>
              <button type="button" onClick={() => go(it.id)} aria-current={active === it.id ? "true" : undefined}
                className={cn("flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-left text-sm font-medium transition-colors",
                  active === it.id ? "bg-primary/10 text-primary" : "text-muted-foreground hover:bg-accent hover:text-foreground",
                  it.tone === "danger" && active !== it.id && "text-destructive/80 hover:text-destructive")}>
                <it.icon className="size-4 shrink-0" aria-hidden />
                <span className="flex-1 truncate">{it.label}</span>
                {it.badge && <span className="rounded-full bg-muted px-1.5 text-[10px] font-semibold text-muted-foreground">{it.badge}</span>}
              </button>
            </li>
          ))}
        </ul>
      </nav>
    </>
  );
}
