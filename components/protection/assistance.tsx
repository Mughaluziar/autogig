"use client";
import * as React from "react";
import { Paperclip, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { Stat } from "@/components/credit/common";
import { apiCall } from "@/lib/api";
import { usd } from "@/lib/capital";
import { fileToBase64 } from "@/lib/credit";
import {
  ASSISTANCE_LABELS, ASSISTANCE_MIN_CENTS, BASE, DOC_ACCEPT, DOC_TYPES, MAX_DOCS, MAX_DOC_BYTES, MAX_GRANTS_12M, day, parseCents,
  useProtectionGet, type AssistanceRequest, type AssistanceResponse,
} from "@/lib/protection";
import { BusyButton, ErrorText, Field, Loadable, Note, OFFLINE, Panel, StepLink, describe, useAct, useCenter, useIntentKey } from "./common";

const fileProblem = (f: File) => (f.size === 0 || f.size > MAX_DOC_BYTES || !DOC_TYPES.includes(f.type)
  ? `${f.name}: use a PDF, PNG or JPEG up to ${MAX_DOC_BYTES / (1024 * 1024)} MB.` : "");

/** Upload one supporting file as base64 JSON. Returns an error message, or "" when it was added. */
async function upload(appId: string, file: File): Promise<string> {
  try {
    const res = await apiCall(`${BASE}/assistance/${encodeURIComponent(appId)}/documents`, {
      label: file.name.slice(0, 80), contentBase64: await fileToBase64(file),
    });
    if (!res) return `${file.name}: ${OFFLINE}`;
    return res.status >= 400 ? `${file.name}: ${describe(res.data, res.status)}` : "";
  } catch {
    return `${file.name}: the file could not be read.`;
  }
}

export function AssistanceSection() {
  const { version } = useCenter();
  const res = useProtectionGet<AssistanceResponse>(`${BASE}/assistance`, version);
  return (
    <Loadable resource={res} what="emergency assistance">
      {({ eligibility: e, requests }) => {
        const paid = requests.filter((r) => r.status === "paid").reduce((s, r) => s + r.amountCents, 0);
        return (
          <div className="space-y-5">
            <Note title="Assistance grants are not repaid">
              They come from a limited budget AutoGig sets aside. They are not insurance, a loan or an entitlement: a person reviews each
              request against published rules, and the budget can run out. Grants may have tax consequences for you.
            </Note>
            <div className="grid gap-3 sm:grid-cols-2">
              <Stat label="Assistance grants received" value={usd(paid)} hint="Grants are not repaid." />
              <Stat label="Grants in the last 12 months" value={`${e.grantsPaid12m} of ${MAX_GRANTS_12M}`} hint={`At most ${MAX_GRANTS_12M} grants are paid to a member in 12 months.`} />
            </div>
            <Panel title="Ask for emergency assistance" description="For an urgent expense after a qualifying hardship. If you lost income rather than faced an expense, see Career support and Savings first."
              actions={<Badge variant={e.eligible ? "success" : "secondary"}>{e.eligible ? "You can ask" : "Not available yet"}</Badge>}>
              <div>
                <h4 className="mb-1 text-sm font-semibold">What it can help with</h4>
                <ul className="grid gap-1 text-sm sm:grid-cols-2">
                  {Object.entries(e.kinds).map(([id, k]) => (
                    <li key={id} className="flex justify-between gap-2 rounded-md border px-2.5 py-1.5"><span>{k.label}</span><span className="tabular-nums text-muted-foreground">up to {usd(k.maxCents)}</span></li>
                  ))}
                </ul>
              </div>
              {e.reasons.length > 0 ? (
                <div className="space-y-1 rounded-lg border bg-muted/40 p-3 text-sm">
                  <p className="font-medium">What is needed first</p>
                  <ul className="list-disc space-y-1 pl-5">{e.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                  <StepLink href="#verification">Open verification</StepLink>
                </div>
              ) : <ApplyForm kinds={e.kinds} />}
            </Panel>
            <Panel title="Your requests">
              {requests.length === 0 ? <p className="text-sm text-muted-foreground">No requests yet.</p> : (
                <ul className="space-y-3">{requests.map((r) => <RequestItem key={r.id} request={r} />)}</ul>
              )}
            </Panel>
          </div>
        );
      }}
    </Loadable>
  );
}

function ApplyForm({ kinds }: { kinds: AssistanceResponse["eligibility"]["kinds"] }) {
  const { run, busy, error } = useAct();
  const { refreshAll } = useCenter();
  const [key, renew] = useIntentKey();
  const [uploading, setUploading] = React.useState(false);
  const ids = Object.keys(kinds);
  const [kind, setKind] = React.useState(ids[0] ?? "");
  const [amount, setAmount] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [files, setFiles] = React.useState<File[]>([]);
  const [uploadErrors, setUploadErrors] = React.useState<string[]>([]);
  const [sent, setSent] = React.useState(false);
  const cap = kinds[kind]?.maxCents ?? 0;
  const cents = parseCents(amount);
  const amountOk = cents !== null && cents >= ASSISTANCE_MIN_CENTS && cents <= cap;
  const problems = files.map(fileProblem).filter(Boolean);
  const valid = !!kind && amountOk && description.trim().length >= 20 && problems.length === 0 && files.length <= MAX_DOCS;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setUploadErrors([]);
    setSent(false);
    const res = await run<AssistanceRequest>(`${BASE}/assistance`, { kind, amountCents: cents, description: description.trim(), idempotencyKey: key },
      "POST", { refresh: false });
    if (!res.ok || !res.data) return;
    renew();
    setUploading(true);
    const failed: string[] = [];
    for (const file of files) {
      const problem = await upload(res.data.id, file);
      if (problem) failed.push(problem);
    }
    setUploading(false);
    setUploadErrors(failed);
    refreshAll();
    setSent(true);
    setAmount(""); setDescription(""); setFiles([]);
  };
  return (
    <form onSubmit={(e) => void submit(e)} className="space-y-4" aria-label="Emergency assistance request">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Kind of help" htmlFor="as-kind">
          <Select id="as-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
            {ids.map((id) => <option key={id} value={id}>{kinds[id].label}</option>)}
          </Select>
        </Field>
        <Field label="Amount (USD)" htmlFor="as-amount" hint={`${usd(ASSISTANCE_MIN_CENTS)} to ${usd(cap)}`}>
          <Input id="as-amount" inputMode="decimal" value={amount} aria-describedby="as-amount-hint" aria-invalid={amount !== "" && !amountOk}
            onChange={(e) => setAmount(e.target.value)} required />
        </Field>
      </div>
      <Field label="What happened" htmlFor="as-desc" hint="At least 20 characters. Don't include ID numbers, bank details or other people's health information.">
        <Textarea id="as-desc" rows={3} maxLength={1000} value={description} aria-describedby="as-desc-hint" onChange={(e) => setDescription(e.target.value)} required />
      </Field>
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Supporting documents (optional)</legend>
        <p id="as-files-hint" className="text-xs text-muted-foreground">
          Up to {MAX_DOCS} files, PDF, PNG or JPEG, {MAX_DOC_BYTES / (1024 * 1024)} MB each. Only you and authorised reviewers can open them. This
          is a demo: don't upload real medical, identity or bank documents. You can add files later while the request is in review.
        </p>
        <Input id="as-files" type="file" multiple accept={DOC_ACCEPT} aria-describedby="as-files-hint" aria-label="Choose supporting documents"
          onChange={(e) => setFiles(Array.from(e.target.files ?? []).slice(0, MAX_DOCS + 1))} />
        {files.length > 0 && (
          <ul className="space-y-1 text-sm">
            {files.map((f, i) => (
              <li key={`${f.name}-${i}`} className="flex items-center justify-between gap-2 rounded border px-2 py-1">
                <span className="flex min-w-0 items-center gap-1.5"><Paperclip className="size-3.5 shrink-0" aria-hidden /><span className="truncate">{f.name}</span></span>
                <Button type="button" variant="ghost" size="icon" aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))}><Trash2 /></Button>
              </li>
            ))}
          </ul>
        )}
        {(problems.length > 0 || files.length > MAX_DOCS) && <ErrorText>{files.length > MAX_DOCS ? `At most ${MAX_DOCS} files.` : problems.join(" ")}</ErrorText>}
      </fieldset>
      <ErrorText>{error}</ErrorText>
      {sent && (
        <p role="status" className="text-sm text-success">
          Request sent. A reviewer will look at it.{uploadErrors.length > 0 && <span className="block text-destructive">Some files were not added: {uploadErrors.join(" ")}</span>}
        </p>
      )}
      {uploading && <p role="status" className="text-sm text-muted-foreground">Adding your files…</p>}
      <BusyButton type="submit" busy={busy || uploading} disabled={!valid}>Send request</BusyButton>
    </form>
  );
}

