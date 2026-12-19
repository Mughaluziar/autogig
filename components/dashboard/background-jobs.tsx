"use client";
/**
 * Platform owners: the in-process background jobs (`GET /api/system/jobs`, docs/background-jobs.md). Read-only: the
 * server has no "run now". Refreshes every 30 seconds while the page is visible.
 */
import * as React from "react";
import { ChevronDown, RefreshCw } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { SummaryBar } from "@/components/shared/summary-bar";
import { apiFetch } from "@/lib/api";
import { cn, formatRelative } from "@/lib/utils";

type JobStatus = "ok" | "error" | "running" | "never";
export type BackgroundJob = {
  name: string;
  description: string;
  intervalSeconds: number;
  timeoutSeconds: number;
  enabled: boolean;
  running: boolean;
  holder: string | null;
  lastStartedAt: string | null;
  lastFinishedAt: string | null;
  lastStatus: JobStatus;
  lastError: string | null;
  lastDurationMs: number | null;
  lastResult: Record<string, unknown> | null;
  nextRunAt: string | null;
  runs: number;
  failures: number;
  consecutiveFailures: number;
};
type JobsResponse = { runner: boolean; instance: string; jobs: BackgroundJob[] };

const POLL_MS = 30_000;
/** docs/background-jobs.md: alert on three or more failures in a row. */
const ALERT_AT = 3;

const STATUS: Record<JobStatus, { label: string; variant: "success" | "destructive" | "default" | "secondary" }> = {
  ok: { label: "OK", variant: "success" },
  error: { label: "Error", variant: "destructive" },
  running: { label: "Running", variant: "default" },
  never: { label: "Never run", variant: "secondary" },
};

export function every(seconds: number): string {
  if (seconds % 86_400 === 0) return seconds === 86_400 ? "1 day" : `${seconds / 86_400} days`;
  if (seconds % 3600 === 0) return `${seconds / 3600} h`;
  if (seconds % 60 === 0) return `${seconds / 60} min`;
  return `${seconds} s`;
}

export function duration(ms: number | null): string {
  if (ms == null) return "—";
  if (ms < 1000) return `${ms} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} s`;
  return `${Math.floor(ms / 60_000)}m ${Math.round((ms % 60_000) / 1000)}s`;
}

function until(iso: string | null): string {
  if (!iso) return "—";
  const ms = Date.parse(iso) - Date.now();
  if (Number.isNaN(ms)) return "—";
  if (ms <= 0) return "due now";
  const mins = Math.round(ms / 60_000);
  if (mins < 1) return "in <1m";
  if (mins < 60) return `in ${mins}m`;
  const h = Math.round(mins / 60);
  return h < 24 ? `in ${h}h` : `in ${Math.round(h / 24)}d`;
}

function resultText(result: Record<string, unknown> | null): string {
  if (!result) return "";
  return Object.entries(result)
    .filter(([, v]) => typeof v === "number" || typeof v === "boolean" || (typeof v === "string" && v.length <= 40))
    .slice(0, 6).map(([k, v]) => `${k} ${String(v)}`).join(" · ");
}

