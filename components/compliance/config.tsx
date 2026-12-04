"use client";
import * as React from "react";
import { Loader2, Pencil } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { apiCall } from "@/lib/api";
import { PERIL_LABELS, describeError, pct, usd, type ApiDetail } from "@/lib/capital";
import { ago, useFetch, usePermissions, type ConfigView, type FinanceConfig } from "@/lib/compliance";
import { formatDate } from "@/lib/utils";
import { Loading, Nothing, useStaffAction } from "./common";

const TIERS = ["basic", "full", "high_risk"] as const;
const GRADES = ["A", "B", "C", "D"] as const;
const PERILS = ["cancelled", "refunded"];

export function ConfigPanel({ onChanged }: { onChanged: () => void }) {
  const { data, loading, refresh } = useFetch<ConfigView>("/api/compliance/config");
  const { can, userId } = usePermissions();
  const [editing, setEditing] = React.useState(false);
  const { busy, run } = useStaffAction(() => { refresh(); onChanged(); });
  if (loading && !data) return <Loading />;
  if (!data) return <Nothing>Couldn&apos;t load the configuration.</Nothing>;
  const cfg = data.active.config;
  const bands = (data.bounds.tier_bps ?? {}) as Record<string, [number, number]>;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge variant="warning">Provisional terms</Badge>
        <span className="text-muted-foreground">
          Version {data.active.number}{data.active.activated_at ? ` · active since ${formatDate(data.active.activated_at)}` : " · built-in default"}
          {data.active.number > 0 && data.active.reason && ` · ${data.active.reason}`}
        </span>
        {can("finance.configure") && !data.proposal && !editing && (
          <Button size="sm" variant="outline" className="ml-auto" onClick={() => setEditing(true)}><Pencil /> Propose a change</Button>
        )}
      </div>
      {data.proposal && (
        <Card className="border-warning/50">
          <CardHeader className="pb-2">
            <CardTitle className="text-base">Waiting for a second person</CardTitle>
            <CardDescription>Proposed by {data.proposal.proposedBy.email} {ago(data.proposal.createdAt)}: {data.proposal.reason}. Approve it in Approvals.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            <ul className="space-y-0.5">{data.proposal.changes.map((c) => (
              <li key={c.path}><code className="text-xs">{c.path}</code>: {show(c.path, c.before)} → <strong>{show(c.path, c.after)}</strong></li>))}</ul>
            {data.proposal.proposedBy.id === userId && (
              <Button size="sm" variant="outline" disabled={busy}
                onClick={() => void run(`/api/compliance/config/proposals/${encodeURIComponent(data.proposal!.id)}/withdraw`, {}, "Proposal withdrawn")}>
                Withdraw proposal
              </Button>
            )}
          </CardContent>
        </Card>
      )}
      {editing ? <ConfigEditor view={data} onCancel={() => setEditing(false)} onSaved={() => { setEditing(false); refresh(); onChanged(); }} /> : (<>
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">Protection tiers</CardTitle>
            <CardDescription>
              Each order&apos;s risk score prices it inside the tier&apos;s band; at or above score {cfg.protection.high_risk_score} an order is
              high-risk and only the High-risk tier is offered. Agreed bands can&apos;t be left: {TIERS.map((t) =>
                `${cfg.protection.tiers[t].label} ${pct(bands[t]?.[0] ?? 0)}–${pct(bands[t]?.[1] ?? 0)}`).join(", ")}.
            </CardDescription>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-muted-foreground"><tr>
                <th className="py-1.5 pr-3">Tier</th><th className="pr-3">Fee band</th><th className="pr-3">Max cover</th>
                <th className="pr-3">Term</th><th className="pr-3">Waiting</th><th>Covers</th></tr></thead>
              <tbody className="divide-y">{TIERS.map((t) => {
                const tier = cfg.protection.tiers[t];
                return (
                  <tr key={t}>
                    <td className="py-2 pr-3 font-medium">{tier.label}</td>
                    <td className="pr-3">{pct(tier.min_bps)}–{pct(tier.max_bps)}</td>
                    <td className="pr-3">{pct(tier.max_cover_bps)} · {usd(tier.max_cover_cents)}</td>
                    <td className="pr-3">{tier.term_days} days</td>
                    <td className="pr-3">{tier.waiting_days ? `${tier.waiting_days} days` : "none"}</td>
                    <td>{tier.perils.map((p) => PERIL_LABELS[p] ?? p).join(", ")}</td>
                  </tr>
                );
              })}</tbody>
            </table>
          </CardContent>
        </Card>
        <div className="grid gap-4 md:grid-cols-2">
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-base">Early payment terms by risk grade</CardTitle>
              <CardDescription>Grade E is never eligible.</CardDescription></CardHeader>
            <CardContent>
              <table className="w-full text-sm"><tbody className="divide-y">{GRADES.map((g) => (
                <tr key={g}><td className="py-1.5 font-medium">Grade {g}</td>
                  <td>{pct(cfg.advance.grades[g].advance_rate_bps)} of the order</td>
                  <td className="text-right">{pct(cfg.advance.grades[g].fee_bps)} fee</td></tr>))}</tbody></table>
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-base">Approval thresholds</CardTitle>
              <CardDescription>{data.dualControl ? "Dual control is on." : "Dual control is OFF (local demo only)."}</CardDescription></CardHeader>
            <CardContent className="space-y-1 text-sm">
              <p>Automatic approval for grade A/B early payments up to {usd(cfg.approvals.advance_auto_max_cents)}</p>
              <p>Two approvers for early payments over {usd(cfg.approvals.advance_dual_over_cents)}</p>
              <p>Two approvers for claims over {usd(cfg.approvals.claim_dual_over_cents)}</p>
              <p>Requests expire after {cfg.approvals.ttl_hours} hours</p>
            </CardContent>
          </Card>
        </div>
      </>)}
    </div>
  );
}

