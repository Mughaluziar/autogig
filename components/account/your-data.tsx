"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertTriangle, Archive, Camera, CheckCircle2, Download, ExternalLink, FileJson, FileText, Loader2, Lock, ScrollText,
  ShieldCheck, Trash2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Notice, Panel, Stepper, type Step } from "@/components/shared/kit";
import { apiCall, apiFetch, apiGet } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate } from "@/lib/utils";

type Preview = {
  blockers: string[];
  willDelete: Record<string, number>;
  willAnonymize: Record<string, number>;
  willRetain: Record<string, { n: number; until: string | null }>;
  retentionYears: number;
};
type Terms = { needsAcceptance: boolean; current: { terms: string; privacy: string }; history: { terms: string; privacy: string; acceptedAt: string | null; method: string }[] };

const LABELS: Record<string, string> = {
  users: "Your account", workspaces: "Dashboard data", settings: "Settings", notifications: "Notifications", activity: "Activity feed",
  automation_jobs: "Automation queue", campaigns: "Outreach campaigns", bids: "Saved bids", messages: "Messages and forwarded emails",
  proposals: "Proposals", upwork_leads: "Upwork leads", orders: "Tracked orders", order_accounts: "Connected marketplace accounts",
  order_events: "Order timeline", api_keys: "API keys", oauth_identities: "Social sign-in links", team_members: "Team memberships",
  team_invites: "Team invitations", waitlist: "Waitlist entries", beta_testers: "Beta sign-up", capital_profiles: "Verification profile (simulated)",
  bank_accounts: "Bank accounts (simulated)", token_wallets: "Wallet link", pool_specs: "Job specs you posted", pool_bids: "Pool bids",
  pool_contracts: "Contracts", pool_earnings: "Recorded payouts", pay_links: "Invoice pay links", billing: "Plan and purchase history",
  subscriptions: "Subscription state", capital_journal: "Simulated ledger entries", terms_acceptances: "Record of accepted Terms",
  data_requests: "Record of these requests",
};
const label = (k: string) => LABELS[k] ?? k.replace(/_/g, " ");
const CONFIRM = "DELETE MY ACCOUNT";
const METHOD: Record<string, string> = { signup: "at sign-up", reaccept: "after an update", oauth: "with social sign-in" };

/** Download everything AutoGig holds about you, as JSON (POST /api/me/export). */
export function ExportSection({ id = "export" }: { id?: string }) {
  const { user } = useAuth();
  const needsPassword = user?.hasPassword !== false;
  const [pw, setPw] = React.useState("");
  const [msg, setMsg] = React.useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = React.useState(false);

  async function exportData(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setMsg(null);
    try {
      const res = await apiFetch("/api/me/export", { method: "POST", body: JSON.stringify({ password: needsPassword ? pw : undefined }) });
      if (!res.ok) {
        const d = ((await res.json().catch(() => ({}))) as { detail?: string }).detail;
        setMsg({ ok: false, text: d ?? "The export failed. Try again." });
        return;
      }
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url; a.download = "autopilot-export.json"; document.body.appendChild(a); a.click(); a.remove();
      URL.revokeObjectURL(url);
      setMsg({ ok: true, text: "Your export was downloaded." });
      setPw("");
    } catch { setMsg({ ok: false, text: "Can't reach the server. Try again." }); }
    finally { setBusy(false); }
  }

  return (
    <Panel id={id} icon={Download} tone="info" title="Download your data"
      description="One JSON file with the data AutoGig holds about you. Only your own records: never passwords, keys or other people's data.">
      <form onSubmit={exportData} className="space-y-3">
        <ul className="grid gap-2 text-xs text-muted-foreground sm:grid-cols-3">
          {[{ icon: FileJson, t: "Machine-readable JSON" }, { icon: Lock, t: "Needs your password" }, { icon: Archive, t: "Up to 3 downloads an hour" }].map((r) => (
            <li key={r.t} className="flex items-center gap-2 rounded-lg bg-muted/40 px-2.5 py-2"><r.icon className="size-3.5 text-sky-600 dark:text-sky-400" aria-hidden />{r.t}</li>
          ))}
        </ul>
        <div className="grid gap-3 sm:grid-cols-[1fr,auto] sm:items-end">
          {needsPassword ? (
            <div className="space-y-1.5">
              <Label htmlFor="export-pw">Current password</Label>
              <Input id="export-pw" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} />
            </div>
          ) : <p className="text-xs text-muted-foreground">You use social sign-in: if your last sign-in was more than 10 minutes ago, sign in again first.</p>}
          <Button type="submit" disabled={busy || (needsPassword && !pw)} data-testid="export-button">
            {busy ? <Loader2 className="animate-spin" /> : <Download />} {busy ? "Preparing…" : "Download my data"}
          </Button>
        </div>
        {msg && <Notice kind={msg.ok ? "success" : "error"} testId="export-message">{msg.text}</Notice>}
      </form>
    </Panel>
  );
}

