"use client";
import * as React from "react";
import { Check, Copy, Download, KeyRound, Loader2, RefreshCw, ShieldCheck, ShieldOff, Smartphone } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useToast } from "@/components/ui/toast";
import { CopyButton, Notice, Panel, StatusPill, Stepper, type Step } from "@/components/shared/kit";
import { qrMatrix, qrPath } from "@/lib/qr";
import { formatDate } from "@/lib/utils";
import type { Run } from "./settings-shared";

export type TwoStep = { enabled: boolean; enabledAt: string | null; recoveryCodesLeft: number; setupPending?: boolean };
type Setup = { secret: string; otpauthUri: string; issuer: string; digits: number; period: number; expiresInSeconds: number };

/** The otpauth URI as a QR code, drawn here: the URI holds the secret, so it never goes to an online service. */
function QrCode({ text, className }: { text: string; className?: string }) {
  const { d, size } = React.useMemo(() => {
    const m = qrMatrix(text);
    return { d: qrPath(m), size: m.length + 8 };
  }, [text]);
  return (
    <svg viewBox={`0 0 ${size} ${size}`} className={className} role="img" aria-label="QR code for your authenticator app" shapeRendering="crispEdges">
      <rect width={size} height={size} fill="#fff" />
      <path d={d} fill="#09090b" />
    </svg>
  );
}

