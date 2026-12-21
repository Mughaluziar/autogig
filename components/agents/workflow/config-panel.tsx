"use client";
import * as React from "react";
import Link from "next/link";
import { ChevronDown, Copy, FlaskConical, Play, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { KIND_META, RUNS_WHILE, SCHEDULE_LABEL, splitList, type FleetAgent, type FleetRun, type Schedule, type WorkflowEdge } from "@/lib/fleet";
import { AutonomyPicker, RunRow } from "../agent-bits";
import { SourcePicker } from "../source-picker";
import { useFleet, scheduleNote } from "../fleet-provider";
import { useFleetRoutes } from "../fleet-routes";

const TONES = ["professional", "friendly", "concise", "confident", "warm"];
type Check = (a: FleetAgent) => string | null;
const num = (v: number, lo: number, hi: number, label: string) => (Number.isFinite(v) && v >= lo && v <= hi ? null : `${label} must be between ${lo} and ${hi}.`);

type Section = { id: string; title: string; kinds?: FleetAgent["kind"][]; fields: (keyof FleetAgent)[]; check?: Check };
const SECTIONS: Section[] = [
  { id: "identity", title: "1. Identity", fields: ["name", "role"], check: (a) => (a.name.trim() ? (a.role.length > 120 ? "Role is limited to 120 characters." : null) : "Give the agent a name.") },
  { id: "sources", title: "2. Sources", kinds: ["scout"], fields: ["sources"] },
  { id: "search", title: "3. Search", kinds: ["scout"], fields: ["query", "scanKind", "minMatch", "minBudget", "excludeKeywords"], check: (a) => num(a.minMatch, 0, 100, "Minimum match") ?? (a.minBudget < 0 ? "Minimum budget cannot be negative." : null) },
  { id: "matching", title: "4. Matching and skills", kinds: ["scout"], fields: [] },
  { id: "ai", title: "5. AI instructions", kinds: ["writer", "closer"], fields: ["tone", "instructions"], check: (a) => (a.instructions.length > 1500 ? "Instructions are limited to 1500 characters." : null) },
  { id: "rules", title: "6. Rules", fields: ["schedule"] },
  { id: "autonomy", title: "7. Autonomy", fields: ["autonomy"] },
  { id: "limits", title: "8. Limits", kinds: ["scout", "writer", "applier", "closer"], fields: ["perRunLimit", "followUpDays"], check: (a) => num(a.perRunLimit, 1, 20, "Per-run limit") ?? (a.kind === "applier" ? num(a.followUpDays, 1, 30, "Follow-up days") : null) },
  { id: "outputs", title: "9. Outputs", fields: [] },
  { id: "test", title: "10. Test and history", fields: [] },
];

export function ConfigPanel({ agent, edges, names, runs, working, onClose, onReplay, onDuplicate, onRemove }: {
  agent: FleetAgent; edges: WorkflowEdge[]; names: Record<string, string>; runs: FleetRun[]; working: boolean;
  onClose: () => void; onReplay: (run: FleetRun) => void; onDuplicate: () => void; onRemove: () => void;
}) {
  const { fleet, updateAgent, startRun } = useFleet();
  const routes = useFleetRoutes();
  const [open, setOpen] = React.useState("identity");
  const [draft, setDraft] = React.useState(agent);
  const [errors, setErrors] = React.useState<Record<string, string>>({});
  const [exclude, setExclude] = React.useState(agent.excludeKeywords.join(", "));
  const [note, setNote] = React.useState<string | null>(null);
  React.useEffect(() => { setDraft(agent); setExclude(agent.excludeKeywords.join(", ")); setErrors({}); }, [agent.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (p: Partial<FleetAgent>) => setDraft((d) => ({ ...d, ...p }));
  const a = draft;
  const incoming = edges.filter((e) => e.to === a.id);
  const outgoing = edges.filter((e) => e.from === a.id);

  const saveSection = (s: Section) => {
    const next = { ...a, excludeKeywords: s.id === "search" ? splitList(exclude).slice(0, 30) : a.excludeKeywords };
    const err = s.check?.(next) ?? null;
    setErrors((e) => ({ ...e, [s.id]: err ?? "" }));
    if (err) return;
    const patch: Partial<FleetAgent> = {};
    s.fields.forEach((f) => { (patch as Record<string, unknown>)[f] = next[f]; });
    updateAgent(agent.id, patch);
    setNote(`${s.title.replace(/^\d+\. /, "")} saved.`);
  };
  const test = async () => {
    const res = await startRun(agent.id, { dryRun: true });
    setNote("blocked" in res ? res.blocked : "Dry run started. Nothing is sent or changed.");
  };

  const saveBtn = (s: Section) => s.fields.length > 0 && (
    <div className="mt-3 flex items-center gap-3">
      <Button size="sm" onClick={() => saveSection(s)}>Save {s.title.replace(/^\d+\. /, "").toLowerCase()}</Button>
      {errors[s.id] && <p role="alert" className="text-xs text-destructive">{errors[s.id]}</p>}
    </div>
  );

  const body = (s: Section) => {
    switch (s.id) {
      case "identity": return (<div className="space-y-3">
        <div className="space-y-1.5"><Label htmlFor="wf-name">Name</Label><Input id="wf-name" value={a.name} maxLength={40} onChange={(e) => set({ name: e.target.value })} /></div>
        <div className="space-y-1.5"><Label htmlFor="wf-role">Role (what it is for)</Label><Input id="wf-role" value={a.role} maxLength={120} onChange={(e) => set({ role: e.target.value })} /></div>
      </div>);
      case "sources": return <SourcePicker value={a.sources} onChange={(sources) => set({ sources })} />;
      case "search": return (<div className="space-y-3">
        <div className="space-y-1.5"><Label htmlFor="wf-q">Skills and keywords</Label><Input id="wf-q" value={a.query} maxLength={300} onChange={(e) => set({ query: e.target.value })} placeholder="blank = your Job Radar skills" /></div>
        <div className="space-y-1.5"><Label htmlFor="wf-kind">Looks for</Label><Select id="wf-kind" value={a.scanKind} onChange={(e) => set({ scanKind: e.target.value as FleetAgent["scanKind"] })}><option value="all">Jobs and gigs</option><option value="gig">Freelance gigs</option><option value="job">Jobs</option></Select></div>
        <div className="space-y-1.5"><Label htmlFor="wf-match">Minimum match: {a.minMatch}%</Label><input id="wf-match" type="range" min={0} max={95} step={5} value={a.minMatch} onChange={(e) => set({ minMatch: Number(e.target.value) })} className="w-full accent-[hsl(var(--primary))]" /></div>
        <div className="space-y-1.5"><Label htmlFor="wf-budget">Minimum budget (USD)</Label><Input id="wf-budget" type="number" min={0} step={50} value={a.minBudget} onChange={(e) => set({ minBudget: Number(e.target.value) || 0 })} /></div>
        <div className="space-y-1.5"><Label htmlFor="wf-ex">Skip listings mentioning</Label><Input id="wf-ex" value={exclude} onChange={(e) => setExclude(e.target.value)} placeholder="unpaid, equity only" /></div>
      </div>);
      case "matching": return <p className="text-xs text-muted-foreground">Scout scores listings against the skills on your profile. Edit them on <Link className="text-primary underline" href={routes.freelancer ? "/freelancer/profile" : "/dashboard/profile"}>your profile</Link>; there is no separate matching setting.</p>;
      case "ai": return (<div className="space-y-3">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Tone">{TONES.map((t) => <button key={t} type="button" aria-pressed={a.tone === t} onClick={() => set({ tone: t })} className={cn("rounded-full border px-3 py-1 text-xs capitalize focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary", a.tone === t ? "border-primary/60 bg-primary/15 text-primary" : "border-border text-muted-foreground")}>{t}</button>)}</div>
        <div className="space-y-1.5"><Label htmlFor="wf-ins">Prompt and rules</Label><Textarea id="wf-ins" rows={5} maxLength={1500} value={a.instructions} onChange={(e) => set({ instructions: e.target.value })} /><p className="text-[11px] text-muted-foreground">{a.instructions.length}/1500. Sent to the AI with every draft.</p></div>
      </div>);
      case "rules": {
        const schedules = (Object.keys(SCHEDULE_LABEL) as Schedule[]).filter((x) => x !== "chain" || a.kind === "writer");
        return (<div className="space-y-2">
          <Label htmlFor="wf-sch">Schedule</Label>
          <Select id="wf-sch" value={a.schedule} onChange={(e) => set({ schedule: e.target.value as Schedule })}>{schedules.map((x) => <option key={x} value={x}>{SCHEDULE_LABEL[x]}</option>)}</Select>
          <p className="text-xs text-muted-foreground">Follows: {incoming.length ? incoming.map((e) => names[e.from] ?? e.from).join(", ") : "nothing, it is not connected to another agent"}. {scheduleNote(fleet, agent)}.</p>
          <p className="text-[11px] text-muted-foreground">Scheduled runs happen {RUNS_WHILE}. If always-on scheduling is not enabled for your account the fleet runs while the app is open; manual runs always work.</p>
        </div>);
      }
      case "autonomy": return (<div className="space-y-2"><AutonomyPicker value={a.autonomy} onChange={(autonomy) => set({ autonomy })} /><p className="text-xs text-muted-foreground">Whatever the level, nothing reaches a client without your approval.</p></div>);
      case "limits": return (<div className="space-y-3">
        <div className="space-y-1.5"><Label htmlFor="wf-lim">{a.kind === "scout" ? "Matches to hand off per run" : "Drafts per run"}</Label><Input id="wf-lim" type="number" min={1} max={20} value={a.perRunLimit} onChange={(e) => set({ perRunLimit: Number(e.target.value) })} /></div>
        {a.kind === "applier" && <div className="space-y-1.5"><Label htmlFor="wf-fu">Follow up after (days)</Label><Input id="wf-fu" type="number" min={1} max={30} value={a.followUpDays} onChange={(e) => set({ followUpDays: Number(e.target.value) })} /></div>}
        <p className="text-xs text-muted-foreground">Daily cap ({fleet.guardrails.dailyActionCap} drafts) and quiet hours are global: <Link className="text-primary underline" href={routes.guardrails}>Guardrails</Link>.</p>
      </div>);
      case "outputs": return (<ul className="space-y-1 text-xs">
        {outgoing.map((e) => <li key={e.id}>Hands work to <b>{names[e.to] ?? e.to}</b></li>)}
        <li>Drafts and replies go to <Link className="text-primary underline" href={routes.approvals}>Approvals</Link> for your OK.</li>
        {outgoing.length === 0 && <li className="text-muted-foreground">No agent-to-agent connections yet.</li>}
      </ul>);
      default: return (<div className="space-y-3">
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={test} disabled={working}><FlaskConical /> Dry run</Button>
          <Button size="sm" variant="outline" onClick={async () => { const r = await startRun(agent.id, {}); if ("blocked" in r) setNote(r.blocked); }} disabled={working}><Play /> Run now</Button>
        </div>
        {runs.length === 0 ? <p className="text-xs text-muted-foreground">No runs yet.</p> : runs.slice(0, 5).map((r) => (
          <div key={r.id} className="space-y-1"><RunRow run={r} /><Button size="sm" variant="ghost" onClick={() => onReplay(r)}>Replay on map</Button></div>
        ))}
      </div>);
    }
  };

  return (
    <aside aria-label={`Configure ${agent.name}`} className="flex h-full w-full flex-col bg-card md:w-[380px] md:border-l md:border-border">
      <header className="flex items-center gap-2 border-b border-border p-3">
        <div className="min-w-0 flex-1"><p className="truncate text-sm font-semibold">{agent.name}</p><p className={cn("text-xs", KIND_META[agent.kind].color)}>{KIND_META[agent.kind].label}</p></div>
        <Button size="icon" variant="ghost" aria-label="Duplicate agent" onClick={onDuplicate}><Copy /></Button>
        <Button size="icon" variant="ghost" aria-label="Remove agent" onClick={onRemove}><Trash2 /></Button>
        <Button size="icon" variant="ghost" aria-label="Close panel" onClick={onClose}><X /></Button>
      </header>
      <div className="flex-1 overflow-y-auto">
        {SECTIONS.filter((s) => !s.kinds || s.kinds.includes(a.kind)).map((s) => (
          <section key={s.id} className="border-b border-border/60">
            <h3><button type="button" aria-expanded={open === s.id} onClick={() => setOpen(open === s.id ? "" : s.id)} className="flex w-full items-center justify-between px-4 py-3 text-sm font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary">{s.title}<ChevronDown className={cn("size-4 transition-transform", open === s.id && "rotate-180")} /></button></h3>
            {open === s.id && <div className="px-4 pb-4">{body(s)}{saveBtn(s)}</div>}
          </section>
        ))}
      </div>
      {note && <p role="status" className="border-t border-border p-3 text-xs text-muted-foreground">{note}</p>}
    </aside>
  );
}