function show(path: string, value: unknown) {
  if (typeof value !== "number") return JSON.stringify(value);
  if (path.endsWith("_bps")) return pct(value);
  if (path.endsWith("_cents")) return usd(value);
  return String(value);
}

// Inputs are in natural units (percent, dollars); the configuration stores basis points and cents.
const toBps = (v: string) => Math.round(Number(v) * 100);
const toC = (v: string) => Math.round(Number(v) * 100);

function ConfigEditor({ view, onCancel, onSaved }: { view: ConfigView; onCancel: () => void; onSaved: () => void }) {
  const { toast } = useToast();
  const cfg = view.active.config;
  const [form, setForm] = React.useState(() => ({
    highRisk: String(cfg.protection.high_risk_score),
    tiers: Object.fromEntries(TIERS.map((t) => {
      const x = cfg.protection.tiers[t];
      return [t, { min: String(x.min_bps / 100), max: String(x.max_bps / 100), coverPct: String(x.max_cover_bps / 100),
        coverCap: String(x.max_cover_cents / 100), term: String(x.term_days), waiting: String(x.waiting_days), perils: [...x.perils] }];
    })) as Record<(typeof TIERS)[number], { min: string; max: string; coverPct: string; coverCap: string; term: string; waiting: string; perils: string[] }>,
    grades: Object.fromEntries(GRADES.map((g) => [g, { rate: String(cfg.advance.grades[g].advance_rate_bps / 100),
      fee: String(cfg.advance.grades[g].fee_bps / 100) }])) as Record<(typeof GRADES)[number], { rate: string; fee: string }>,
    autoMax: String(cfg.approvals.advance_auto_max_cents / 100), advDual: String(cfg.approvals.advance_dual_over_cents / 100),
    claimDual: String(cfg.approvals.claim_dual_over_cents / 100), ttl: String(cfg.approvals.ttl_hours),
  }));
  const [reason, setReason] = React.useState("");
  const [problems, setProblems] = React.useState<string[]>([]);
  const [busy, setBusy] = React.useState(false);
  const setTier = (t: (typeof TIERS)[number], key: string, value: string | string[]) =>
    setForm((f) => ({ ...f, tiers: { ...f.tiers, [t]: { ...f.tiers[t], [key]: value } } }));
  const build = (): FinanceConfig => ({
    protection: {
      high_risk_score: Number(form.highRisk),
      tiers: Object.fromEntries(TIERS.map((t) => [t, {
        label: cfg.protection.tiers[t].label, min_bps: toBps(form.tiers[t].min), max_bps: toBps(form.tiers[t].max),
        max_cover_bps: toBps(form.tiers[t].coverPct), max_cover_cents: toC(form.tiers[t].coverCap),
        term_days: Number(form.tiers[t].term), waiting_days: Number(form.tiers[t].waiting), perils: form.tiers[t].perils,
      }])) as FinanceConfig["protection"]["tiers"],
    },
    advance: { grades: Object.fromEntries(GRADES.map((g) => [g, { advance_rate_bps: toBps(form.grades[g].rate),
      fee_bps: toBps(form.grades[g].fee) }])) as FinanceConfig["advance"]["grades"] },
    approvals: { advance_auto_max_cents: toC(form.autoMax), advance_dual_over_cents: toC(form.advDual),
      claim_dual_over_cents: toC(form.claimDual), ttl_hours: Number(form.ttl) },
  });
  const submit = async () => {
    setBusy(true);
    const res = await apiCall<ApiDetail>("/api/compliance/config/proposals", { config: build(), reason });
    setBusy(false);
    if (!res || res.status >= 400) {
      setProblems(res?.data?.problems ?? []);
      return toast({ title: "Not proposed", description: res?.data?.detail ?? "Can't reach the server." });
    }
    toast({ title: "Change proposed", description: "A second person with Finance admin rights approves it in Approvals.", variant: "success" });
    onSaved();
  };
  const num = (id: string, label: string, value: string, onChange: (v: string) => void, suffix?: string) => (
    <div className="space-y-1">
      <Label htmlFor={id} className="text-xs">{label}</Label>
      <div className="flex items-center gap-1">
        <Input id={id} inputMode="decimal" className="h-9" value={value} onChange={(e) => onChange(e.target.value)} />
        {suffix && <span className="text-xs text-muted-foreground">{suffix}</span>}
      </div>
    </div>
  );
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base">Propose a configuration change</CardTitle>
        <CardDescription>Nothing changes until a different Finance admin approves it. Sold cover and agreed early payments keep their terms.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {TIERS.map((t) => (
          <fieldset key={t} className="grid gap-3 rounded-lg border p-3 sm:grid-cols-3 lg:grid-cols-6">
            <legend className="px-1 text-sm font-medium">{cfg.protection.tiers[t].label}</legend>
            {num(`${t}-min`, "Fee from", form.tiers[t].min, (v) => setTier(t, "min", v), "%")}
            {num(`${t}-max`, "Fee to", form.tiers[t].max, (v) => setTier(t, "max", v), "%")}
            {num(`${t}-cover`, "Max cover", form.tiers[t].coverPct, (v) => setTier(t, "coverPct", v), "%")}
            {num(`${t}-cap`, "Cover cap", form.tiers[t].coverCap, (v) => setTier(t, "coverCap", v), "$")}
            {num(`${t}-term`, "Term", form.tiers[t].term, (v) => setTier(t, "term", v), "days")}
            {num(`${t}-wait`, "Waiting", form.tiers[t].waiting, (v) => setTier(t, "waiting", v), "days")}
            <div className="flex flex-wrap gap-4 sm:col-span-3 lg:col-span-6">
              {PERILS.map((p) => (
                <label key={p} className="flex items-center gap-2 text-sm">
                  <Checkbox checked={form.tiers[t].perils.includes(p)} onCheckedChange={(on) =>
                    setTier(t, "perils", on ? [...form.tiers[t].perils, p] : form.tiers[t].perils.filter((x) => x !== p))} />
                  {PERIL_LABELS[p]}
                </label>
              ))}
            </div>
          </fieldset>
        ))}
        <div className="grid gap-3 sm:grid-cols-3">
          {num("high-risk", "High-risk at score", form.highRisk, (v) => setForm((f) => ({ ...f, highRisk: v })))}
        </div>
        <fieldset className="grid gap-3 rounded-lg border p-3 sm:grid-cols-4">
          <legend className="px-1 text-sm font-medium">Early payment by grade</legend>
          {GRADES.map((g) => (
            <div key={g} className="grid grid-cols-2 gap-2">
              {num(`g${g}-rate`, `${g} advance`, form.grades[g].rate, (v) => setForm((f) => ({ ...f, grades: { ...f.grades, [g]: { ...f.grades[g], rate: v } } })), "%")}
              {num(`g${g}-fee`, `${g} fee`, form.grades[g].fee, (v) => setForm((f) => ({ ...f, grades: { ...f.grades, [g]: { ...f.grades[g], fee: v } } })), "%")}
            </div>
          ))}
        </fieldset>
        <fieldset className="grid gap-3 rounded-lg border p-3 sm:grid-cols-4">
          <legend className="px-1 text-sm font-medium">Approvals</legend>
          {num("auto-max", "Automatic up to", form.autoMax, (v) => setForm((f) => ({ ...f, autoMax: v })), "$")}
          {num("adv-dual", "2 approvers over (advance)", form.advDual, (v) => setForm((f) => ({ ...f, advDual: v })), "$")}
          {num("claim-dual", "2 approvers over (claim)", form.claimDual, (v) => setForm((f) => ({ ...f, claimDual: v })), "$")}
          {num("ttl", "Expire after", form.ttl, (v) => setForm((f) => ({ ...f, ttl: v })), "h")}
        </fieldset>
        <div className="space-y-1.5">
          <Label htmlFor="config-reason">Reason (approvers and auditors read this)</Label>
          <Textarea id="config-reason" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
        </div>
        {problems.length > 0 && (
          <ul role="alert" className="list-disc space-y-0.5 rounded-md border border-destructive/40 bg-destructive/10 py-2 pl-8 pr-3 text-sm">
            {problems.map((p) => <li key={p}>{p}</li>)}
          </ul>
        )}
        <div className="flex gap-2">
          <Button disabled={busy || reason.trim().length < 10} onClick={() => void submit()}>{busy && <Loader2 className="animate-spin" />} Propose</Button>
          <Button variant="ghost" onClick={onCancel}>Cancel</Button>
        </div>
      </CardContent>
    </Card>
  );
}
