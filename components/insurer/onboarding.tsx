"use client";
import * as React from "react";
import Link from "next/link";
import { CheckCircle2, Circle, Clock, ShieldAlert, Upload } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { fileToBase64 } from "@/lib/credit";
import { PROVIDER_STATUS, INSURER, dateOf, label, useDo, useGet } from "@/lib/insurer";

export type Provider = {
  id: string; legalName: string; country: string; licenseNumber: string; licenseAuthority: string; contactName: string; contactEmail: string;
  website?: string; description?: string; status: string; statusReason?: string;
};
type Doc = { id: string; kind: string; label: string; status: string; note?: string; createdAt?: string };
export type Me = { provider: Provider | null; documents: Doc[]; canPublish: boolean };

export function useMe(version = 0) { return useGet<Me>(`${INSURER}/me`, version); }

const KINDS = ["license", "registration", "authority_letter", "other"];

export function InsurerOverview() {
  const [version, setVersion] = React.useState(0);
  const me = useMe(version);
  const refresh = () => setVersion((v) => v + 1);
  if (!me.loaded) return <p role="status" className="py-10 text-center text-sm text-muted-foreground">Loading…</p>;
  if (!me.data) return <p role="alert" className="rounded-lg border p-4 text-sm">The partner portal could not be loaded. <Button size="sm" variant="outline" onClick={me.refresh}>Try again</Button></p>;
  const { provider, documents, canPublish } = me.data;
  const licenseDoc = documents.some((d) => d.kind === "license");
  const steps = [
    { done: !!provider, text: "Company information" },
    { done: licenseDoc, text: "Licence and verification documents" },
    { done: provider?.status === "approved", text: "Staff review and verification" },
  ];
  return (
    <div className="space-y-6">
      <section className="panel aurora relative overflow-hidden rounded-3xl p-5 sm:p-6">
        <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Insurance partner onboarding</p>
        <h1 className="mt-1 text-2xl font-bold tracking-tight">{provider ? provider.legalName : "Welcome to AutoGig"}</h1>
        <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
          <Badge variant={provider?.status === "approved" ? "success" : provider?.status === "rejected" || provider?.status === "suspended" ? "destructive" : "warning"}>
            {PROVIDER_STATUS[provider?.status ?? "draft"] ?? label(provider?.status ?? "draft")}
          </Badge>
          <span className="text-muted-foreground">{canPublish ? "You can publish approved products." : "Publishing and customer data are locked until staff approve your company."}</span>
        </div>
        <ol className="mt-4 grid gap-2 sm:grid-cols-3">
          {steps.map((s, i) => (
            <li key={s.text} className="flex items-center gap-2 rounded-xl border bg-background/60 px-3 py-2 text-sm">
              {s.done ? <CheckCircle2 className="size-4 text-emerald-500" /> : i === steps.findIndex((x) => !x.done) ? <Clock className="size-4 text-primary" /> : <Circle className="size-4 text-muted-foreground" />}
              {s.text}
            </li>
          ))}
        </ol>
      </section>
      {provider?.statusReason && (provider.status === "rejected" || provider.status === "suspended") && (
        <p role="alert" className="flex gap-2 rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm"><ShieldAlert className="mt-0.5 size-4 shrink-0 text-destructive" />Reviewer note: {provider.statusReason}</p>
      )}
      {!canPublish && (
        <p role="note" className="rounded-lg border border-warning/40 bg-warning/10 p-3 text-sm">
          Until your company is verified you can draft products, but you cannot publish them, and you will not see applications or any customer information.
        </p>
      )}
      <ProfileForm provider={provider} onSaved={refresh} />
      {provider && <Documents docs={documents} onChange={refresh} />}
      {canPublish && <p className="text-sm">Next: <Link className="font-medium text-primary underline-offset-4 hover:underline" href="/insurer/products">manage your products</Link>.</p>}
    </div>
  );
}

