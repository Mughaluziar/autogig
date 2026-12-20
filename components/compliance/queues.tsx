"use client";
import * as React from "react";
import { AlertTriangle, Check, ShieldAlert, Users, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { pct, usd } from "@/lib/capital";
import {
  KIND_LABEL, SEVERITY_VARIANT, ago, useFetch, usePermissions,
  type Approval, type Flag, type StaffCheck,
} from "@/lib/compliance";
import { formatDate } from "@/lib/utils";
import { AssessmentButton, AssistanceDocumentsButton } from "@/components/protection/reviewer-evidence";
import { KeyValues, Loading, NoteDialog, Nothing, UserLink, useStaffAction } from "./common";

// ---------------------------------------------------------------------------------------------------------- approvals
export function ApprovalsPanel({ onChanged }: { onChanged: () => void }) {
  const [status, setStatus] = React.useState("open");
  const { data, loading, refresh } = useFetch<Approval[]>(`/api/compliance/approvals?status=${status}`);
  const [deciding, setDeciding] = React.useState<{ approval: Approval; approve: boolean } | null>(null);
  const { can, userId } = usePermissions();
  const done = () => { refresh(); onChanged(); };
  const { run } = useStaffAction(done);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">
          Money moves only after the required number of <em>different</em> people approve. Nobody decides their own case or
          approves something they requested.
        </p>
        <div className="w-44"><Select aria-label="Show approvals" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="open">Waiting</option><option value="executed">Approved</option>
          <option value="rejected">Rejected</option><option value="expired">Expired</option><option value="failed">Failed</option>
        </Select></div>
      </div>
      {loading && !data ? <Loading /> : !data?.length ? <Nothing>Nothing waiting for a decision.</Nothing> : (
        <ul className="space-y-3">
          {data.map((a) => {
            const mine = a.subject.user_id === userId || (a.requestedBy.kind === "staff" && a.requestedBy.id === userId);
            const already = a.decisions.some((d) => d.by.id === userId && d.decision === "approve");
            const perm = a.kind === "fee_config" ? "finance.configure" : "compliance.approve";
            const highFlags = (a.risk.flags ?? []).filter((f) => f.severity === "high" || f.severity === "critical");
            return (
              <li key={a.id}>
                <Card>
                  <CardContent className="space-y-3 p-4">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="flex flex-wrap items-center gap-2 font-medium">
                          <Badge variant="secondary">{KIND_LABEL[a.kind]}</Badge>
                          <span>{a.summary}</span>
                        </p>
                        <p className="mt-1 text-xs text-muted-foreground">
                          {a.amountCents != null && <>{usd(a.amountCents)} · </>}
                          for <UserLink userId={a.subject.user_id} /> · requested {ago(a.createdAt)}
                          {a.status === "pending" && ` · expires ${formatDate(a.expiresAt)}`}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        {a.risk.grade && <Badge variant={["A", "B"].includes(a.risk.grade) ? "success" : a.risk.grade === "C" ? "default" : "warning"}>
                          Grade {a.risk.grade}{a.risk.score != null && ` · ${a.risk.score}`}</Badge>}
                        <Badge variant={a.awaitingSecond ? "warning" : "outline"} title="Approvals given / needed">
                          <Users className="mr-1 size-3" /> {a.approvalsGiven}/{a.required}
                        </Badge>
                        {a.dualControl === "off" && a.policyRequired === 2 && <Badge variant="destructive">dual control off</Badge>}
                      </div>
                    </div>
                    {highFlags.length > 0 && (
                      <p className="flex flex-wrap items-center gap-1.5 text-xs">
                        <ShieldAlert className="size-3.5 text-destructive" />
                        {highFlags.map((f) => <Badge key={f.id ?? f.rule} variant={SEVERITY_VARIANT[f.severity]}>{f.title}</Badge>)}
                        <span className="text-muted-foreground">Approving needs a note.</span>
                      </p>
                    )}
                    {a.risk.overrides_platform_evidence && (
                      <p className="flex items-center gap-1.5 text-xs text-warning"><AlertTriangle className="size-3.5" />
                        Pays a claim the platform didn&apos;t report as a loss: two approvers needed.</p>
                    )}
                    <ReviewerEvidence approval={a} />
                    <ApprovalContext approval={a} />
                    {a.decisions.length > 0 && (
                      <ul className="space-y-0.5 text-xs text-muted-foreground">
                        {a.decisions.map((d, i) => (
                          <li key={i}>{d.decision === "approve" ? "✓ Approved" : "✕ Rejected"} by {d.by.email} {ago(d.at)}{d.note && `: ${d.note}`}</li>
                        ))}
                      </ul>
                    )}
                    {a.executionError && <p className="text-xs text-destructive">{a.executionError}</p>}
                    {a.status === "pending" && can(perm) && (
                      <div className="flex flex-wrap items-center gap-2">
                        <Button size="sm" disabled={mine || already} onClick={() => setDeciding({ approval: a, approve: true })}>
                          <Check /> {a.approvalsGiven ? "Give second approval" : "Approve"}
                        </Button>
                        <Button size="sm" variant="outline" disabled={mine} onClick={() => setDeciding({ approval: a, approve: false })}>
                          <X /> Reject
                        </Button>
                        {(mine || already) && <span className="text-xs text-muted-foreground">
                          {mine ? "Your own case or request: someone else decides it." : "You've approved; a different person gives the second approval."}
                        </span>}
                      </div>
                    )}
                  </CardContent>
                </Card>
              </li>
            );
          })}
        </ul>
      )}
      {deciding && (
        <NoteDialog title={deciding.approve ? "Approve" : "Reject"} confirm={deciding.approve ? "Approve" : "Reject"}
          destructive={!deciding.approve}
          requireNote={!deciding.approve || (deciding.approval.risk.flags ?? []).some((f) => ["high", "critical"].includes(f.severity))}
          description={deciding.approval.summary} onClose={() => setDeciding(null)}
          onSubmit={async (note) => {
            const ok = await run<Approval>(`/api/compliance/approvals/${encodeURIComponent(deciding.approval.id)}/decision`,
              { approve: deciding.approve, note }, (a) => a.status === "failed"
                ? { title: "Approved, but it couldn't be carried out", description: a.executionError, ok: false }
                : a.status === "executed" ? { title: "Approved and carried out", ok: true }
                : a.status === "rejected" ? { title: "Rejected", ok: true }
                : { title: "First approval recorded", description: "A different person gives the second approval.", ok: true });
            if (ok) setDeciding(null);
          }} />
      )}
    </div>
  );
}