/** What AutoGig keeps, the agreements you accepted, and where your choices live. */
export function PrivacySection({ id = "privacy", settingsHref }: { id?: string; settingsHref?: string }) {
  const [terms, setTerms] = React.useState<Terms | null>(null);
  React.useEffect(() => { void apiGet<Terms>("/api/me/terms").then(setTerms); }, []);
  const latest = terms?.history[0];
  return (
    <Panel id={id} icon={ShieldCheck} tone="success" title="Privacy" description="How your information is handled, and the agreements on record for your account.">
      <div className="grid gap-4 md:grid-cols-2">
        <div className="space-y-2.5">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">What AutoGig keeps</p>
          <ul className="space-y-2 text-sm text-muted-foreground">
            <li className="flex gap-2"><CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />Only what you add or that your work creates: profile, bids, contracts, messages, settings.</li>
            <li className="flex gap-2"><Camera className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />Your profile photo stays in this browser and is never uploaded.</li>
            <li className="flex gap-2"><Lock className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />Error reports leave out your identity, request bodies and cookies.</li>
            <li className="flex gap-2"><ShieldCheck className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />Your password is stored only as a one-way hash, never as text.</li>
          </ul>
        </div>
        <div className="space-y-2.5">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Agreements</p>
          <div className="rounded-xl border bg-muted/30 p-3 text-sm" data-testid="terms-record">
            {!terms ? <p className="text-muted-foreground">Loading your record…</p> : latest ? (
              <>
                <p>You accepted the Terms <span className="font-mono text-xs">{latest.terms}</span> and Privacy Policy <span className="font-mono text-xs">{latest.privacy}</span>
                  {latest.acceptedAt ? <> on {formatDate(latest.acceptedAt)}</> : null} {METHOD[latest.method] ?? ""}.</p>
                {terms.needsAcceptance && <p className="mt-1 text-warning">A newer version is waiting for you to review.</p>}
                {terms.history.length > 1 && <p className="mt-1 text-xs text-muted-foreground">{terms.history.length} acceptances on record. All are in your export.</p>}
              </>
            ) : <p className="text-muted-foreground">No acceptance on record yet.</p>}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button asChild size="sm" variant="outline"><Link href="/legal/privacy"><ScrollText /> Privacy Policy</Link></Button>
            <Button asChild size="sm" variant="outline"><Link href="/legal/terms"><FileText /> Terms</Link></Button>
            {settingsHref && <Button asChild size="sm" variant="ghost"><Link href={settingsHref}>Sessions &amp; security <ExternalLink /></Link></Button>}
          </div>
        </div>
      </div>
    </Panel>
  );
}

