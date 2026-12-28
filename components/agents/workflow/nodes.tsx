"use client";
import * as React from "react";
import Link from "next/link";
import { Handle, Position, type NodeProps } from "@xyflow/react";
import { Inbox, Layers, ShieldCheck } from "lucide-react";
import { cn, formatRelative } from "@/lib/utils";
import { KIND_META, type AgentHealth, type FleetAgent, type FleetRun } from "@/lib/fleet";
import { AgentAvatar, HealthPill } from "../agent-bits";

export type AgentNodeData = { agent: FleetAgent; health: AgentHealth; lastRun?: FleetRun; replaying?: boolean; [k: string]: unknown };
export type PseudoNodeData = { id: "sources" | "approvals" | "inbox"; lines: string[]; href?: string; hrefLabel?: string; [k: string]: unknown };

const handle = "!size-2.5 !border-2 !border-background !bg-primary";

export function AgentNode({ data, selected }: NodeProps) {
  const { agent, health, lastRun, replaying } = data as AgentNodeData;
  const meta = KIND_META[agent.kind];
  const metrics = Object.entries(lastRun?.metrics ?? {}).filter(([, v]) => typeof v === "number").slice(0, 4);
  return (
    <div
      className={cn(
        "w-[260px] rounded-2xl border bg-card/95 p-3 text-left shadow-lg backdrop-blur",
        selected ? "border-primary ring-2 ring-primary/40" : "border-border/70",
        (health === "working" || replaying) && "shadow-[0_0_28px_-6px_hsl(var(--primary)/0.7)]"
      )}
      style={{ borderTopColor: meta.hex, borderTopWidth: 3 }}
    >
      <Handle type="target" position={Position.Left} className={handle} aria-label={`Input of ${agent.name}`} />
      <div className="flex items-center gap-2.5">
        <AgentAvatar kind={agent.kind} health={health} size="sm" />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold">{agent.name}</p>
          <p className={cn("text-[11px] font-medium", meta.color)}>{meta.label}</p>
        </div>
        <HealthPill health={health} />
      </div>
      <p className="mt-2 text-[11px] text-muted-foreground">
        {lastRun || agent.lastRunAt ? `Last run ${formatRelative(lastRun?.startedAt ?? agent.lastRunAt!)}` : "No runs yet"}
      </p>
      {(lastRun?.summary || agent.lastSummary) && <p className="mt-0.5 line-clamp-2 text-xs">{lastRun?.summary ?? agent.lastSummary}</p>}
      {agent.stoppedReason && <p className="mt-1 text-[11px] text-warning">{agent.stoppedReason}</p>}
      {metrics.length > 0 && (
        <dl className="mt-2 grid grid-cols-2 gap-1">
          {metrics.map(([k, v]) => (
            <div key={k} className="rounded-md bg-muted/60 px-2 py-1">
              <dt className="truncate text-[10px] capitalize text-muted-foreground">{k.replace(/([A-Z])/g, " $1").toLowerCase()}</dt>
              <dd className="text-xs font-semibold">{v}</dd>
            </div>
          ))}
        </dl>
      )}
      <Handle type="source" position={Position.Right} className={handle} aria-label={`Output of ${agent.name}`} />
    </div>
  );
}

const PSEUDO = { sources: { icon: Layers, title: "Sources" }, approvals: { icon: ShieldCheck, title: "Approvals" }, inbox: { icon: Inbox, title: "Inbox" } };

export function PseudoNode({ data, selected }: NodeProps) {
  const d = data as PseudoNodeData;
  const { icon: Icon, title } = PSEUDO[d.id];
  return (
    <div className={cn("w-[220px] rounded-2xl border border-dashed bg-card/90 p-3 shadow-md", selected ? "border-primary ring-2 ring-primary/40" : "border-cyan-400/40")}>
      {d.id !== "sources" && <Handle type="target" position={Position.Left} className={handle} aria-label={`Input of ${title}`} />}
      <div className="flex items-center gap-2"><Icon className="size-4 text-cyan-400" /><p className="text-sm font-semibold">{title}</p></div>
      {d.lines.map((l) => <p key={l} className="mt-1 text-xs text-muted-foreground">{l}</p>)}
      {d.href && <Link href={d.href} className="nodrag mt-2 inline-block rounded text-xs font-medium text-primary underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary">{d.hrefLabel ?? "Open"}</Link>}
      {(d.id === "sources" || d.id === "inbox") && <Handle type="source" position={Position.Right} className={handle} aria-label={`Output of ${title}`} />}
    </div>
  );
}

export const nodeTypes = { agent: AgentNode, pseudo: PseudoNode };
