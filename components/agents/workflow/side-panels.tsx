"use client";
import * as React from "react";
import { Button } from "@/components/ui/button";
import { formatRelative } from "@/lib/utils";
import type { FleetRun } from "@/lib/fleet";
import { RunStatus } from "../agent-bits";
import type { Workflow } from "./use-workflow";

export function HistoryPanel({ wf, runs, onReplay, notify }: { wf: Workflow; runs: FleetRun[]; onReplay: (r: FleetRun) => void; notify: (m: string) => void }) {
  const [tab, setTab] = React.useState<"runs" | "versions" | "templates">("runs");
  const tabs = ["runs", "versions", "templates"] as const;
  const act = async (p: Promise<{ ok: boolean; message?: string }>, done: string) => { const r = await p; notify(r.ok ? done : r.message ?? "Failed."); };
  return (
    <aside aria-label="Workflow history" className="flex h-full w-full flex-col bg-card md:w-[340px] md:border-l md:border-border">
      <div role="tablist" className="flex gap-1 border-b border-border p-2">
        {tabs.map((t) => <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)} className={`rounded-full px-3 py-1 text-xs font-medium capitalize focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary ${tab === t ? "bg-primary/15 text-primary" : "text-muted-foreground"}`}>{t}</button>)}
      </div>
      <div className="flex-1 space-y-2 overflow-y-auto p-3 text-xs">
        {tab === "runs" && (runs.length === 0 ? <p className="text-muted-foreground">No runs yet. Run an agent to see its history here.</p> : runs.slice(0, 30).map((r) => (
          <div key={r.id} className="flex items-center gap-2 rounded-lg border border-border/60 p-2">
            <div className="min-w-0 flex-1"><p className="truncate font-medium">{r.agentName}{r.dryRun ? " (dry run)" : ""}</p><p className="truncate text-muted-foreground">{formatRelative(r.startedAt)} · {r.summary || "no summary"}</p></div>
            <RunStatus run={r} />
            <Button size="sm" variant="outline" onClick={() => onReplay(r)} aria-label={`Replay run of ${r.agentName}`}>Replay</Button>
          </div>
        )))}
        {tab === "versions" && (!wf.available ? <p className="text-muted-foreground">Version history needs the workflow service, which is not available right now.</p>
          : (wf.doc?.versions.length ?? 0) === 0 ? <p className="text-muted-foreground">No saved versions yet. Save the workflow to create one.</p>
          : [...(wf.doc?.versions ?? [])].reverse().map((v) => (
            <div key={v.version} className="flex items-center gap-2 rounded-lg border border-border/60 p-2">
              <div className="min-w-0 flex-1"><p className="font-medium">Version {v.version}{v.version === wf.doc?.version ? " (current)" : ""}</p><p className="truncate text-muted-foreground">{formatRelative(v.savedAt)}{v.note ? ` · ${v.note}` : ""}</p></div>
              {v.version !== wf.doc?.version && <Button size="sm" variant="outline" onClick={() => { if (window.confirm(`Restore version ${v.version}? Unsaved changes are lost.`)) void act(wf.restore(v.version), `Restored version ${v.version}.`); }}>Restore</Button>}
            </div>
          )))}
        {tab === "templates" && (!wf.available ? <p className="text-muted-foreground">Workflow templates need the workflow service, which is not available right now.</p>
          : (wf.doc?.templates.length ?? 0) === 0 ? <p className="text-muted-foreground">No workflow templates are offered yet.</p>
          : wf.doc?.templates.map((t) => (
            <div key={t.id} className="rounded-lg border border-border/60 p-2">
              <p className="font-medium">{t.name}</p><p className="text-muted-foreground">{t.description}</p>
              <Button size="sm" className="mt-2" variant="outline" onClick={() => { if (window.confirm(`Apply "${t.name}"? It replaces the current connections.`)) void act(wf.applyTemplate(t.id), `Applied ${t.name}.`); }}>Apply</Button>
            </div>
          )))}
      </div>
    </aside>
  );
}