/** Two-step sign-in: set up with an authenticator app, recovery codes, new codes, turn off. */
export function TwoStepPanel({ id = "two-step", twoStep, hasPassword, run, onChanged, reauth, openSignal }: {
  id?: string; twoStep: TwoStep | null; hasPassword: boolean; run: Run; onChanged: () => void;
  /** Shown when an account without a password needs a recent sign-in. */
  reauth: React.ReactNode;
  /** Changes when another section asks to start the setup (the security checkup's "Turn on"). */
  openSignal?: number;
}) {
  const { toast } = useToast();
  const [stage, setStage] = React.useState<"idle" | "password" | "scan">("idle");
  const [password, setPassword] = React.useState("");
  const [setup, setSetup] = React.useState<Setup | null>(null);
  const [code, setCode] = React.useState("");
  const [busy, setBusy] = React.useState("");
  const [error, setError] = React.useState("");
  const [needsReauth, setNeedsReauth] = React.useState(false);
  const [codes, setCodes] = React.useState<string[]>([]);
  const [regen, setRegen] = React.useState(false);
  const [regenCode, setRegenCode] = React.useState("");
  const [disableOpen, setDisableOpen] = React.useState(false);

  const fail = (detail: string) => {
    setError(detail);
    setNeedsReauth(/sign in again/i.test(detail));
  };

  const start = React.useCallback(async (pw?: string) => {
    setBusy("setup"); setError(""); setNeedsReauth(false);
    const res = await run<Setup>("/api/me/two-step/setup", hasPassword ? { password: pw ?? "" } : {});
    setBusy("");
    if (!res.ok) { fail(res.detail); return; }
    setSetup(res.data); setStage("scan"); setPassword(""); setCode("");
  }, [hasPassword, run]);

  const begin = React.useCallback(() => {
    setError(""); setNeedsReauth(false);
    if (hasPassword) setStage("password"); else void start();
  }, [hasPassword, start]);

  const lastSignal = React.useRef(openSignal);
  React.useEffect(() => {
    if (openSignal === lastSignal.current) return;
    lastSignal.current = openSignal;
    if (!twoStep?.enabled && stage === "idle") begin();
  }, [openSignal, twoStep?.enabled, stage, begin]);

  const enable = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy("enable"); setError("");
    const res = await run<{ recoveryCodes: string[] }>("/api/me/two-step/enable", { code: code.replace(/\s/g, "") });
    setBusy("");
    if (!res.ok) {
      fail(res.detail); setCode("");
      if (res.status === 410 || res.status === 429) { setSetup(null); setStage("idle"); }
      return;
    }
    setCodes(res.data.recoveryCodes ?? []);
    setSetup(null); setStage("idle"); setCode("");
    onChanged();
  };

  const newCodes = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy("regen"); setError("");
    const res = await run<{ recoveryCodes: string[] }>("/api/me/two-step/recovery-codes", { code: regenCode.replace(/\s/g, "") });
    setBusy(""); setRegenCode("");
    if (!res.ok) { fail(res.detail); return; }
    setCodes(res.data.recoveryCodes ?? []); setRegen(false);
    onChanged();
  };

  const cancel = () => { setStage("idle"); setSetup(null); setPassword(""); setCode(""); setError(""); setNeedsReauth(false); };

  const on = !!twoStep?.enabled;
  const left = twoStep?.recoveryCodesLeft ?? 0;
  const steps: Step[] = [
    { label: hasPassword ? "Confirm password" : "Start", state: stage === "password" ? "current" : "done" },
    { label: "Scan the code", hint: "with your authenticator app", state: stage === "scan" ? "current" : "todo" },
    { label: "Save recovery codes", hint: "shown once", state: "todo" },
  ];

  return (
    <Panel id={id} icon={Smartphone} tone="primary" title="Two-step sign-in" testId="two-step-panel"
      description="After your password or social sign-in, AutoGig also asks for a 6-digit code from an authenticator app on your phone."
      actions={twoStep && (on
        ? <StatusPill tone="success">On</StatusPill>
        : <StatusPill tone="warning">Off</StatusPill>)}>
      <div className="space-y-4">
        {!twoStep && <p className="text-sm text-muted-foreground">Loading…</p>}

        {twoStep && !on && stage === "idle" && (
          <div className="flex flex-col gap-3 rounded-xl border border-dashed p-4 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-muted-foreground">Works with Google Authenticator, Microsoft Authenticator, 1Password, Authy and other TOTP apps.</p>
            <Button variant="gradient" onClick={begin} disabled={busy === "setup"} data-testid="two-step-start" className="shrink-0">
              {busy === "setup" ? <Loader2 className="animate-spin" /> : <ShieldCheck />} Set up two-step
            </Button>
          </div>
        )}

        {twoStep && !on && stage !== "idle" && (
          <div className="space-y-4 rounded-xl border bg-muted/20 p-4">
            <Stepper steps={steps} compact />
            {stage === "password" && (
              <form onSubmit={(e) => { e.preventDefault(); void start(password); }} className="grid gap-3 sm:grid-cols-[1fr,auto] sm:items-end">
                <div className="space-y-1.5">
                  <Label htmlFor="ts-password">Current password</Label>
                  <Input id="ts-password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} autoFocus />
                </div>
                <div className="flex gap-2">
                  <Button type="button" variant="ghost" onClick={cancel}>Cancel</Button>
                  <Button type="submit" disabled={!password || busy === "setup"}>{busy === "setup" && <Loader2 className="animate-spin" />} Continue</Button>
                </div>
              </form>
            )}
            {stage === "scan" && setup && (
              <div className="grid gap-5 md:grid-cols-[auto,1fr]">
                <div className="mx-auto w-44 rounded-xl border bg-white p-2 shadow-sm md:mx-0">
                  <QrCode text={setup.otpauthUri} className="h-auto w-full" />
                </div>
                <form onSubmit={enable} className="space-y-3">
                  <ol className="list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
                    <li>Open your authenticator app and add an account.</li>
                    <li>Scan this QR code, or type the key below.</li>
                    <li>Enter the 6-digit code the app shows.</li>
                  </ol>
                  <div className="flex flex-wrap items-center gap-2 rounded-lg bg-background/70 px-3 py-2">
                    <code className="min-w-0 flex-1 break-all font-mono text-sm tracking-wider" data-testid="two-step-secret">{setup.secret}</code>
                    <CopyButton text={setup.secret.replace(/\s/g, "")} label="Copy key" />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="ts-code">Code from the app</Label>
                    <Input id="ts-code" value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" autoComplete="one-time-code"
                      maxLength={7} placeholder="123 456" className="max-w-[11rem] font-mono tracking-[0.25em]" />
                  </div>
                  <p className="text-xs text-muted-foreground">This setup expires in {Math.round(setup.expiresInSeconds / 60)} minutes.</p>
                  <div className="flex flex-wrap gap-2">
                    <Button type="submit" disabled={busy === "enable" || code.replace(/\D/g, "").length !== 6} data-testid="two-step-enable">
                      {busy === "enable" ? <Loader2 className="animate-spin" /> : <Check />} Turn on
                    </Button>
                    <Button type="button" variant="ghost" onClick={cancel}>Cancel</Button>
                  </div>
                </form>
              </div>
            )}
          </div>
        )}

        {on && twoStep && (
          <div className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-xl border bg-muted/20 p-3">
                <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Authenticator app</p>
                <p className="mt-1 text-sm font-medium">Turned on{twoStep.enabledAt ? ` ${formatDate(twoStep.enabledAt)}` : ""}</p>
              </div>
              <div className={`rounded-xl border p-3 ${left < 3 ? "border-warning/40 bg-warning/10" : "bg-muted/20"}`}>
                <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Recovery codes</p>
                <p className="mt-1 text-sm font-medium" data-testid="recovery-left">{left} of 10 left{left < 3 ? ": make new ones" : ""}</p>
              </div>
            </div>
            {regen ? (
              <form onSubmit={newCodes} className="grid gap-3 rounded-xl border p-3 sm:grid-cols-[1fr,auto] sm:items-end">
                <div className="space-y-1.5">
                  <Label htmlFor="ts-regen-code">Code from your authenticator app</Label>
                  <Input id="ts-regen-code" value={regenCode} onChange={(e) => setRegenCode(e.target.value)} inputMode="numeric" autoComplete="one-time-code" maxLength={7} className="font-mono tracking-[0.25em]" autoFocus />
                  <p className="text-xs text-muted-foreground">Your old recovery codes stop working.</p>
                </div>
                <div className="flex gap-2">
                  <Button type="button" variant="ghost" onClick={() => { setRegen(false); setRegenCode(""); }}>Cancel</Button>
                  <Button type="submit" disabled={busy === "regen" || regenCode.replace(/\D/g, "").length !== 6}>{busy === "regen" && <Loader2 className="animate-spin" />} Make new codes</Button>
                </div>
              </form>
            ) : (
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" size="sm" onClick={() => { setRegen(true); setError(""); }}><RefreshCw /> New recovery codes</Button>
                <Button variant="outline" size="sm" className="text-destructive hover:text-destructive" onClick={() => { setDisableOpen(true); setError(""); }}><ShieldOff /> Turn off</Button>
              </div>
            )}
          </div>
        )}

        {error && <Notice kind="error" testId="two-step-message" action={needsReauth ? reauth : undefined}>{error}</Notice>}
      </div>

      <RecoveryCodesDialog codes={codes} onClose={() => setCodes([])} onSaved={() => toast({ title: "Two-step sign-in is ready", description: "Keep your recovery codes somewhere safe." })} />
      <DisableDialog open={disableOpen} onClose={() => setDisableOpen(false)} hasPassword={hasPassword} run={run} reauth={reauth}
        onDone={() => { setDisableOpen(false); onChanged(); toast({ title: "Two-step sign-in is off" }); }} />
    </Panel>
  );
}