export function BackgroundJobs({ className }: { className?: string }) {
  const [data, setData] = React.useState<JobsResponse | null>(null);
  const [state, setState] = React.useState<"loading" | "ready" | "forbidden" | "error">("loading");
  const [open, setOpen] = React.useState<Record<string, boolean>>({});
  const [checkedAt, setCheckedAt] = React.useState<string | null>(null);

  const load = React.useCallback(async () => {
    const res = await apiFetch("/api/system/jobs").catch(() => null);
    if (!res) { setState((s) => (s === "ready" ? s : "error")); return; }
    if (res.status === 403 || res.status === 401) { setState("forbidden"); return; }
    if (!res.ok) { setState((s) => (s === "ready" ? s : "error")); return; }
    setData((await res.json()) as JobsResponse);
    setState("ready");
    setCheckedAt(new Date().toISOString());
  }, []);

  React.useEffect(() => {
    void load();
    const timer = window.setInterval(() => { if (!document.hidden) void load(); }, POLL_MS);
    const visible = () => { if (!document.hidden) void load(); };
    document.addEventListener("visibilitychange", visible);
    return () => { window.clearInterval(timer); document.removeEventListener("visibilitychange", visible); };
  }, [load]);

  if (state === "forbidden") return <p className="rounded-xl border p-6 text-sm text-muted-foreground">Only platform owners can see background jobs.</p>;
  if (state === "error" && !data) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border p-6 text-sm text-muted-foreground">
        Background job status couldn&apos;t be loaded.
        <Button size="sm" variant="outline" onClick={() => void load()}><RefreshCw /> Try again</Button>
      </div>
    );
  }
  if (!data) return <div className="h-40 animate-pulse rounded-xl border bg-muted/40" />;

  const jobs = data.jobs;
  const failing = jobs.filter((j) => j.enabled && (j.lastStatus === "error" || j.consecutiveFailures > 0));
  const alerting = jobs.filter((j) => j.consecutiveFailures >= ALERT_AT);

  return (
    <section className={cn("space-y-3", className)} data-testid="background-jobs">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold">Background jobs</h2>
          <p className="text-sm text-muted-foreground">
            {data.runner ? "This API instance runs the jobs" : "The in-process runner is off on this instance"} · <span className="font-mono text-xs">{data.instance}</span>
            {checkedAt && ` · checked ${formatRelative(checkedAt)}`}
          </p>
        </div>
        <Button size="sm" variant="ghost" onClick={() => void load()}><RefreshCw /> Refresh</Button>
      </div>

      <SummaryBar items={[
        { label: "Jobs", value: String(jobs.length), hint: `${jobs.filter((j) => !j.enabled).length} disabled` },
        { label: "Running now", value: String(jobs.filter((j) => j.running).length) },
        { label: "Failing", value: String(failing.length), tone: failing.length ? "warning" : "success",
          hint: alerting.length ? `${alerting.length} failed ${ALERT_AT}+ times in a row` : "No repeated failures" },
        { label: "Runs recorded", value: jobs.reduce((n, j) => n + j.runs, 0).toLocaleString(), hint: `${jobs.reduce((n, j) => n + j.failures, 0)} failed` },
      ]} />

      <div className="overflow-hidden rounded-xl border bg-card">
        <div className="overflow-x-auto">
          <table className="w-full text-sm" aria-label="Background jobs">
            <thead className="border-b bg-muted/40 text-left text-[11px] uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="px-4 py-2.5 font-medium">Job</th>
                <th className="hidden px-3 py-2.5 font-medium sm:table-cell">Every</th>
                <th className="px-3 py-2.5 font-medium">Last run</th>
                <th className="px-3 py-2.5 font-medium">Status</th>
                <th className="hidden px-3 py-2.5 text-right font-medium md:table-cell">Duration</th>
                <th className="hidden px-3 py-2.5 font-medium md:table-cell">Next run</th>
                <th className="px-4 py-2.5 text-right font-medium">Failures</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {jobs.map((j) => {
                const status = STATUS[j.lastStatus] ?? STATUS.never;
                const expanded = !!open[j.name];
                const result = resultText(j.lastResult);
                const expandable = !!j.lastError || !!result;
                return (
                  <React.Fragment key={j.name}>
                    <tr className={cn("align-top", !j.enabled && "opacity-60")} data-testid="job-row" data-status={j.lastStatus}>
                      <td className="px-4 py-3">
                        <button type="button" className="flex items-start gap-1.5 text-left disabled:cursor-default" disabled={!expandable}
                          aria-expanded={expandable ? expanded : undefined} onClick={() => setOpen((o) => ({ ...o, [j.name]: !o[j.name] }))}>
                          {expandable && <ChevronDown className={cn("mt-0.5 size-3.5 shrink-0 text-muted-foreground transition-transform", expanded && "rotate-180")} />}
                          <span className="min-w-0">
                            <span className="block font-mono text-xs font-medium">{j.name}</span>
                            <span className="mt-0.5 block max-w-xs text-xs text-muted-foreground">{j.description}</span>
                            <span className="mt-0.5 block text-xs text-muted-foreground sm:hidden">every {every(j.intervalSeconds)} · next {until(j.nextRunAt)}</span>
                          </span>
                        </button>
                      </td>
                      <td className="hidden whitespace-nowrap px-3 py-3 text-muted-foreground sm:table-cell">{every(j.intervalSeconds)}</td>
                      <td className="whitespace-nowrap px-3 py-3 text-muted-foreground" title={j.lastStartedAt ?? undefined}>
                        {j.lastStartedAt ? formatRelative(j.lastStartedAt) : "—"}
                      </td>
                      <td className="whitespace-nowrap px-3 py-3">
                        <div className="flex flex-wrap gap-1">
                          <Badge variant={status.variant}>{j.running && j.lastStatus !== "running" ? "Running" : status.label}</Badge>
                          {!j.enabled && <Badge variant="secondary">Disabled</Badge>}
                        </div>
                      </td>
                      <td className="hidden whitespace-nowrap px-3 py-3 text-right tabular-nums text-muted-foreground md:table-cell">{duration(j.lastDurationMs)}</td>
                      <td className="hidden whitespace-nowrap px-3 py-3 text-muted-foreground md:table-cell" title={j.nextRunAt ?? undefined}>{j.enabled ? until(j.nextRunAt) : "—"}</td>
                      <td className="whitespace-nowrap px-4 py-3 text-right tabular-nums">
                        <span className={cn(j.consecutiveFailures >= ALERT_AT ? "font-semibold text-destructive" : j.consecutiveFailures ? "text-warning" : "text-muted-foreground")}>
                          {j.failures}<span className="text-muted-foreground"> / {j.runs}</span>
                        </span>
                        {j.consecutiveFailures > 0 && <span className="block text-[11px] text-muted-foreground">{j.consecutiveFailures} in a row</span>}
                      </td>
                    </tr>
                    {expanded && (
                      <tr className="bg-muted/30">
                        <td colSpan={7} className="px-4 py-3 text-xs">
                          {j.lastError && <p className="whitespace-pre-wrap break-words font-mono text-destructive">{j.lastError}</p>}
                          {result && <p className={cn("text-muted-foreground", j.lastError && "mt-1.5")}>Last result: {result}</p>}
                          {j.holder && <p className="mt-1.5 text-muted-foreground">Held by <span className="font-mono">{j.holder}</span></p>}
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
      <p className="text-xs text-muted-foreground">Read-only. Jobs run on their own schedule; a failed run is retried at the next interval. Set <span className="font-mono">JOBS_DISABLED</span> to skip a job.</p>
    </section>
  );
}
