"use client";
import * as React from "react";
import Link from "next/link";
import { BadgeCheck, Banknote, Check, FileSearch, Fingerprint, Gauge, Loader2, ShieldCheck, Wallet } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { EmptyState } from "@/components/shared/empty-state";
import { useToast } from "@/components/ui/toast";
import { API_URL, apiCall, apiGet } from "@/lib/api";
import { describeError, toCents, usd, type ApiDetail } from "@/lib/capital";
import { CHECK_STATUS, useVerification, type Disclosure, type VerificationCheck, type VerificationState } from "@/lib/verification";
import { cn, formatDate } from "@/lib/utils";

/** The member's own verification center: level, what it unlocks, and each check. `bankingHref` is where bank accounts are linked. */
export function VerificationCenter({ bankingHref = "/dashboard/banking/accounts" }: { bankingHref?: string }) {
  const { data, loaded, refresh } = useVerification();
  if (!API_URL) {
    return <EmptyState icon={<BadgeCheck className="size-6" />} title="Needs the backend"
      description="Verification runs on the server, so it isn't available in the frontend-only demo." />;
  }
  if (!loaded) return <p className="py-10 text-center text-sm text-muted-foreground">Loading…</p>;
  if (!data) return <p className="py-10 text-center text-sm text-muted-foreground">Verification isn&apos;t available for this account.</p>;
  return (
    <div className="space-y-6">
      <LevelStepper data={data} />
      <div className="grid gap-4 lg:grid-cols-2">
        <IdentityCard data={data} onChanged={refresh} />
        <BankCard data={data} bankingHref={bankingHref} onChanged={refresh} />
        <IncomeCard data={data} onChanged={refresh} />
        <ConsentCheckCard kind="background" data={data} onChanged={refresh} />
        <ConsentCheckCard kind="credit" data={data} onChanged={refresh} />
      </div>
      <SimulatedValues />
    </div>
  );
}

