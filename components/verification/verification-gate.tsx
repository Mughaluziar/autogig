"use client";
/**
 * The verification gate: when a money action is refused with `code: "verification_required"` (credit, early pay,
 * cards, member transfers, bank and investor withdrawals), the VerificationWizard opens in place on the first thing the
 * refusal `requires`, and once the server says every requirement is met the original action runs again.
 *
 *   const gate = useVerificationGate();
 *   const res = await apiCall(...);
 *   if (gate.intercept(res, () => void submit())) return;   // opened the wizard; `submit` re-runs after verifying
 *
 * Mounted once in app/providers.tsx. The wizard mounts only while open, so it always reads fresh verification state.
 */
import * as React from "react";
import { apiGet } from "@/lib/api";
import {
  EXPIRED_TITLE, meetsRequirements, verificationRequired, type VerificationRefusal, type VerificationState,
} from "@/lib/verification";
import { VerificationWizard, stepsFor } from "@/components/verification/verification-wizard";

type Gate = {
  /** Opens the wizard for this refusal. `retry` runs after the wizard closes with every requirement met. */
  open: (refusal: VerificationRefusal, retry?: () => void) => void;
  /** `true` (and the wizard opens) when an apiCall() result is a verification refusal; otherwise `false`. */
  intercept: (res: { status: number; data: unknown } | null, retry?: () => void) => boolean;
};

const GateContext = React.createContext<Gate | null>(null);

export function VerificationGateProvider({ children }: { children: React.ReactNode }) {
  const [pending, setPending] = React.useState<{ refusal: VerificationRefusal; retry?: () => void } | null>(null);
  const open = React.useCallback<Gate["open"]>((refusal, retry) => setPending({ refusal, retry }), []);
  const intercept = React.useCallback<Gate["intercept"]>((res, retry) => {
    const refusal = verificationRequired(res);
    if (!refusal) return false;
    setPending({ refusal, retry });
    return true;
  }, []);
  const value = React.useMemo(() => ({ open, intercept }), [open, intercept]);

  const close = async () => {
    const current = pending;
    setPending(null);
    if (!current?.retry) return;
    const state = await apiGet<VerificationState>("/api/verification");
    if (state && meetsRequirements(state, current.refusal.requires)) current.retry();
  };

  const r = pending?.refusal;
  const steps = r ? stepsFor(r.requires) : [];
  // Waiting on a reviewer: show the checklist and the server's message rather than a form that can't be used yet.
  const reviewing = r?.identityStatus === "pending" || r?.identityStatus === "in_review";
  return (
    <GateContext.Provider value={value}>
      {children}
      {r && (
        <VerificationWizard open onClose={() => void close()} steps={steps} reason={r.message}
          initialStep={reviewing ? undefined : steps[0]}
          title={r.identityStatus === "expired" && r.requires.includes("identity") ? EXPIRED_TITLE : undefined}
          doneLabel={pending?.retry ? "Continue" : "Done"} />
      )}
    </GateContext.Provider>
  );
}

/** The app-wide gate. Outside the provider (tests, isolated renders) it falls back to "not intercepted". */
export function useVerificationGate(): Gate {
  return React.useContext(GateContext) ?? FALLBACK;
}

const FALLBACK: Gate = { open: () => undefined, intercept: () => false };
