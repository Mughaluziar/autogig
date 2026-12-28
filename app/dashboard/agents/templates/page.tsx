"use client";
import * as React from "react";
import Link from "@/components/shared/workspace-link";
import { Check, Rocket } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { KIND_META, SCHEDULE_LABEL, TEMPLATES, type AgentKind } from "@/lib/fleet";
import { useFleet } from "@/components/agents/fleet-provider";
import { AgentAvatar, KindTag } from "@/components/agents/agent-bits";
import { useFleetRoutes } from "@/components/agents/fleet-routes";
import { SectionHero } from "@/components/shared/section-hero";

const FILTERS: ("all" | AgentKind)[] = ["all", "scout", "writer", "applier", "closer", "keeper"];

export default function TemplatesPage() {
  const { fleet } = useFleet();
  const routes = useFleetRoutes();
  const [filter, setFilter] = React.useState<(typeof FILTERS)[number]>("all");
  const used = new Set(fleet.agents.map((a) => a.templateId).filter(Boolean));
  const list = TEMPLATES.filter((t) => filter === "all" || t.kind === filter);
  return (
    <>
      <SectionHero
        className="mb-5"
        eyebrow="Agent Fleet"
        title="Templates"
        description="Ready-made agents you can deploy in a click and tune afterwards. Each one runs on the same real features as the rest of your fleet."
      />
      <div className="mb-4 flex gap-1.5 overflow-x-auto pb-1">
        {FILTERS.map((f) => (
          <button key={f} type="button" onClick={() => setFilter(f)}
            className={cn("shrink-0 rounded-full px-3 py-1.5 text-sm", filter === f ? "bg-primary/15 text-primary ring-1 ring-primary/30" : "text-muted-foreground hover:bg-accent hover:text-foreground")}>
            {f === "all" ? "All" : KIND_META[f].label}
          </button>
        ))}
      </div>
      <ul className="divide-y overflow-hidden rounded-xl border bg-card" aria-label="Agent templates">
        {list.map((t) => (
          <li key={t.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-start sm:gap-4">
            <AgentAvatar kind={t.kind} health="running" />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="font-semibold">{t.name}</h2>
                <KindTag kind={t.kind} />
                {used.has(t.id) && <span className="inline-flex items-center gap-1 rounded-full bg-success/15 px-2 py-0.5 text-[11px] text-success"><Check className="size-3" /> In your fleet</span>}
              </div>
              <p className="mt-1 text-sm text-muted-foreground">{t.blurb}</p>
              <p className="mt-1.5 text-xs text-muted-foreground">{KIND_META[t.kind].does.join(" · ")}</p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {t.tags.map((tag) => <span key={tag} className="rounded-full bg-muted px-2 py-0.5 text-[11px] text-muted-foreground">{tag}</span>)}
                <span className="rounded-full bg-muted px-2 py-0.5 text-[11px] text-muted-foreground">{SCHEDULE_LABEL[t.defaults.schedule ?? "1h"]}</span>
                {t.defaults.minBudget ? <span className="rounded-full bg-muted px-2 py-0.5 text-[11px] text-muted-foreground">${t.defaults.minBudget}+ only</span> : null}
              </div>
            </div>
            <Button variant="gradient" size="sm" className="w-full shrink-0 sm:w-auto" asChild>
              <Link href={`${routes.create}?template=${t.id}`}><Rocket /> Use template</Link>
            </Button>
          </li>
        ))}
      </ul>
    </>
  );
}