/** Protection approvals carry evidence the reviewer opens in place: the advance assessment, or the grant's documents. */
function ReviewerEvidence({ approval: a }: { approval: Approval }) {
  const assessmentId = a.kind === "income_bridge" && typeof a.context?.assessment_id === "string" ? a.context.assessment_id : "";
  const applicationId = a.kind === "assistance_grant" && a.subject.type === "assistance_application" ? a.subject.id : "";
  if (!assessmentId && !applicationId) return null;
  return (
    <div className="flex flex-wrap items-center gap-2">
      {assessmentId && <AssessmentButton assessmentId={assessmentId} />}
      {applicationId && <AssistanceDocumentsButton applicationId={applicationId} />}
      {a.kind === "assistance_grant" && typeof a.context?.description === "string" && (
        <p className="min-w-0 flex-1 text-xs text-muted-foreground">Member&apos;s account: {a.context.description}</p>
      )}
    </div>
  );
}

function ApprovalContext({ approval: a }: { approval: Approval }) {
  const ctx = a.context ?? {};
  return (
    <details className="rounded-md border px-3 py-2 text-xs">
      <summary className="cursor-pointer font-medium">Evidence and context</summary>
      <div className="mt-2 grid gap-3 md:grid-cols-2">
        {a.risk.factors && (
          <div>
            <p className="mb-1 font-medium">Risk score</p>
            <ul className="space-y-0.5">{a.risk.factors.map((f) => (
              <li key={f.code} className="flex justify-between gap-2"><span className="text-muted-foreground">{f.label}</span>
                <span className="tabular-nums">{f.points > 0 ? `+${f.points}` : f.points}</span></li>))}</ul>
          </div>
        )}
        {ctx.order_evidence && (<div><p className="mb-1 font-medium">What the platform API reported</p><KeyValues data={ctx.order_evidence} /></div>)}
        {ctx.loss_event && (<div><p className="mb-1 font-medium">Loss reported</p><KeyValues data={ctx.loss_event} /></div>)}
        {ctx.changes && (
          <div className="md:col-span-2">
            <p className="mb-1 font-medium">Configuration changes</p>
            <ul className="space-y-0.5">{(ctx.changes as { path: string; before: unknown; after: unknown }[]).map((c) => (
              <li key={c.path}><code>{c.path}</code>: {fmt(c.path, c.before)} → <strong>{fmt(c.path, c.after)}</strong></li>))}</ul>
          </div>
        )}
        {typeof ctx.narrative?.text === "string" && <p className="md:col-span-2 text-muted-foreground">Assessment narrative: {ctx.narrative.text}</p>}
        {ctx.reasons?.length > 0 && <p className="md:col-span-2 text-muted-foreground">Why it needs review: {ctx.reasons.join(" ")}</p>}
        {ctx.reason && <p className="md:col-span-2 text-muted-foreground">{ctx.reason}</p>}
        {ctx.note && <p className="md:col-span-2 text-muted-foreground">Resolver&apos;s note: {ctx.note}</p>}
      </div>
    </details>
  );
}

