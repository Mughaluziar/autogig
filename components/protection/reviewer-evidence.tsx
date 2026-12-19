"use client";
/**
 * What a reviewer needs to see before deciding a Safety Net advance or an assistance grant: the rules-based assessment the
 * application was made with, and the member's supporting files. Both open on request only, because opening them is
 * recorded in the audit log (advance.assessment_viewed, assistance.document_viewed). Reading needs protection.view.
 */
import * as React from "react";
import { FileText, Paperclip, ScrollText } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { apiUrl } from "@/lib/api";
import { pct, usd } from "@/lib/capital";
import {
  BASE, adminDocumentUrl, day, fileSize, useProtectionGet, type ReviewerAssessment, type SupportingDocument,
} from "@/lib/protection";
import { useProtectionStaff } from "./common";

const SIGNAL_VARIANT = { low: "secondary", medium: "warning", high: "destructive", critical: "destructive" } as const;

/** A list of supporting files with download links. Downloads go through the staff endpoint, which audits each one. */
export function DocumentList({ documents, empty = "No files attached." }: { documents: SupportingDocument[]; empty?: string }) {
  if (documents.length === 0) return <p className="text-sm text-muted-foreground">{empty}</p>;
  return (
    <ul className="divide-y rounded-lg border text-sm" data-testid="supporting-documents">
      {documents.map((d) => (
        <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
          <span className="flex min-w-0 items-center gap-2">
            <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
            <a className="truncate font-medium text-primary underline-offset-4 hover:underline" href={apiUrl(adminDocumentUrl(d.id))} download>
              {d.label}
            </a>
          </span>
          <span className="flex items-center gap-2 text-xs text-muted-foreground tabular-nums">
            {d.ext.toUpperCase()} · {fileSize(d.size)} · {day(d.createdAt)}
            {d.encrypted && <Badge variant="secondary">Encrypted</Badge>}
          </span>
        </li>
      ))}
    </ul>
  );
}

function NeedsView() {
  return <p className="text-sm text-muted-foreground">Opening these needs the protection.view permission (Benefits operations or Auditor role).</p>;
}

/** "Supporting documents" button for an assistance grant approval: lists the request's files in a dialog. */
export function AssistanceDocumentsButton({ applicationId }: { applicationId: string }) {
  const [open, setOpen] = React.useState(false);
  return (
    <>
      <Button size="sm" variant="outline" onClick={() => setOpen(true)} data-testid="open-assistance-documents">
        <Paperclip /> Supporting documents
      </Button>
      {open && (
        <Dialog open onOpenChange={setOpen}>
          <DialogHeader>
            <DialogTitle>Supporting documents</DialogTitle>
            <DialogDescription>Files the member attached to this assistance request. Each download is recorded in the audit log.</DialogDescription>
          </DialogHeader>
          <AssistanceDocuments applicationId={applicationId} />
        </Dialog>
      )}
    </>
  );
}

function AssistanceDocuments({ applicationId }: { applicationId: string }) {
  const staff = useProtectionStaff();
  const docs = useProtectionGet<SupportingDocument[]>(staff.view ? `${BASE}/admin/assistance/${encodeURIComponent(applicationId)}/documents` : null);
  if (!staff.view) return <NeedsView />;
  if (!docs.loaded) return <p role="status" className="text-sm text-muted-foreground">Loading files…</p>;
  if (!docs.data) return <ErrorRetry status={docs.status} retry={docs.refresh} what="the files" />;
  return <DocumentList documents={docs.data} empty="The member didn't attach any files." />;
}

function ErrorRetry({ status, retry, what }: { status: number; retry: () => void; what: string }) {
  return (
    <div role="alert" className="space-y-2 text-sm">
      <p>{status === 403 ? `You don't have access to ${what}.` : status === 404 ? `${what[0].toUpperCase()}${what.slice(1)} weren't found.` : `${what[0].toUpperCase()}${what.slice(1)} could not be loaded.`}</p>
      {status !== 403 && status !== 404 && <Button size="sm" variant="outline" onClick={retry}>Try again</Button>}
    </div>
  );
}

/** "Assessment" button for a Safety Net advance approval: the ranking, signals, limit basis and the reviewer narrative. */
export function AssessmentButton({ assessmentId }: { assessmentId: string }) {
  const [open, setOpen] = React.useState(false);
  return (
    <>
      <Button size="sm" variant="outline" onClick={() => setOpen(true)} data-testid="open-advance-assessment">
        <ScrollText /> Assessment
      </Button>
      {open && (
        <Dialog open onOpenChange={setOpen}>
          <DialogHeader>
            <DialogTitle>Safety Net assessment</DialogTitle>
            <DialogDescription>The rules decided the tier and limit; the narrative only explains them. Opening this is recorded in the audit log.</DialogDescription>
          </DialogHeader>
          <AssessmentDetail assessmentId={assessmentId} />
        </Dialog>
      )}
    </>
  );
}

