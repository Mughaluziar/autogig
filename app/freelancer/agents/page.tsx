"use client";
import * as React from "react";
import Link from "next/link";
import { useFleet } from "@/components/agents/fleet-provider";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { formatRelative } from "@/lib/utils";

export default function FreelancerFleet() {
  const { fleet, ready, live, startRun, setAgentState, updateGuardrails } = useFleet();
  const { toast } = useToast();
  if (!ready) return <div className="panel p-6" aria-busy="true">Loading Agent Fleet…</div>;
  return <div className="space-y-6">
    <header className="flex flex-wrap items-start justify-between gap-4">
      <div><p className="text-xs font-semibold uppercase tracking-widest text-primary">Work on your schedule</p>
        <h1 className="mt-1 text-3xl font-bold">Agent Fleet</h1>
        <p className="mt-2 max-w-2xl text-sm text-muted-foreground">Agents scan listings and prepare drafts on the server, even when your browser is closed. You review anything before sending it.</p></div>
      <Button variant={fleet.guardrails.killSwitch ? "outline" : "destructive"} onClick={() => updateGuardrails({ killSwitch: !fleet.guardrails.killSwitch })}>
        {fleet.guardrails.killSwitch ? "Release stop" : "Stop all agents"}
      </Button>
    </header>
    <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" aria-label="Agents">
      {fleet.agents.map((agent) => <article key={agent.id} className="panel flex flex-col gap-3 p-5">
        <div className="flex items-start justify-between gap-3"><div><h2 className="font-semibold">{agent.name}</h2><p className="text-sm text-muted-foreground">{agent.role}</p></div>
          <span className="rounded-full bg-muted px-2 py-1 text-xs capitalize">{live[agent.id] ? "Working" : agent.state}</span></div>
        <p className="min-h-10 text-sm text-muted-foreground">{agent.lastError || agent.lastSummary || "No runs yet."}</p>
        {agent.lastRunAt && <p className="text-xs text-muted-foreground">Last run {formatRelative(agent.lastRunAt)}</p>}
        {live[agent.id]?.steps?.length ? <p className="text-xs text-primary">{live[agent.id].steps.at(-1)?.text}</p> : null}
        <div className="mt-auto flex flex-wrap gap-2">
          <Button size="sm" disabled={!!live[agent.id] || fleet.guardrails.killSwitch} onClick={() => {
            const result = startRun(agent.id);
            if ("blocked" in result) toast({ title: "Run blocked", description: result.blocked });
          }}>Run now</Button>
          <Button size="sm" variant="outline" onClick={() => setAgentState([agent.id], agent.state === "running" ? "paused" : "running")}>{agent.state === "running" ? "Pause" : "Resume"}</Button>
          <Button size="sm" variant="ghost" onClick={() => setAgentState([agent.id], "stopped", "Stopped by you.")}>Stop</Button>
        </div>
      </article>)}
    </section>
    <section className="panel p-5"><h2 className="font-semibold">Run history</h2>
      <div className="mt-3 divide-y divide-border">{fleet.runs.length ? fleet.runs.slice(0, 30).map((run) => <div key={run.id} className="flex flex-wrap justify-between gap-2 py-3 text-sm">
        <span><b>{run.agentName}</b> · {run.summary}</span><span className="capitalize text-muted-foreground">{run.status} · {formatRelative(run.startedAt)}</span>
      </div>) : <p className="py-4 text-sm text-muted-foreground">No runs yet. Run an agent to see its results here.</p>}</div>
    </section>
    <p className="text-sm text-muted-foreground">Drafts for matching opportunities appear in your <Link className="text-primary underline" href="/freelancer/contracts?tab=bids">bids</Link>. Agents never submit them to a marketplace.</p>
  </div>;
}