function ProfileForm({ provider, onSaved }: { provider: Provider | null; onSaved: () => void }) {
  const act = useDo();
  const [saved, setSaved] = React.useState(false);
  const [f, setF] = React.useState({
    legalName: provider?.legalName ?? "", country: provider?.country ?? "", licenseNumber: provider?.licenseNumber ?? "", licenseAuthority: provider?.licenseAuthority ?? "",
    contactName: provider?.contactName ?? "", contactEmail: provider?.contactEmail ?? "", website: provider?.website ?? "", description: provider?.description ?? "",
  });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => { setSaved(false); setF((s) => ({ ...s, [k]: e.target.value })); };
  const ok = f.legalName && /^[A-Za-z]{2}$/.test(f.country) && f.licenseNumber && f.licenseAuthority && f.contactName && f.contactEmail.includes("@");
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const r = await act.run(`${INSURER}/profile`, { ...f, country: f.country.toUpperCase(), website: f.website || undefined, description: f.description || undefined }, "PUT");
    if (r.ok) { setSaved(true); onSaved(); }
  };
  const input = (k: keyof typeof f, text: string, extra: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <div className="space-y-1.5"><label htmlFor={`p-${k}`} className="text-sm font-medium">{text}</label><Input id={`p-${k}`} value={f[k]} onChange={set(k)} {...extra} /></div>
  );
  return (
    <Card>
      <CardHeader><CardTitle className="text-base">Company information</CardTitle>
        <CardDescription>Used by staff to verify your licence. {provider?.status === "approved" ? "A material change sends your company back to review." : ""}</CardDescription></CardHeader>
      <CardContent>
        <form onSubmit={(e) => void save(e)} className="grid gap-3 sm:grid-cols-2">
          {input("legalName", "Legal company name")}
          {input("country", "Country (2 letters)", { maxLength: 2, placeholder: "US" })}
          {input("licenseNumber", "Licence number")}
          {input("licenseAuthority", "Licensing authority")}
          {input("contactName", "Contact name")}
          {input("contactEmail", "Contact email", { type: "email" })}
          {input("website", "Website (optional)", { type: "url" })}
          <div className="space-y-1.5 sm:col-span-2"><label htmlFor="p-desc" className="text-sm font-medium">About your company (optional)</label>
            <Textarea id="p-desc" rows={3} value={f.description} onChange={set("description")} /></div>
          {act.error && <p role="alert" className="text-sm text-destructive sm:col-span-2">{act.error}</p>}
          <div className="flex items-center gap-3 sm:col-span-2">
            <Button type="submit" disabled={!ok || act.busy}>{provider ? "Save changes" : "Register company"}</Button>
            {saved && <span role="status" className="text-sm text-emerald-600">Saved.</span>}
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

function Documents({ docs, onChange }: { docs: Doc[]; onChange: () => void }) {
  const act = useDo();
  const [kind, setKind] = React.useState("license");
  const [name, setName] = React.useState("");
  const [file, setFile] = React.useState<File | null>(null);
  const upload = async () => {
    if (!file) return;
    const r = await act.run(`${INSURER}/documents?kind=${kind}`, { label: name || file.name, contentBase64: await fileToBase64(file) });
    if (r.ok) { setFile(null); setName(""); onChange(); }
  };
  const tooBig = !!file && file.size > 2 * 1024 * 1024;
  return (
    <Card>
      <CardHeader><CardTitle className="text-base">Licence and verification documents</CardTitle>
        <CardDescription>PDF, PNG or JPEG, up to 2 MB each, at most 10. Only AutoGig staff and you can open them.</CardDescription></CardHeader>
      <CardContent className="space-y-4">
        {docs.length === 0 ? <p className="text-sm text-muted-foreground">No documents yet. A licence document is required for approval.</p> : (
          <ul className="divide-y rounded-lg border">
            {docs.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
                <span className="min-w-0"><a className="font-medium text-primary hover:underline" href={`${INSURER}/documents/${d.id}/file`} target="_blank" rel="noreferrer">{d.label}</a>
                  <span className="ml-2 text-xs text-muted-foreground">{label(d.kind)}{d.createdAt ? ` · ${dateOf(d.createdAt)}` : ""}</span>
                  {d.note && <span className="block text-xs text-muted-foreground">Reviewer note: {d.note}</span>}</span>
                <Badge variant={d.status === "accepted" ? "success" : d.status === "rejected" ? "destructive" : "warning"}>{label(d.status)}</Badge>
              </li>
            ))}
          </ul>
        )}
        <div className="grid gap-3 sm:grid-cols-[10rem_1fr_auto]">
          <Select aria-label="Document type" value={kind} onChange={(e) => setKind(e.target.value)}>{KINDS.map((k) => <option key={k} value={k}>{label(k)}</option>)}</Select>
          <Input aria-label="Document label" placeholder="Label (optional)" value={name} onChange={(e) => setName(e.target.value)} />
          <Input aria-label="File" type="file" accept="application/pdf,image/png,image/jpeg" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </div>
        {tooBig && <p role="alert" className="text-sm text-destructive">That file is larger than 2 MB.</p>}
        {act.error && <p role="alert" className="text-sm text-destructive">{act.error}</p>}
        <Button disabled={!file || tooBig || act.busy} onClick={() => void upload()}><Upload /> Upload document</Button>
      </CardContent>
    </Card>
  );
}