function AssessmentDetail({ assessmentId }: { assessmentId: string }) {
  const staff = useProtectionStaff();
  const res = useProtectionGet<ReviewerAssessment>(staff.view ? `${BASE}/admin/advances/assessments/${encodeURIComponent(assessmentId)}` : null);
  if (!staff.view) return <NeedsView />;
  if (!res.loaded) return <p role="status" className="text-sm text-muted-foreground">Loading the assessment…</p>;
  if (!res.data) return <ErrorRetry status={res.status} retry={res.refresh} what="the assessment" />;
  const a = res.data;
  const summary = Object.entries(a.summary ?? {}).filter(([, v]) => v !== null && v !== "");
  const excluded = Object.entries(a.excluded ?? {}).filter(([, v]) => Number(v) > 0);
  return (
    <div className="space-y-4 text-sm" data-testid="advance-assessment">
      <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-border sm:grid-cols-4">
        {[["Tier", a.tier], ["Points", String(a.points)], ["Limit", usd(a.limitCents)], ["Fee", pct(a.feeBps)]].map(([label, value]) => (
          <div key={label} className="bg-card px-3 py-2">
            <dt className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">{label}</dt>
            <dd className="font-semibold tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      {a.narrative?.text && (
        <div className="rounded-lg border bg-muted/40 px-3 py-2.5">
          <p className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">
            Narrative · {a.narrative.source === "model" ? "written by the model from aggregates" : "template"}
          </p>
          <p>{a.narrative.text}</p>
        </div>
      )}
      <section>
        <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Ranking</h3>
        <ul className="divide-y rounded-lg border">
          {a.components.map((c) => (
            <li key={c.code} className="flex items-start justify-between gap-3 px-3 py-2">
              <span className="min-w-0"><span className="font-medium">{c.label}</span><span className="block text-xs text-muted-foreground">{c.reason}</span></span>
              <span className="shrink-0 tabular-nums">{c.points}/{c.max}</span>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Signals</h3>
        {a.signals.length === 0 ? <p className="text-muted-foreground">None.</p> : (
          <ul className="divide-y rounded-lg border">
            {a.signals.map((s) => (
              <li key={s.code} className="flex items-start justify-between gap-3 px-3 py-2">
                <span className="min-w-0"><span className="font-medium">{s.label}</span><span className="block text-xs text-muted-foreground">{s.detail}</span></span>
                <Badge variant={SIGNAL_VARIANT[s.severity] ?? "secondary"}>{s.severity}</Badge>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="grid gap-4 sm:grid-cols-2">
        <div>
          <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Limit basis</h3>
          <dl className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 text-xs">
            {Object.entries(a.limitBasis ?? {}).map(([k, v]) => (
              <React.Fragment key={k}>
                <dt className="text-muted-foreground">{label(k)}</dt>
                <dd className="text-right tabular-nums">{/bps$/i.test(k) ? pct(v) : usd(v)}</dd>
              </React.Fragment>
            ))}
          </dl>
        </div>
        <div>
          <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Verified earnings</h3>
          <dl className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 text-xs">
            {summary.map(([k, v]) => (
              <React.Fragment key={k}>
                <dt className="text-muted-foreground">{label(k)}</dt>
                <dd className="text-right tabular-nums">{typeof v === "number" && /cents$/i.test(k) ? usd(v) : typeof v === "number" && /bps$/i.test(k) ? pct(v) : String(v)}</dd>
              </React.Fragment>
            ))}
          </dl>
        </div>
      </section>
      {excluded.length > 0 && (
        <p className="text-xs text-muted-foreground">
          Left out of income: {excluded.map(([k, v]) => `${label(k)} ${usd(Number(v))}`).join(" · ")}
        </p>
      )}
      <p className="text-xs text-muted-foreground">Verification level {a.verificationLevel} · assessed {day(a.createdAt)}</p>
    </div>
  );
}

/** "avgMonthly12Cents" / "by_income_cents" -> "Avg monthly 12". */
function label(key: string): string {
  const words = key.replace(/_?(cents|bps)$/i, "").replace(/Cents$|Bps$/, "").replace(/_/g, " ").replace(/([a-z])([A-Z0-9])/g, "$1 $2").trim().toLowerCase();
  return words ? words[0].toUpperCase() + words.slice(1) : key;
}
