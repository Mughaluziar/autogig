"use client";
import * as React from "react";
import Link from "next/link";
import { BadgeCheck, ChevronRight, HandCoins, LifeBuoy } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { CreditApplyDialog } from "@/components/credit/borrower";
import { FUNDING_STEPS, VerificationWizard, type VerifyStep } from "@/components/verification/verification-wizard";
import { API_URL } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { identityExpired, useVerification } from "@/lib/verification";


/** The server says the simulated modules are closed to this account, so their entry points are hidden too. */
function useModulesOff() {
  const { user } = useAuth();
  return Boolean(API_URL) && user?.modules?.simulated === false;
}

/** Verification and credit as in-place steps: opens the wizard or the credit sheet, never a separate destination. */
function useFundingFlow() {
  const [verify, setVerify] = React.useState(false);
  const [credit, setCredit] = React.useState<string | true | null>(null);
  const modals = (
    <>
      <VerificationWizard open={verify} onClose={() => setVerify(false)} steps={FUNDING_STEPS} reason="Verify once to unlock project credit and larger limits." />
      <CreditApplyDialog open={credit !== null} onClose={() => setCredit(null)} contractId={typeof credit === "string" ? credit : undefined} onVerify={() => setVerify(true)} />
    </>
  );
  return { openVerify: () => setVerify(true), openCredit: (contractId?: string) => setCredit(contractId ?? true), modals };
}

/**
 * Where the member is in setup: the identity step disappears once passed, and credit points at the next real action.
 * Both programs are simulated; nothing here moves money.
 */
export function NextSteps({ base }: { base: "/dashboard" | "/freelancer" }) {
  const { user } = useAuth();
  const v = useVerification();
  const flow = useFundingFlow();
  const off = useModulesOff();
  if (off || (API_URL && !v.loaded)) return null;
  const verified = Boolean(v.data?.identityOk);
  const expired = identityExpired(v.data);
  const steps = [
    ...(verified ? [] : [{ key: "verify", onClick: flow.openVerify, icon: BadgeCheck,
      title: expired ? "Your verification expired — verify again" : "Verify your identity",
      sub: expired ? "Credit, cards and transfers are paused until you do" : "Unlocks project credit and larger limits (simulated)" }]),
    { key: "credit", onClick: () => flow.openCredit(), icon: HandCoins, title: verified ? "Borrow against a project" : "Project credit", sub: verified ? "Simulated: apply for funds before a project starts" : "Simulated. Opens after identity is verified" },
  ];
  return (
    <Card data-testid="next-steps">
      <CardHeader><CardTitle className="text-sm">{verified ? "Funding" : "Finish setting up"}</CardTitle></CardHeader>
      <CardContent className="space-y-1.5">
        {steps.map((s) => (
          <button key={s.key} type="button" onClick={s.onClick} className="flex w-full items-center gap-2.5 rounded-lg border p-2.5 text-left hover:border-primary/50">
            <span className="rounded-md bg-primary/10 p-1.5 text-primary"><s.icon className="size-3.5" /></span>
            <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{s.title}</span><span className="block truncate text-xs text-muted-foreground">{s.sub}</span></span>
            <ChevronRight className="size-3.5 text-muted-foreground" />
          </button>
        ))}
        {/* Only when the server opens the Protection & Benefits Center to this account (off in production). */}
        {user?.modules?.protection && (
          <Link href={`${base}/protection`} data-testid="next-step-protection" className="flex items-center gap-2.5 rounded-lg border p-2.5 hover:border-primary/50">
            <span className="rounded-md bg-primary/10 p-1.5 text-primary"><LifeBuoy className="size-3.5" /></span>
            <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">Protection &amp; Benefits</span><span className="block truncate text-xs text-muted-foreground">Insurance, emergency help, savings and free scam checks</span></span>
            <ChevronRight className="size-3.5 text-muted-foreground" />
          </Link>
        )}
      </CardContent>
      {flow.modals}
    </Card>
  );
}

/** Inline on an active contract: the next funding step for this project, driven by verification state. */
export function ContractFunding({ id, title }: { id: string; title: string }) {
  const v = useVerification();
  const flow = useFundingFlow();
  const off = useModulesOff();
  if (off || !API_URL || !v.loaded) return null;
  const verified = Boolean(v.data?.identityOk);
  const expired = identityExpired(v.data);
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border bg-muted/30 px-3 py-2 text-xs" data-testid="contract-funding">
      {verified ? <HandCoins className="size-3.5 text-primary" /> : <BadgeCheck className="size-3.5 text-primary" />}
      <span className="flex-1 text-muted-foreground">
        {verified ? <>Need cash before the milestones are approved? Apply for simulated project credit against <b className="font-medium text-foreground">{title}</b>.</>
          : expired ? "Your verification expired — verify again to use project credit against this contract."
          : "Verify your identity to unlock project credit against this contract."}
      </span>
      <button type="button" className="font-medium text-primary hover:underline" onClick={() => (verified ? flow.openCredit(id) : flow.openVerify())}>{verified ? "Apply for credit" : expired ? "Verify again" : "Verify identity"}</button>
      {flow.modals}
    </div>
  );
}

/** A one-line identity step shown inside a workflow (onboarding, money) until identity is verified. */
export function VerifyNudge({ text }: { href?: string; text: string }) {
  const v = useVerification();
  const [open, setOpen] = React.useState(false);
  const off = useModulesOff();
  if (off || !API_URL || !v.loaded || v.data?.identityOk) return null;
  return (
    <div className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border bg-muted/30 px-3 py-2 text-sm" data-testid="verify-nudge">
      <BadgeCheck className="size-4 text-primary" />
      <span className="flex-1 text-muted-foreground">{text}</span>
      <button type="button" className="font-medium text-primary hover:underline" onClick={() => setOpen(true)}>Verify identity</button>
      <VerificationWizard open={open} onClose={() => setOpen(false)} steps={["identity"]} reason="Confirm who you are before taking on clients and funding." />
    </div>
  );
}
