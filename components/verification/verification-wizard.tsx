"use client";
import * as React from "react";
import { usePathname } from "next/navigation";
import { BadgeCheck, Banknote, ChevronRight, FileSearch, Fingerprint, Gauge, ShieldCheck, Wallet } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Progress } from "@/components/ui/progress";
import { BankCard, ConsentForm, IdentityForm, IncomeForm } from "@/components/verification/verification-center";
import { CHECK_STATUS, EXPIRED_TITLE, identityExpired, useVerification, type VerificationRequirement, type VerificationState } from "@/lib/verification";

export type VerifyStep = "identity" | "bank" | "income" | "background" | "credit";

/** The checks that unlock funding (project credit, advances, raises). */
export const FUNDING_STEPS: VerifyStep[] = ["identity", "bank", "income"];

const META: Record<VerifyStep, { title: string; sub: string; icon: React.ComponentType<{ className?: string }> }> = {
  identity: { title: "Identity", sub: "Government ID and a selfie, checked by the provider", icon: Fingerprint },
  bank: { title: "Payout bank account", sub: "Confirm the account your payments go to", icon: Banknote },
  income: { title: "Income", sub: "Platform earnings, payroll or documents", icon: Wallet },
  background: { title: "Background check", sub: "Needs your written authorization", icon: FileSearch },
  credit: { title: "Credit check (soft inquiry)", sub: "Does not affect your score", icon: Gauge },
};

/** Where each step stands, from the server's verification state. */
function stepState(step: VerifyStep, d: VerificationState): { done: boolean; label: string; variant: "success" | "warning" | "destructive" | "secondary" | "default" } {
  if (step === "identity") {
    const ok = d.identityOk;
    const c = d.checks.identity;
    // A check that passed once and lapsed is "expired — verify again", never "not started".
    if (!ok && identityExpired(d)) return { done: false, label: "Expired · verify again", variant: "warning" };
    return { done: ok, ...(ok ? CHECK_STATUS.passed : c ? CHECK_STATUS[c.status] : { label: "Not started", variant: "secondary" as const }) };
  }
  if (step === "bank") {
    const ok = d.bankAccounts.some((a) => a.status === "verified");
    return { done: ok, label: ok ? "Verified" : d.bankAccounts.length ? "Needs verifying" : "Not linked", variant: ok ? "success" : "secondary" };
  }
  const c = d.checks[step];
  return { done: c?.status === "passed", ...(c ? CHECK_STATUS[c.status] : { label: "Not started", variant: "secondary" as const }) };
}

/**
 * Contextual verification, opened from onboarding, contracts, earnings and funding instead of a separate page.
 * The same server checks, consents and disclosures as the Verification center; the steps shown depend on the context.
 * One dialog throughout (a bottom sheet on phones): a checklist, and each step's form replaces it in place.
 */
/** The linked-bank page for the area the wizard is opened from, so nobody is sent to another role's pages. */
export function bankingAccountsHref(pathname: string): string {
  if (pathname === "/freelancer" || pathname.startsWith("/freelancer/")) return "/freelancer/banking/accounts";
  if (pathname === "/investor" || pathname.startsWith("/investor/")) return "/investor/banking/accounts";
  return "/dashboard/banking/accounts";
}

/** A refusal's `requires` (server check types) as wizard steps, in the order the member should do them. */
export function stepsFor(requires: VerificationRequirement[]): VerifyStep[] {
  const steps = requires.map((r) => (r === "bank_account" ? "bank" : r) as VerifyStep);
  return steps.length ? Array.from(new Set(steps)) : ["identity"];
}

type WizardProps = {
  open: boolean; onClose: () => void; steps?: VerifyStep[]; reason?: string; bankingHref?: string;
  /** Open straight on this step's form (e.g. the first thing a refused action needs) instead of the checklist. */
  initialStep?: VerifyStep;
  title?: string; doneLabel?: string;
};

/** Mounted only while open, so a closed wizard asks the server for nothing. */
export function VerificationWizard(props: WizardProps) {
  return props.open ? <OpenWizard {...props} /> : null;
}