function RequestItem({ request: r }: { request: AssistanceRequest }) {
  const withdraw = useAct();
  const { refreshAll } = useCenter();
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  const inputId = React.useId();
  const label = ASSISTANCE_LABELS[r.status] ?? { label: r.status, variant: "secondary" as const };
  const waiting = r.status === "submitted";
  const add = async (file: File) => {
    const problem = fileProblem(file);
    if (problem) return setError(problem);
    setBusy(true);
    setError(await upload(r.id, file));
    setBusy(false);
    refreshAll();
  };
  return (
    <li className="space-y-2 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-medium">{r.kindLabel} · {usd(r.amountCents)}</p>
          <p className="text-muted-foreground">{day(r.createdAt)} · {r.documents} document{r.documents === 1 ? "" : "s"} attached</p>
        </div>
        <Badge variant={label.variant}>{label.label}</Badge>
      </div>
      <p className="text-muted-foreground">{r.description}</p>
      {r.decisionNote && <p>Reviewer's note: {r.decisionNote}</p>}
      {waiting && (
        <div className="flex flex-wrap items-end gap-3 border-t pt-2">
          {r.documents < MAX_DOCS && (
            <div className="space-y-1">
              <label htmlFor={inputId} className="text-xs font-medium">Add a supporting file</label>
              <Input id={inputId} type="file" accept={DOC_ACCEPT} disabled={busy} className="max-w-xs" onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file) void add(file);
              }} />
            </div>
          )}
          <BusyButton size="sm" variant="ghost" busy={withdraw.busy} onClick={() => void withdraw.run(`${BASE}/assistance/${encodeURIComponent(r.id)}/withdraw`)}>
            Withdraw request
          </BusyButton>
        </div>
      )}
      {busy && <p role="status" className="text-xs text-muted-foreground">Adding the file…</p>}
      <ErrorText>{error || withdraw.error}</ErrorText>
    </li>
  );
}