function LevelStepper({ data }: { data: VerificationState }) {
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-base"><ShieldCheck className="size-4" /> Your verification level</CardTitle>
        <CardDescription>Each level unlocks more. Checks expire (identity after 2 years, income and background after 1, credit after 90 days) and can be renewed here.</CardDescription>
      </CardHeader>
      <CardContent>
        <ol className="grid gap-2 sm:grid-cols-4" aria-label="Verification levels">
          {data.levels.map((lvl) => {
            const reached = data.level >= lvl.level;
            const current = data.level === lvl.level;
            return (
              <li key={lvl.level} aria-current={current ? "step" : undefined}
                className={cn("rounded-lg border p-3", current && "border-primary bg-primary/5", !reached && "opacity-70")}>
                <p className="flex items-center gap-1.5 text-sm font-semibold">
                  <span className={cn("grid size-5 place-items-center rounded-full text-[11px]",
                    reached ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground")}>
                    {reached && lvl.level > 0 ? <Check className="size-3" /> : lvl.level}
                  </span>
                  {lvl.label}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">{lvl.unlocks.length ? lvl.unlocks.join(" · ") : "Start here"}</p>
              </li>
            );
          })}
        </ol>
      </CardContent>
    </Card>
  );
}

export function CheckCard({ icon, title, description, check, children, extra }: {
  icon: React.ReactNode; title: string; description: string; check: VerificationCheck | null; children?: React.ReactNode;
  extra?: React.ReactNode;
}) {
  const status = check ? CHECK_STATUS[check.status] : null;
  const reasons = check?.result?.reasons ?? [];
  return (
    <Card className="flex flex-col">
      <CardHeader className="pb-2">
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          {icon} {title} {status && <Badge variant={status.variant}>{status.label}</Badge>}
        </CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent className="mt-auto space-y-3 text-sm">
        {extra}
        {check && ["failed", "in_review", "needs_info"].includes(check.status) && reasons.length > 0 && (
          <p className="rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">{reasons.join(" ")}</p>
        )}
        {check?.review?.note && check.status !== "in_review" && (
          <p className="text-xs text-muted-foreground">Reviewer&apos;s note: {check.review.note}</p>
        )}
        {check?.expiresAt && check.status === "passed" && (
          <p className="text-xs text-muted-foreground">Valid until {formatDate(check.expiresAt)}</p>
        )}
        {children}
      </CardContent>
    </Card>
  );
}

export function useAction(onChanged: () => void) {
  const { toast } = useToast();
  const [busy, setBusy] = React.useState(false);
  const run = async (path: string, body: unknown, success: (data: VerificationCheck) => string) => {
    setBusy(true);
    const res = await apiCall<VerificationCheck & ApiDetail>(path, body);
    setBusy(false);
    if (!res || res.status >= 400) {
      toast({ title: "Not started", description: describeError(res?.data) || "Can't reach the server." });
      return false;
    }
    const status = CHECK_STATUS[res.data.status];
    toast({ title: success(res.data), description: status?.label, variant: res.data.status === "passed" ? "success" : undefined });
    onChanged();
    return true;
  };
  return { busy, run };
}

// ---------------------------------------------------------------------------------------------------------- identity
function IdentityCard({ data, onChanged }: { data: VerificationState; onChanged: () => void }) {
  const [open, setOpen] = React.useState(false);
  const check = data.checks.identity;
  const canStart = !data.identityOk || (check != null && check.status === "expired");
  return (
    <CheckCard icon={<Fingerprint className="size-4" />} title="Identity (KYC)" check={check}
      description="A government ID and a selfie, checked by the verification provider. Your document number and date of birth are sent to the provider and never stored."
      extra={data.legacyIdentity ? <p className="text-xs text-muted-foreground">Verified earlier by an operator review.</p> :
        check?.status === "passed" ? (
          <p className="text-xs text-muted-foreground">
            {String(check.input.legal_name)} · {String(check.input.country)} · {String(check.input.id_type).replace("_", " ")} ••{String(check.input.id_last4)}
          </p>
        ) : null}>
      {canStart && check?.status !== "in_review" && check?.status !== "pending" && (
        <Button size="sm" onClick={() => setOpen(true)}>Verify identity</Button>
      )}
      {open && <IdentityDialog onClose={() => setOpen(false)} onDone={() => { setOpen(false); onChanged(); }} />}
    </CheckCard>
  );
}

export function IdentityForm({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [form, setForm] = React.useState({ legalName: "", dateOfBirth: "", country: "US", idType: "passport", idNumber: "" });
  const { busy, run } = useAction(onDone);
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm((f) => ({ ...f, [key]: key === "country" ? e.target.value.toUpperCase() : e.target.value }));
  const valid = form.legalName.trim().length >= 3 && /^\d{4}-\d{2}-\d{2}$/.test(form.dateOfBirth)
    && /^[A-Z]{2}$/.test(form.country) && form.idNumber.replace(/[\s-]/g, "").length >= 4;
  return (
    <>
      <DialogHeader>
        <DialogTitle>Verify your identity</DialogTitle>
        <DialogDescription>Enter your details exactly as they appear on the document.</DialogDescription>
      </DialogHeader>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5 sm:col-span-2">
          <Label htmlFor="kyc-name">Full legal name</Label>
          <Input id="kyc-name" autoComplete="name" value={form.legalName} onChange={set("legalName")} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="kyc-dob">Date of birth</Label>
          <Input id="kyc-dob" type="date" autoComplete="bday" value={form.dateOfBirth} onChange={set("dateOfBirth")} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="kyc-country">Country (2-letter code)</Label>
          <Input id="kyc-country" maxLength={2} autoComplete="country" value={form.country} onChange={set("country")} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="kyc-type">Document</Label>
          <Select id="kyc-type" value={form.idType} onChange={set("idType")}>
            <option value="passport">Passport</option>
            <option value="drivers_license">Driver&apos;s license</option>
            <option value="national_id">National ID card</option>
          </Select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="kyc-number">Document number</Label>
          <Input id="kyc-number" autoComplete="off" value={form.idNumber} onChange={set("idNumber")} />
        </div>
      </div>
      <DialogFooter>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button disabled={busy || !valid} onClick={() => void run("/api/verification/identity", form, () => "Identity check submitted")}>
          {busy && <Loader2 className="animate-spin" />} Submit
        </Button>
      </DialogFooter>
    </>
  );
}

function IdentityDialog(props: React.ComponentProps<typeof IdentityForm>) {
  return <Dialog open onOpenChange={(v) => !v && props.onClose()}><IdentityForm {...props} /></Dialog>;
}

// ------------------------------------------------------------------------------------------------------ bank account
export function BankCard({ data, bankingHref, onChanged }: { data: VerificationState; bankingHref: string; onChanged: () => void }) {
  const { busy, run } = useAction(onChanged);
  const [deposits, setDeposits] = React.useState<Record<string, [string, string]>>({});
  return (
    <CheckCard icon={<Banknote className="size-4" />} title="Payout bank account" check={null}
      description="Confirms you own the account early payments and protection payouts go to. The holder name must match your verified identity.">
      {data.bankAccounts.length === 0 ? (
        <p className="text-xs text-muted-foreground">
          No bank account linked yet. <Link className="font-medium text-primary underline-offset-2 hover:underline" href={bankingHref}>Link one in Banking</Link>, then verify it here.
        </p>
      ) : (
        <ul className="divide-y">
          {data.bankAccounts.map((a) => {
            const state = a.status === "verified" ? CHECK_STATUS.passed : a.check ? CHECK_STATUS[a.check.status] : CHECK_STATUS.pending;
            const amounts = deposits[a.id] ?? ["", ""];
            const inFlight = a.check && ["pending", "in_review"].includes(a.check.status);
            return (
              <li key={a.id} className="space-y-2 py-2.5">
                <p className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{a.nickname}</span>
                  <span className="text-xs text-muted-foreground">{a.holder}</span>
                  <Badge variant={a.status === "verified" ? "success" : state.variant}>{a.status === "verified" ? "Verified" : state.label}</Badge>
                </p>
                {a.check?.result?.reasons && a.status !== "verified" && (
                  <p className="text-xs text-muted-foreground">{a.check.result.reasons.join(" ")}</p>
                )}
                {a.status !== "verified" && !inFlight && (
                  <div className="flex flex-wrap items-end gap-2">
                    <Button size="sm" disabled={busy} onClick={() => void run(`/api/verification/bank-accounts/${encodeURIComponent(a.id)}`,
                      { method: "instant" }, () => "Bank account check finished")}>Verify instantly</Button>
                    <span className="text-xs text-muted-foreground">or enter the two small deposits (cents):</span>
                    {[0, 1].map((i) => (
                      <Input key={i} aria-label={`Deposit ${i + 1} in cents`} inputMode="numeric" className="h-9 w-20"
                        value={amounts[i]} onChange={(e) => setDeposits((d) => {
                          const next: [string, string] = [...(d[a.id] ?? ["", ""])] as [string, string];
                          next[i] = e.target.value.replace(/\D/g, "").slice(0, 2);
                          return { ...d, [a.id]: next };
                        })} />
                    ))}
                    <Button size="sm" variant="outline" disabled={busy || amounts.some((v) => !v)}
                      onClick={() => void run(`/api/verification/bank-accounts/${encodeURIComponent(a.id)}`,
                        { method: "micro_deposits", amounts: amounts.map(Number) }, () => "Deposits confirmed")}>Confirm</Button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </CheckCard>
  );
}

// ------------------------------------------------------------------------------------------------------------ income
function IncomeCard({ data, onChanged }: { data: VerificationState; onChanged: () => void }) {
  const check = data.checks.income;
  const [open, setOpen] = React.useState(false);
  const verified = Number(check?.result?.verified_annual_cents ?? 0);
  return (
    <CheckCard icon={<Wallet className="size-4" />} title="Income" check={check}
      description="From your platform-verified earnings, a payroll provider, or documents a reviewer checks. Higher verified income can improve early-payment terms."
      extra={check?.status === "passed" ? <p className="text-xs text-muted-foreground">Verified yearly income: {usd(verified)}</p> : null}>
      {data.identityOk ? (check?.status !== "in_review" && check?.status !== "pending" && (
        <Button size="sm" variant={check?.status === "passed" ? "outline" : "default"} onClick={() => setOpen(true)}>
          {check?.status === "passed" ? "Update income" : "Verify income"}
        </Button>
      )) : <p className="text-xs text-muted-foreground">Verify your identity first.</p>}
      {open && <IncomeDialog onClose={() => setOpen(false)} onDone={() => { setOpen(false); onChanged(); }} />}
    </CheckCard>
  );
}

export function IncomeForm({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [amount, setAmount] = React.useState("");
  const [source, setSource] = React.useState("platform_earnings");
  const [method, setMethod] = React.useState("platform_earnings");
  const { busy, run } = useAction(onDone);
  const cents = toCents(amount);
  return (
    <>
      <DialogHeader>
        <DialogTitle>Verify your income</DialogTitle>
        <DialogDescription>Tell us your yearly income and how to confirm it.</DialogDescription>
      </DialogHeader>
      <div className="space-y-3">
        <div className="space-y-1.5">
          <Label htmlFor="inc-amount">Yearly income (USD)</Label>
          <Input id="inc-amount" inputMode="decimal" placeholder="60,000" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="inc-source">Mostly from</Label>
          <Select id="inc-source" value={source} onChange={(e) => setSource(e.target.value)}>
            <option value="platform_earnings">Freelance platforms</option>
            <option value="self_employed">Other self-employment</option>
            <option value="employment">Employment</option>
            <option value="other">Other</option>
          </Select>
        </div>
        <fieldset className="space-y-1.5">
          <legend className="text-sm font-medium">Verify with</legend>
          {[["platform_earnings", "My platform-verified orders (completed in the last 12 months)"],
            ["payroll", "A payroll provider connection"], ["document", "Documents a reviewer checks"]].map(([value, label]) => (
            <label key={value} className="flex items-center gap-2 text-sm">
              <input type="radio" name="inc-method" value={value} checked={method === value} onChange={() => setMethod(value)} /> {label}
            </label>
          ))}
        </fieldset>
      </div>
      <DialogFooter>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button disabled={busy || cents == null} onClick={() => void run("/api/verification/income",
          { declaredAnnualCents: cents, source, method }, () => "Income check submitted")}>
          {busy && <Loader2 className="animate-spin" />} Submit
        </Button>
      </DialogFooter>
    </>
  );
}

function IncomeDialog(props: React.ComponentProps<typeof IncomeForm>) {
  return <Dialog open onOpenChange={(v) => !v && props.onClose()}><IncomeForm {...props} /></Dialog>;
}

// ----------------------------------------------------------------------------------------- background and credit
const CONSENT_COPY = {
  background: { title: "Background check", icon: <FileSearch className="size-4" />,
    description: "Identity, court-record and sanctions screening by a consumer reporting agency, with your written authorization." },
  credit: { title: "Credit check (soft inquiry)", icon: <Gauge className="size-4" />,
    description: "A soft pull that doesn't affect your score. Only a band (excellent, good, fair, poor) is kept. US residents only." },
};

function ConsentCheckCard({ kind, data, onChanged }: { kind: "background" | "credit"; data: VerificationState; onChanged: () => void }) {
  const check = data.checks[kind];
  const copy = CONSENT_COPY[kind];
  const [open, setOpen] = React.useState(false);
  const band = kind === "credit" && check?.status === "passed" ? String(check.result.band ?? "") : "";
  return (
    <CheckCard icon={copy.icon} title={copy.title} check={check} description={copy.description}
      extra={band ? <p className="text-xs text-muted-foreground">Credit band: <span className="font-medium capitalize">{band}</span></p> : null}>
      {data.identityOk ? (check?.status !== "in_review" && check?.status !== "pending" && (
        <Button size="sm" variant={check?.status === "passed" ? "outline" : "default"} onClick={() => setOpen(true)}>
          {check?.status === "passed" ? "Run again" : "Authorize and run"}
        </Button>
      )) : <p className="text-xs text-muted-foreground">Verify your identity first.</p>}
      {open && <ConsentDialog kind={kind} onClose={() => setOpen(false)} onDone={() => { setOpen(false); onChanged(); }} />}
    </CheckCard>
  );
}

export function ConsentForm({ kind, onClose, onDone }: { kind: "background" | "credit"; onClose: () => void; onDone: () => void }) {
  const { toast } = useToast();
  const [disclosure, setDisclosure] = React.useState<Disclosure | null>(null);
  const [agree, setAgree] = React.useState(false);
  const { busy, run } = useAction(onDone);
  React.useEffect(() => {
    void apiGet<Disclosure>(`/api/verification/disclosures/${kind}`).then(setDisclosure);
  }, [kind]);
  const authorize = async () => {
    if (!disclosure) return;
    const res = await apiCall<ApiDetail>("/api/verification/consents", { type: kind, version: disclosure.version, accepted: agree });
    if (!res || res.status >= 400) return toast({ title: "Authorization not saved", description: describeError(res?.data) || "Can't reach the server." });
    await run(`/api/verification/${kind}`, {}, () => `${CONSENT_COPY[kind].title} finished`);
  };
  return (
    <>
      <DialogHeader>
        <DialogTitle>{disclosure?.title ?? CONSENT_COPY[kind].title}</DialogTitle>
        <DialogDescription>Read the disclosure, then authorize this one check.</DialogDescription>
      </DialogHeader>
      {!disclosure ? <p className="text-sm text-muted-foreground">Loading…</p> : (
        <div className="space-y-3 text-sm">
          <p className="max-h-48 overflow-y-auto rounded-md border bg-muted/40 p-3 text-xs leading-relaxed">{disclosure.text}</p>
          <p className="text-xs text-muted-foreground">Disclosure version {disclosure.version}</p>
          <label className="flex items-start gap-2">
            <Checkbox checked={agree} onCheckedChange={setAgree} className="mt-0.5" />
            I have read the disclosure and authorize this {kind === "credit" ? "soft credit inquiry" : "background check"}.
          </label>
        </div>
      )}
      <DialogFooter>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button disabled={busy || !agree || !disclosure} onClick={() => void authorize()}>
          {busy && <Loader2 className="animate-spin" />} Authorize and run
        </Button>
      </DialogFooter>
    </>
  );
}

function ConsentDialog(props: React.ComponentProps<typeof ConsentForm>) {
  return <Dialog open onOpenChange={(v) => !v && props.onClose()}><ConsentForm {...props} /></Dialog>;
}

function SimulatedValues() {
  return (
    <details className="rounded-lg border bg-muted/30 px-4 py-3 text-sm">
      <summary className="cursor-pointer font-medium">Simulated provider: test values</summary>
      <p className="mt-2 text-xs text-muted-foreground">
        No real checks run until a partner is approved. The simulated provider answers like a sandbox: a document number
        ending <code>0000</code> fails identity, <code>1111</code> goes to a reviewer; <code>2222</code> makes the background
        check find records, <code>9999</code> a possible sanctions match; <code>3333</code> gives a poor credit band.
        Payroll income over $250,000 goes to a reviewer.
      </p>
    </details>
  );
}
