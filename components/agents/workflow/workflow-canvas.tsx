"use client";
import * as React from "react";
import {
  Background, Controls, MiniMap, ReactFlow, ReactFlowProvider, useNodesState,
  type Connection, type Edge, type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Maximize2, Minimize2, Plus, Redo2, Save, Undo2, History } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";
import {
  KIND_META, TEMPLATES, agentFromTemplate, agentHealth, connectionProblem, newId, pendingApprovals,
  type AgentKind, type FleetRun, type RunStep,
} from "@/lib/fleet";
import { useFleet } from "../fleet-provider";
import { useFleetRoutes } from "../fleet-routes";
import { nodeTypes, type AgentNodeData, type PseudoNodeData } from "./nodes";
import { ConfigPanel } from "./config-panel";
import { HistoryPanel } from "./side-panels";
import { useWorkflow } from "./use-workflow";

type Replay = { run: FleetRun; idx: number } | null;

function Canvas() {
  const { fleet, live, addAgent, duplicateAgent, removeAgent } = useFleet();
  const routes = useFleetRoutes();
  const { toast } = useToast();
  const wf = useWorkflow(fleet.agents);
  const [full, setFull] = React.useState(false);
  const [selected, setSelected] = React.useState<string | null>(null);
  const [showHistory, setShowHistory] = React.useState(false);
  const [kind, setKind] = React.useState<AgentKind>("scout");
  const [replay, setReplay] = React.useState<Replay>(null);
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [saving, setSaving] = React.useState(false);
  const [selEdge, setSelEdge] = React.useState<string | null>(null);
  const notify = React.useCallback((m: string) => toast({ title: m }), [toast]);

  const names = React.useMemo(() => Object.fromEntries(fleet.agents.map((a) => [a.id, a.name])), [fleet.agents]);
  const lastRuns = React.useMemo(() => {
    const m: Record<string, FleetRun> = {};
    for (const r of fleet.runs) if (!m[r.agentId] || r.startedAt > m[r.agentId].startedAt) m[r.agentId] = r;
    return m;
  }, [fleet.runs]);

  React.useEffect(() => {
    if (!replay) return;
    if (replay.idx >= replay.run.steps.length) { const t = setTimeout(() => setReplay(null), 1200); return () => clearTimeout(t); }
    const t = setTimeout(() => setReplay({ ...replay, idx: replay.idx + 1 }), window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 1500 : 750);
    return () => clearTimeout(t);
  }, [replay]);

  const sourceNames = Object.keys(fleet.sources ?? {});
  const built = React.useMemo<Node[]>(() => {
    const out: Node[] = fleet.agents.map((a) => ({
      id: a.id, type: "agent", position: wf.layout[a.id] ?? { x: 0, y: 0 },
      data: { agent: a, health: agentHealth(fleet, a, !!live[a.id]), lastRun: lastRuns[a.id], replaying: replay?.run.agentId === a.id } satisfies AgentNodeData,
    }));
    const pseudo = (id: PseudoNodeData["id"], lines: string[], href?: string, hrefLabel?: string): Node => ({ id, type: "pseudo", position: wf.layout[id] ?? { x: 0, y: 0 }, data: { id, lines, href, hrefLabel } satisfies PseudoNodeData });
    const pending = pendingApprovals(fleet).length;
    out.push(
      pseudo("sources", sourceNames.length ? [`${sourceNames.length} source${sourceNames.length === 1 ? "" : "s"} scanned:`, sourceNames.slice(0, 4).join(", ") + (sourceNames.length > 4 ? "…" : "")] : ["No sources connected yet. Scout scans Job Radar sources once enabled."], routes.jobRadar, "Manage sources"),
      pseudo("approvals", [pending ? `${pending} waiting for your OK` : "Nothing waiting"], routes.approvals, "Open approvals"),
      pseudo("inbox", ["Client messages the Closer reads"], routes.inbox, "Open inbox"),
    );
    return out;
  }, [fleet, live, lastRuns, replay, wf.layout, sourceNames.join("|"), routes]); // eslint-disable-line react-hooks/exhaustive-deps
  // Sync the canvas only when the node content really changed (built is recreated on every render).
  const builtSig = JSON.stringify(built.map((n) => [n.id, n.position, n.data]));
  const sigRef = React.useRef("");
  React.useEffect(() => {
    if (sigRef.current === builtSig) return;
    sigRef.current = builtSig;
    setNodes((cur) => built.map((n) => ({ ...n, selected: cur.find((c) => c.id === n.id)?.selected, position: cur.find((c) => c.id === n.id && c.dragging)?.position ?? n.position })));
  }, [builtSig]); // eslint-disable-line react-hooks/exhaustive-deps

  const edges = React.useMemo<Edge[]>(() => {
    const flowing = (id: string) => !!live[id] || (replay?.run.agentId === id && replay.idx < replay.run.steps.length);
    const user: Edge[] = wf.edges.map((e) => ({ id: e.id, source: e.from, target: e.to, animated: flowing(e.from), selected: selEdge === e.id, style: { stroke: selEdge === e.id ? "#22d3ee" : "#a78bfa", strokeWidth: selEdge === e.id ? 3 : 2 }, interactionWidth: 24 }));
    const derived: Edge[] = [];
    const dash = { stroke: "#22d3ee", strokeDasharray: "5 4", strokeOpacity: 0.55 };
    for (const a of fleet.agents) {
      if (a.kind === "scout") derived.push({ id: `d:s:${a.id}`, source: "sources", target: a.id, animated: flowing(a.id), style: dash, selectable: false, deletable: false });
      if (a.kind === "closer") derived.push({ id: `d:i:${a.id}`, source: a.id, target: "approvals", animated: flowing(a.id), style: dash, selectable: false, deletable: false });
      if (a.kind === "writer") derived.push({ id: `d:a:${a.id}`, source: a.id, target: "approvals", animated: flowing(a.id), style: dash, selectable: false, deletable: false });
    }
    derived.push({ id: "d:inbox", source: "inbox", target: fleet.agents.find((a) => a.kind === "closer")?.id ?? "", style: dash, selectable: false, deletable: false });
    return [...user, ...derived.filter((d) => d.target && d.source)];
  }, [wf.edges, fleet.agents, live, replay, selEdge]);

  const reason = (from: string, to: string) => connectionProblem(fleet.agents, from, to, wf.edges);
  const onConnect = (c: Connection) => {
    const r = c.source && c.target ? reason(c.source, c.target) : "Invalid connection.";
    if (r) return notify(r);
    wf.setEdges([...wf.edges, { id: newId("edge"), from: c.source!, to: c.target! }]);
  };
  const save = async () => {
    setSaving(true);
    const r = await wf.save();
    setSaving(false);
    notify(r.ok ? "Workflow saved." : r.message ?? "Save failed.");
  };
  const onKey = (e: KeyboardEvent) => {
    const t = e.target as HTMLElement;
    if (/INPUT|TEXTAREA|SELECT/.test(t.tagName) || !(e.metaKey || e.ctrlKey)) return;
    if (e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? wf.redo() : wf.undo(); }
    else if (e.key.toLowerCase() === "s") { e.preventDefault(); void save(); }
  };
  const keyRef = React.useRef(onKey);
  keyRef.current = onKey;
  React.useEffect(() => {
    const h = (e: KeyboardEvent) => keyRef.current(e);
    document.addEventListener("keydown", h);
    return () => document.removeEventListener("keydown", h);
  }, []);

  const agent = fleet.agents.find((a) => a.id === selected);
  const step: RunStep | undefined = replay ? replay.run.steps[Math.min(replay.idx, replay.run.steps.length - 1)] : undefined;
  const startReplay = (run: FleetRun) => { setSelected(run.agentId); setReplay({ run, idx: 0 }); };
  const kinds = Object.keys(KIND_META) as AgentKind[];

  return (
    <div className={cn("flex flex-col overflow-hidden rounded-2xl border border-border bg-background", full ? "fixed inset-0 z-50 rounded-none" : "h-[calc(100dvh-13rem)] min-h-[480px]")}>
      <div className="flex flex-wrap items-center gap-2 border-b border-border bg-card/80 p-2">
        <label className="sr-only" htmlFor="wf-add-kind">Agent kind to add</label>
        <Select id="wf-add-kind" value={kind} onChange={(e) => setKind(e.target.value as AgentKind)} className="h-8 w-36 text-xs">{kinds.map((k) => <option key={k} value={k}>{KIND_META[k].label}</option>)}</Select>
        <Button size="sm" variant="outline" onClick={() => { const t = TEMPLATES.find((x) => x.kind === kind)!; addAgent(agentFromTemplate(t)); notify(`${KIND_META[kind].label} added (paused).`); }}><Plus /> Add agent</Button>
        <span className="mx-1 hidden h-5 w-px bg-border sm:block" />
        <Button size="icon" variant="ghost" aria-label="Undo (Ctrl+Z)" disabled={!wf.canUndo} onClick={wf.undo}><Undo2 /></Button>
        <Button size="icon" variant="ghost" aria-label="Redo (Ctrl+Shift+Z)" disabled={!wf.canRedo} onClick={wf.redo}><Redo2 /></Button>
        <Button size="sm" variant={wf.dirty ? "default" : "outline"} disabled={!wf.dirty || saving} onClick={save}><Save /> {saving ? "Saving" : "Save"}</Button>
        <span role="status" className="text-xs text-muted-foreground">{wf.loading ? "Loading layout" : !wf.available ? "Layout service unavailable: default layout, connections are read-only" : wf.dirty ? "Unsaved changes" : `Saved (v${wf.doc?.version})`}</span>
        <div className="ml-auto flex gap-1">
          <Button size="sm" variant={showHistory ? "default" : "outline"} aria-pressed={showHistory} onClick={() => setShowHistory((v) => !v)}><History /> History</Button>
          <Button size="icon" variant="ghost" aria-label={full ? "Exit full screen" : "Full screen"} onClick={() => setFull((v) => !v)}>{full ? <Minimize2 /> : <Maximize2 />}</Button>
        </div>
      </div>
      <div className="relative flex min-h-0 flex-1">
        <div className="relative min-w-0 flex-1">
          <ReactFlow
            nodes={nodes} edges={edges} nodeTypes={nodeTypes} onNodesChange={onNodesChange}
            fitView fitViewOptions={{ padding: 0.15 }} minZoom={0.2} maxZoom={1.75}
            nodesConnectable={wf.available} deleteKeyCode={["Backspace", "Delete"]}
            isValidConnection={(c) => !!c.source && !!c.target && !reason(c.source, c.target)}
            onConnect={onConnect}
            onConnectEnd={(_, st) => { if (st.toNode && !st.isValid && st.fromNode) notify(reason(st.fromNode.id, st.toNode.id) ?? "That connection is not allowed."); }}
            onBeforeDelete={async ({ edges: es }) => ({ nodes: [], edges: es.filter((e) => !e.id.startsWith("d:")) })}
            onEdgesDelete={(es) => { setSelEdge(null); wf.setEdges(wf.edges.filter((e) => !es.some((x) => x.id === e.id))); }}
            onNodeDragStop={(_, __, all) => wf.setPositions(Object.fromEntries(all.map((n) => [n.id, { x: Math.round(n.position.x), y: Math.round(n.position.y) }])))}
            onNodeClick={(_, n) => { setSelected(n.id); setSelEdge(null); }} onEdgeClick={(_, e) => { if (!e.id.startsWith("d:")) setSelEdge(e.id); }} onPaneClick={() => { setSelected(null); setSelEdge(null); }}
            proOptions={{ hideAttribution: true }} aria-label="Agent workflow map"
          >
            <Background gap={22} />
            <Controls showInteractive={false} aria-label="Zoom controls" />
            <MiniMap pannable zoomable className="!hidden md:!block" nodeColor={(n) => ((n.data as Partial<AgentNodeData>).agent ? KIND_META[(n.data as AgentNodeData).agent.kind].hex : "#22d3ee")} />
          </ReactFlow>
          {fleet.agents.length === 0 && <p className="pointer-events-none absolute inset-x-0 top-6 text-center text-sm text-muted-foreground">No agents yet. Pick a kind above and press Add agent.</p>}
          {step && replay && (
            <p role="status" className="absolute bottom-3 left-1/2 max-w-[90%] -translate-x-1/2 rounded-full border border-primary/40 bg-card px-4 py-2 text-xs shadow-lg">
              Replay {replay.run.agentName}: step {Math.min(replay.idx + 1, replay.run.steps.length)}/{replay.run.steps.length}. {step.text}
              <button className="ml-2 underline" onClick={() => setReplay(null)}>Stop</button>
            </p>
          )}
        </div>
        {(agent || showHistory) && (
          <div className="absolute inset-0 z-10 bg-card md:static md:inset-auto md:z-auto">
            {agent && !showHistory ? (
              <ConfigPanel key={agent.id} agent={agent} edges={wf.edges} names={names} runs={fleet.runs.filter((r) => r.agentId === agent.id)} working={!!live[agent.id]}
                onClose={() => setSelected(null)} onReplay={startReplay}
                onDuplicate={async () => { const c = await duplicateAgent(agent.id); notify(c ? "Agent duplicated (paused)." : "Could not duplicate."); }}
                onRemove={() => { if (window.confirm(`Remove ${agent.name}? Its pending drafts are discarded.`)) { removeAgent(agent.id); wf.setEdges(wf.edges.filter((e) => e.from !== agent.id && e.to !== agent.id)); setSelected(null); } }} />
            ) : (
              <div className="relative h-full"><HistoryPanel wf={wf} runs={fleet.runs} onReplay={(r) => { startReplay(r); }} notify={notify} />
                <Button size="sm" variant="ghost" className="absolute right-2 top-1.5 md:hidden" onClick={() => setShowHistory(false)}>Close</Button></div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export function WorkflowCanvas() {
  return <ReactFlowProvider><Canvas /></ReactFlowProvider>;
}
