"use client";
import * as React from "react";
import { apiCall, apiGet } from "@/lib/api";
import { HAS_BACKEND } from "../fleet-provider";
import { PSEUDO_NODES, type FleetAgent, type WorkflowDoc, type WorkflowEdge } from "@/lib/fleet";

export type Layout = Record<string, { x: number; y: number }>;
type Snap = { layout: Layout; edges: WorkflowEdge[] };

/** Default left-to-right layout: Sources, then agents in a grid, then Approvals and Inbox. */
export function defaultLayout(agents: FleetAgent[], current: Layout = {}): Layout {
  const out: Layout = { ...current };
  const place = (id: string, x: number, y: number) => { if (!out[id]) out[id] = { x, y }; };
  place("sources", 0, 140);
  const col = (k: string) => ({ scout: 0, writer: 1, applier: 1, closer: 1, keeper: 0 }[k] ?? 1);
  const rows = [0, 0, 0, 0, 0, 0];
  agents.forEach((a) => { const c = col(a.kind); place(a.id, 340 + c * 340, rows[c]++ * 210); });
  place("approvals", 1020, 60);
  place("inbox", 1020, 260);
  return out;
}

/** Shown when the server refuses the request body as too large. A failed save never touches the local edits. */
const TOO_LARGE = "This workflow is too large to save. Remove some items and try again. Your edits are still here.";

const same = (a: Snap, b: Snap) => JSON.stringify(a) === JSON.stringify(b);

export function useWorkflow(agents: FleetAgent[]) {
  const [doc, setDoc] = React.useState<WorkflowDoc | null>(null);
  const [available, setAvailable] = React.useState(true);
  const [loading, setLoading] = React.useState(true);
  const [snap, setSnap] = React.useState<Snap>({ layout: {}, edges: [] });
  const [saved, setSaved] = React.useState<Snap>({ layout: {}, edges: [] });
  const past = React.useRef<Snap[]>([]);
  const future = React.useRef<Snap[]>([]);
  const [, bump] = React.useReducer((n: number) => n + 1, 0);
  const snapRef = React.useRef(snap);
  snapRef.current = snap;

  const adopt = React.useCallback((d: WorkflowDoc) => {
    const s = { layout: d.layout ?? {}, edges: d.edges ?? [] };
    setDoc(d); setSnap(s); setSaved(s); past.current = []; future.current = []; bump();
  }, []);

  const load = React.useCallback(async () => {
    setLoading(true);
    const res = HAS_BACKEND ? await apiGet<WorkflowDoc>("/api/fleet/workflow") : null;
    if (res && typeof res.version === "number") { setAvailable(true); adopt(res); }
    else { setAvailable(false); adopt({ version: 0, layout: {}, edges: [], versions: [], templates: [] }); }
    setLoading(false);
  }, [adopt]);
  React.useEffect(() => { void load(); }, [load]);

  const layout = React.useMemo(() => defaultLayout(agents, snap.layout), [agents, snap.layout]);
  const dirty = !same({ layout: snap.layout, edges: snap.edges }, saved);

  const commit = React.useCallback((next: Snap) => {
    past.current = [...past.current.slice(-49), snapRef.current];
    future.current = [];
    setSnap(next); bump();
  }, []);
  const undo = () => { const p = past.current.pop(); if (!p) return; future.current.push(snapRef.current); setSnap(p); bump(); };
  const redo = () => { const n = future.current.pop(); if (!n) return; past.current.push(snapRef.current); setSnap(n); bump(); };

  const save = async (note?: string): Promise<{ ok: boolean; message?: string }> => {
    if (!available || !doc) return { ok: false, message: "The workflow service is not available, so the layout cannot be saved." };
    const res = await apiCall<WorkflowDoc & { detail?: string }>("/api/fleet/workflow", { expectVersion: doc.version, layout, edges: snap.edges, note }, "PUT");
    if (!res) return { ok: false, message: "Could not reach the server." };
    if (res.status === 409) { await load(); return { ok: false, message: "The workflow changed elsewhere. It was reloaded; redo your edit." }; }
    if (res.status === 413) return { ok: false, message: TOO_LARGE };
    if (res.status >= 400) return { ok: false, message: typeof res.data?.detail === "string" ? res.data.detail : "The server rejected this workflow." };
    adopt(res.data); return { ok: true };
  };
  const post = async (path: string, body: unknown): Promise<{ ok: boolean; message?: string }> => {
    const res = await apiCall<WorkflowDoc & { detail?: string }>(path, body);
    if (res?.status === 413) return { ok: false, message: TOO_LARGE };
    if (!res || res.status >= 400) return { ok: false, message: res?.data?.detail ?? "Could not reach the server." };
    adopt(res.data); return { ok: true };
  };

  return {
    doc, available, loading, layout, edges: snap.edges, dirty, load,
    canUndo: past.current.length > 0, canRedo: future.current.length > 0, undo, redo, save,
    restore: (version: number) => post("/api/fleet/workflow/restore", { version }),
    applyTemplate: (templateId: string) => post("/api/fleet/workflow/template", { templateId }),
    setEdges: (edges: WorkflowEdge[]) => commit({ layout, edges }),
    setPositions: (pos: Layout) => commit({ layout: { ...layout, ...pos }, edges: snap.edges }),
    pseudo: PSEUDO_NODES,
  };
}
export type Workflow = ReturnType<typeof useWorkflow>;