/** The recovery codes, shown once. It closes only after "I saved my recovery codes" is ticked. */
function RecoveryCodesDialog({ codes, onClose, onSaved }: { codes: string[]; onClose: () => void; onSaved: () => void }) {
  const [saved, setSaved] = React.useState(false);
  const [copied, setCopied] = React.useState(false);
  React.useEffect(() => { if (codes.length) { setSaved(false); setCopied(false); } }, [codes]);
  const text = codes.join("\n");
  const download = () => {
    const blob = new Blob([`AutoGig recovery codes\nEach code works once. Keep them somewhere safe.\n\n${text}\n`], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = "autogig-recovery-codes.txt"; document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
  };
  const close = () => { if (!saved) return; onClose(); onSaved(); };
  return (
    <Dialog open={codes.length > 0} onOpenChange={(v) => { if (!v) close(); }}>
      <DialogHeader>
        <DialogTitle className="flex items-center gap-2"><KeyRound className="size-5 text-primary" /> Save your recovery codes</DialogTitle>
        <DialogDescription>If you lose your phone, each code signs you in once. This is the only time they&apos;re shown.</DialogDescription>
      </DialogHeader>
      <ul className="grid grid-cols-2 gap-2 rounded-xl border bg-muted/30 p-3" data-testid="recovery-codes">
        {codes.map((c) => <li key={c} className="rounded-md bg-background px-2 py-1.5 text-center font-mono text-sm tracking-wide">{c}</li>)}
      </ul>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button type="button" variant="outline" size="sm" onClick={() => { void navigator.clipboard?.writeText(text).then(() => setCopied(true)).catch(() => {}); }}>
          {copied ? <Check /> : <Copy />} {copied ? "Copied" : "Copy all"}
        </Button>
        <Button type="button" variant="outline" size="sm" onClick={download}><Download /> Download .txt</Button>
      </div>
      <label className="mt-4 flex cursor-pointer items-center gap-2.5 text-sm">
        <Checkbox id="codes-saved" checked={saved} onCheckedChange={setSaved} /> I saved my recovery codes
      </label>
      <DialogFooter>
        <Button onClick={close} disabled={!saved} data-testid="recovery-done">Done</Button>
      </DialogFooter>
    </Dialog>
  );
}

function DisableDialog({ open, onClose, hasPassword, run, onDone, reauth }: {
  open: boolean; onClose: () => void; hasPassword: boolean; run: Run; onDone: () => void; reauth: React.ReactNode;
}) {
  const [password, setPassword] = React.useState("");
  const [code, setCode] = React.useState("");
  const [recovery, setRecovery] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  React.useEffect(() => { if (open) { setPassword(""); setCode(""); setRecovery(false); setError(""); } }, [open]);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setError("");
    const body: Record<string, string> = recovery ? { recoveryCode: code.trim() } : { code: code.replace(/\s/g, "") };
    if (hasPassword) body.password = password;
    const res = await run("/api/me/two-step/disable", body);
    setBusy(false);
    if (!res.ok) { setError(res.detail); setCode(""); return; }
    onDone();
  };
  const ready = (!hasPassword || password) && (recovery ? code.trim().length >= 10 : code.replace(/\D/g, "").length === 6);
  return (
    <Dialog open={open} onOpenChange={(v) => { if (!v) onClose(); }}>
      <form onSubmit={submit}>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-destructive"><ShieldOff className="size-5" /> Turn off two-step sign-in?</DialogTitle>
          <DialogDescription>Signing in will need only your password or linked account. Your recovery codes stop working.</DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          {hasPassword && (
            <div className="space-y-1.5">
              <Label htmlFor="ts-off-password">Current password</Label>
              <Input id="ts-off-password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
            </div>
          )}
          <div className="space-y-1.5">
            <Label htmlFor="ts-off-code">{recovery ? "Recovery code" : "Code from your authenticator app"}</Label>
            <Input id="ts-off-code" value={code} onChange={(e) => setCode(e.target.value)} inputMode={recovery ? "text" : "numeric"} autoComplete="one-time-code"
              maxLength={recovery ? 40 : 7} className="font-mono tracking-[0.2em]" />
            <button type="button" className="text-xs font-medium text-primary hover:underline" onClick={() => { setRecovery((r) => !r); setCode(""); }}>
              {recovery ? "Use a code from the app" : "Use a recovery code instead"}
            </button>
          </div>
          {error && <Notice kind="error" action={/sign in again/i.test(error) ? reauth : undefined}>{error}</Notice>}
        </div>
        <DialogFooter>
          <Button type="button" variant="ghost" onClick={onClose}>Keep it on</Button>
          <Button type="submit" variant="destructive" disabled={busy || !ready}>{busy && <Loader2 className="animate-spin" />} Turn off</Button>
        </DialogFooter>
      </form>
    </Dialog>
  );
}