/** Schedule the account's deletion: preview what happens, then confirm with the password and a typed phrase. */
export function DeleteSection({ id = "delete" }: { id?: string }) {
  const { user, logout } = useAuth();
  const router = useRouter();
  const needsPassword = user?.hasPassword !== false;
  const [busy, setBusy] = React.useState("");
  const [preview, setPreview] = React.useState<Preview | null>(null);
  const [pw, setPw] = React.useState("");
  const [confirm, setConfirm] = React.useState("");
  const [msg, setMsg] = React.useState("");
  const [scheduled, setScheduled] = React.useState("");

  async function loadPreview() {
    setBusy("preview"); setMsg("");
    const data = await apiGet<Preview>("/api/me/deletion/preview");
    setBusy("");
    if (data) setPreview(data); else setMsg("Couldn't load the preview. Try again.");
  }

  async function schedule(e: React.FormEvent) {
    e.preventDefault();
    setBusy("delete"); setMsg("");
    const res = await apiCall<{ scheduledFor?: string; detail?: unknown }>("/api/me/deletion", { password: needsPassword ? pw : undefined, confirm });
    setBusy("");
    if (!res) { setMsg("Can't reach the server. Nothing was changed."); return; }
    if (res.status >= 400) {
      const d = res.data.detail as unknown;
      if (d && typeof d === "object" && "blockers" in (d as object)) setPreview((p) => ({ ...(p ?? ({} as Preview)), blockers: (d as { blockers: string[] }).blockers }));
      setMsg(typeof d === "string" ? d : (d as { message?: string })?.message ?? "Couldn't schedule the deletion.");
      return;
    }
    setScheduled(res.data.scheduledFor ?? "");
  }

  if (scheduled) {
    const when = new Date(scheduled).toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" });
    return (
      <Panel id={id} icon={Trash2} danger title="Deletion scheduled" testId="deletion-scheduled">
        <div className="space-y-3 text-sm">
          <p>Your account will be deleted on <strong>{when}</strong>. You&apos;ve been signed out. Sign in before then to cancel it.</p>
          <Button onClick={() => { logout(); router.push("/login"); }}>Go to sign-in</Button>
        </div>
      </Panel>
    );
  }

  const blocked = !!preview && preview.blockers.length > 0;
  const steps: Step[] = [
    { label: "See what happens", hint: "Nothing changes yet", state: preview ? "done" : "current" },
    { label: "Confirm", hint: "Password and a typed phrase", state: !preview ? "todo" : blocked ? "todo" : "current" },
    { label: "Grace period", hint: "Sign in to cancel", state: "todo" },
  ];
  return (
    <Panel id={id} icon={Trash2} danger title="Delete your account"
      description={<>Your personal data is deleted after a grace period during which you can change your mind. Records other people need (contracts and payouts you share with them) are kept without your name for the retention period, then removed. See the <Link href="/legal/privacy" className="text-primary underline">Privacy Policy</Link> (draft).</>}>
      <div className="space-y-4">
        <Stepper steps={steps} />
        {!preview && (
          <Button variant="outline" onClick={() => void loadPreview()} disabled={busy === "preview"} data-testid="deletion-preview">
            {busy === "preview" ? <Loader2 className="animate-spin" /> : <FileText />} See exactly what would happen
          </Button>
        )}
        {preview && (
          <div className="space-y-3 text-sm" data-testid="deletion-plan">
            {blocked && (
              <Notice kind="error" title="Your account can't be deleted yet" testId="deletion-blockers">
                <ul className="mt-1 list-disc space-y-0.5 pl-5">{preview.blockers.map((b) => <li key={b}>{b}</li>)}</ul>
              </Notice>
            )}
            <div className="grid gap-3 md:grid-cols-3">
              <Plan tone="destructive" title="Deleted" rows={preview.willDelete} />
              <Plan tone="warning" title={`Kept without your name (about ${preview.retentionYears} years, then removed)`} rows={preview.willAnonymize} />
              <Plan tone="muted" title="Kept (no personal text)" rows={Object.fromEntries(Object.entries(preview.willRetain ?? {}).map(([k, v]) => [k, v.n]))} />
            </div>
          </div>
        )}
        {preview && !blocked && (
          <form onSubmit={schedule} className="space-y-3 rounded-xl border border-destructive/30 bg-destructive/[0.04] p-4">
            <p className="flex items-center gap-2 text-sm font-medium text-destructive"><AlertTriangle className="size-4" aria-hidden /> This signs you out everywhere and locks the account until the date.</p>
            <div className="grid gap-3 sm:grid-cols-2">
              {needsPassword && (
                <div className="space-y-1.5">
                  <Label htmlFor="del-pw">Current password</Label>
                  <Input id="del-pw" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} />
                </div>
              )}
              <div className="space-y-1.5">
                <Label htmlFor="del-confirm">Type <span className="font-mono font-semibold">{CONFIRM}</span> to confirm</Label>
                <Input id="del-confirm" value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="off" autoCapitalize="characters" spellCheck={false} />
              </div>
            </div>
            <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
              <Button type="button" variant="ghost" onClick={() => { setPreview(null); setPw(""); setConfirm(""); setMsg(""); }}>Cancel</Button>
              <Button type="submit" variant="destructive" disabled={busy === "delete" || confirm.trim() !== CONFIRM || (needsPassword && !pw)} data-testid="deletion-submit">
                {busy === "delete" ? <Loader2 className="animate-spin" /> : <Trash2 />} Schedule deletion
              </Button>
            </div>
          </form>
        )}
        {msg && <Notice kind="error" testId="deletion-message">{msg}</Notice>}
      </div>
    </Panel>
  );
}

function Plan({ title, rows, tone }: { title: string; rows: Record<string, number>; tone: "destructive" | "warning" | "muted" }) {
  const entries = Object.entries(rows ?? {});
  if (entries.length === 0) return null;
  const dot = tone === "destructive" ? "bg-destructive" : tone === "warning" ? "bg-warning" : "bg-muted-foreground/60";
  return (
    <div className="rounded-xl border bg-background/50 p-3">
      <p className="flex items-start gap-2 font-medium"><span className={`mt-1.5 size-2 shrink-0 rounded-full ${dot}`} aria-hidden />{title}</p>
      <ul className="mt-2 space-y-0.5 text-muted-foreground">
        {entries.map(([k, n]) => <li key={k} className="flex justify-between gap-2"><span>{label(k)}: {n}</span></li>)}
      </ul>
    </div>
  );
}