function OpenWizard({ open, onClose, steps = ["identity"], reason, bankingHref: bankingHrefProp, initialStep, title, doneLabel = "Done" }: WizardProps) {
  const pathname = usePathname() ?? "";
  const bankingHref = bankingHrefProp ?? bankingAccountsHref(pathname);
  const { data, loaded, refresh } = useVerification();
  const [active, setActive] = React.useState<VerifyStep | null>(null);
  // Jump to the requested step once the state is known, unless it is already done or waiting on a reviewer.
  const jumped = React.useRef(false);
  React.useEffect(() => {
    if (!open) { setActive(null); jumped.current = false; return; }
    if (jumped.current || !initialStep || !data) return;
    jumped.current = true;
    const inFlight = ["pending", "in_review"].includes(data.checks[initialStep as "identity"]?.status ?? "");
    const blocked = initialStep !== "identity" && initialStep !== "bank" && !data.identityOk;
    if (!stepState(initialStep, data).done && !inFlight && !blocked) setActive(initialStep);
  }, [open, initialStep, data]);
  const back = () => { setActive(null); refresh(); };
  const done = data ? steps.filter((s) => stepState(s, data).done).length : 0;
  const expired = Boolean(data && steps.includes("identity") && identityExpired(data));
  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      {!active && (
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><ShieldCheck className="size-5 text-primary" /> {title ?? (expired ? EXPIRED_TITLE : "Verify your account")}</DialogTitle>
          <DialogDescription>{reason ?? "Complete these checks to unlock funding. Each is checked by a provider and can be renewed later."}</DialogDescription>
        </DialogHeader>
      )}
      {!loaded || !data ? <p className="py-6 text-center text-sm text-muted-foreground">{loaded ? "Verification isn't available for this account." : "Loading…"}</p>
        : active === "identity" ? <IdentityForm onClose={back} onDone={back} />
        : active === "income" ? <IncomeForm onClose={back} onDone={back} />
        : active === "background" || active === "credit" ? <ConsentForm kind={active} onClose={back} onDone={back} />
        : active === "bank" ? <><BankCard data={data} bankingHref={bankingHref} onChanged={refresh} /><DialogFooter><Button variant="ghost" onClick={back}>Back</Button></DialogFooter></>
        : (
          <div className="space-y-4">
            <div>
              <div className="mb-1.5 flex items-center justify-between text-xs text-muted-foreground"><span>{done} of {steps.length} complete</span><span>Level {data.level}</span></div>
              <Progress value={(done / Math.max(steps.length, 1)) * 100} className="h-1.5" />
            </div>
            <ul className="divide-y rounded-xl border">
              {steps.map((s, i) => {
                const m = META[s]; const st = stepState(s, data);
                const blocked = s !== "identity" && s !== "bank" && !data.identityOk;
                const inFlight = ["pending", "in_review"].includes(data.checks[s as "identity"]?.status ?? "");
                return (
                  <li key={s}>
                    <button type="button" disabled={blocked || inFlight} onClick={() => setActive(s)}
                      className="flex w-full items-center gap-3 p-3 text-left hover:bg-accent/40 disabled:cursor-not-allowed disabled:opacity-60">
                      <span className="grid size-8 shrink-0 place-items-center rounded-full bg-primary/10 text-primary">{st.done ? <BadgeCheck className="size-4" /> : <m.icon className="size-4" />}</span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-sm font-medium">{i + 1}. {m.title}</span>
                        <span className="block truncate text-xs text-muted-foreground">{blocked ? "Verify your identity first" : m.sub}</span>
                      </span>
                      <Badge variant={st.variant}>{st.label}</Badge>
                      {!blocked && !inFlight && <ChevronRight className="size-4 text-muted-foreground" />}
                    </button>
                  </li>
                );
              })}
            </ul>
            <p className="text-xs text-muted-foreground">Simulated provider: no real checks run until a partner is approved.</p>
            <DialogFooter>{done === steps.length ? <Button onClick={onClose}>{doneLabel}</Button> : <Button variant="ghost" onClick={onClose}>Not now</Button>}</DialogFooter>
          </div>
        )}
    </Dialog>
  );
}

/**
 * A button (or link-styled text) that opens the wizard in place. `onClose` runs when the wizard closes, so the
 * surrounding workflow can re-read eligibility; `buttonVariant` and `size` style the button form.
 */
export function VerifyButton({ children = "Verify identity", steps, reason, className, variant = "link", buttonVariant, size = "sm", bankingHref, onClose }: {
  children?: React.ReactNode; steps?: VerifyStep[]; reason?: string; className?: string; variant?: "link" | "button";
  buttonVariant?: React.ComponentProps<typeof Button>["variant"]; size?: React.ComponentProps<typeof Button>["size"];
  bankingHref?: string; onClose?: () => void;
}) {
  const [open, setOpen] = React.useState(false);
  return (
    <>
      {variant === "link"
        ? <button type="button" className={className ?? "font-medium text-primary hover:underline"} onClick={() => setOpen(true)}>{children}</button>
        : <Button type="button" size={size} variant={buttonVariant} className={className} onClick={() => setOpen(true)}>{children}</Button>}
      <VerificationWizard open={open} onClose={() => { setOpen(false); onClose?.(); }} steps={steps} reason={reason} bankingHref={bankingHref} />
    </>
  );
}