function fmt(path: string, value: unknown) {
  if (typeof value !== "number") return JSON.stringify(value);
  if (path.endsWith("_bps")) return pct(value);
  if (path.endsWith("_cents")) return usd(value);
  return String(value);
}

// ------------------------------------------------------------------------------------------------------ verifications
export function VerificationsPanel({ onChanged }: { onChanged: () => void }) {
  const [status, setStatus] = React.useState("in_review");
  const [type, setType] = React.useState("");
  const { data, loading, refresh } = useFetch<StaffCheck[]>(`/api/compliance/verifications?status=${status}${type ? `&type=${type}` : ""}`);
  const [deciding, setDeciding] = React.useState<{ check: StaffCheck; decision: "pass" | "fail" | "needs_info" } | null>(null);
  const { can, userId } = usePermissions();
  const { run } = useStaffAction(() => { refresh(); onChanged(); });
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <div className="w-44"><Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="in_review">Waiting for review</option><option value="pending">With the provider</option>
          <option value="passed">Passed</option><option value="failed">Failed</option><option value="needs_info">Needs info</option>
          <option value="all">All</option>
        </Select></div>
        <div className="w-44"><Select aria-label="Check type" value={type} onChange={(e) => setType(e.target.value)}>
          <option value="">Every check</option><option value="identity">Identity</option><option value="background">Background</option>
          <option value="credit">Credit</option><option value="bank_account">Bank account</option><option value="income">Income</option>
        </Select></div>
      </div>
      {loading && !data ? <Loading /> : !data?.length ? <Nothing>No checks here.</Nothing> : (
        <ul className="divide-y rounded-lg border">
          {data.map((c) => (
            <li key={c.id} className="flex flex-col gap-2 p-3 md:flex-row md:items-start md:justify-between">
              <div className="min-w-0 space-y-1">
                <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                  <Badge variant="secondary">{c.type.replace("_", " ")}</Badge>
                  <UserLink userId={c.userId} /> <span className="text-xs text-muted-foreground">{c.method.replace("_", " ")} · {c.provider} · {ago(c.createdAt)}</span>
                  {c.legacy && <Badge variant="outline">operator form</Badge>}
                </p>
                <KeyValues data={c.input} />
                {c.result?.reasons && <p className="text-xs text-warning">{c.result.reasons.join(" ")}</p>}
                {c.review && <p className="text-xs text-muted-foreground">Reviewed by {c.review.by}: {c.review.note}</p>}
              </div>
              {c.status === "in_review" && can("compliance.review") && c.userId !== userId && (
                <div className="flex shrink-0 flex-wrap gap-2">
                  <Button size="sm" onClick={() => setDeciding({ check: c, decision: "pass" })}>Pass</Button>
                  <Button size="sm" variant="outline" onClick={() => setDeciding({ check: c, decision: "fail" })}>Fail</Button>
                  {!c.legacy && <Button size="sm" variant="ghost" onClick={() => setDeciding({ check: c, decision: "needs_info" })}>Needs info</Button>}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {deciding && (
        <NoteDialog title={`${{ pass: "Pass", fail: "Fail", needs_info: "Ask for more information on" }[deciding.decision]} this ${deciding.check.type.replace("_", " ")} check`}
          confirm={{ pass: "Pass", fail: "Fail", needs_info: "Ask for more" }[deciding.decision]} destructive={deciding.decision === "fail"}
          requireNote minNote={5} onClose={() => setDeciding(null)}
          onSubmit={async (note) => {
            const ok = await run(`/api/compliance/verifications/${encodeURIComponent(deciding.check.id)}/review`,
              { decision: deciding.decision, note }, "Review recorded");
            if (ok) setDeciding(null);
          }} />
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------------------- flags
const FLAG_ACTIONS: Record<string, { label: string; note: boolean; destructive?: boolean }> = {
  acknowledge: { label: "Acknowledge", note: false }, escalate: { label: "Escalate", note: true },
  resolve: { label: "Resolve", note: true }, dismiss: { label: "Dismiss", note: true, destructive: true },
  reopen: { label: "Reopen", note: false },
};

export function FlagsPanel({ onChanged }: { onChanged: () => void }) {
  const [status, setStatus] = React.useState("open");
  const [severity, setSeverity] = React.useState("");
  const { data, loading, refresh } = useFetch<Flag[]>(`/api/compliance/flags?status=${status}${severity ? `&severity=${severity}` : ""}`);
  const [acting, setActing] = React.useState<{ flag: Flag; action: string } | null>(null);
  const { can, userId } = usePermissions();
  const { run } = useStaffAction(() => { refresh(); onChanged(); });
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <div className="w-44"><Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="open">Open</option><option value="resolved">Resolved</option><option value="dismissed">Dismissed</option>
        </Select></div>
        <div className="w-44"><Select aria-label="Severity" value={severity} onChange={(e) => setSeverity(e.target.value)}>
          <option value="">Any severity</option><option value="critical">Critical</option><option value="high">High</option>
          <option value="medium">Medium</option><option value="low">Low</option>
        </Select></div>
      </div>
      <p className="text-xs text-muted-foreground">
        Critical flags block new early payments and cover for that person. High flags send them to manual review and make
        approvers write a note. Medium flags raise the risk score.
      </p>
      {loading && !data ? <Loading /> : !data?.length ? <Nothing>No flags.</Nothing> : (
        <ul className="divide-y rounded-lg border">
          {data.map((f) => (
            <li key={f.id} className="flex flex-col gap-2 p-3 md:flex-row md:items-start md:justify-between">
              <div className="min-w-0 space-y-1">
                <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                  <Badge variant={SEVERITY_VARIANT[f.severity]}>{f.severity}</Badge> {f.title}
                  {f.occurrences > 1 && <Badge variant="outline">×{f.occurrences}</Badge>}
                  {f.status !== "open" && <Badge variant="secondary">{f.status}</Badge>}
                </p>
                <p className="text-xs text-muted-foreground">
                  <code>{f.rule}</code> · {f.userId ? <UserLink userId={f.userId} /> : f.subject.id} · first {ago(f.firstSeen)}, last {ago(f.lastSeen)}
                </p>
                <KeyValues data={f.detail} />
                {f.history?.length ? <p className="text-xs text-muted-foreground">{f.history.map((h) => `${h.action} by ${h.by}${h.note ? `: ${h.note}` : ""}`).join(" · ")}</p> : null}
              </div>
              {can("compliance.review") && f.userId !== userId && (
                <div className="flex shrink-0 flex-wrap gap-1.5">
                  {(f.status === "resolved" || f.status === "dismissed" ? ["reopen"] :
                    ["acknowledge", "escalate", "resolve", "dismiss"].filter((a) => !(a === "acknowledge" && f.status !== "open"))).map((a) => (
                    <Button key={a} size="sm" variant={a === "resolve" ? "default" : "outline"} onClick={() => setActing({ flag: f, action: a })}>
                      {FLAG_ACTIONS[a].label}
                    </Button>
                  ))}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {acting && (
        <NoteDialog title={`${FLAG_ACTIONS[acting.action].label}: ${acting.flag.title}`} confirm={FLAG_ACTIONS[acting.action].label}
          destructive={FLAG_ACTIONS[acting.action].destructive} requireNote={FLAG_ACTIONS[acting.action].note}
          onClose={() => setActing(null)}
          onSubmit={async (note) => {
            const ok = await run(`/api/compliance/flags/${encodeURIComponent(acting.flag.id)}`, { action: acting.action, note }, "Flag updated");
            if (ok) setActing(null);
          }} />
      )}
    </div>
  );
}
