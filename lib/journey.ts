"use client";
/**
 * What the inline verification and Project Credit steps show inside other pages (dashboards, contracts, earnings,
 * billing). Shapes mirror the journey routes in backend/app/routers/protection.py. Status only: the server never
 * sends names, documents or account numbers here, and every link it returns is a page this account can open.
 */
import * as React from "react";
import { API_URL, apiGet } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export type JourneyVerification = {
  emailVerified: boolean;
  level: 0 | 1 | 2 | 3;
  label: string;
  next: { step: "identity" | "bank" | "enhanced"; label: string } | null;
  unlocks: string[];
  identity: boolean; bank: boolean; income: boolean; background: boolean;
  /** False when the verification module isn't open to this account: show nothing then. */
  moduleAvailable: boolean;
  href: string;
};

export type JourneyCredit =
  | { available: false }
  | {
      available: true; eligible: boolean; reasons: string[]; minCents: number; maxCents: number; maxInstallments: number;
      application: { id: string; status: string; product: string; requestedCents: number } | null;
      agreement: { id: string; status: string; product: string; openCents: number; nextDueAt: string | null; nextDueCents: number } | null;
      href: string; settlement: "simulated"; notice: string;
    };

type Journey = { verification: JourneyVerification | null; credit: JourneyCredit | null };

// One request per page view however many components ask (NextSteps and the Mission Control queue both do). Keyed by
// account, so signing in as someone else in the same tab never shows the previous account's status.
let cached: { userId: string; at: number; promise: Promise<Journey> } | null = null;
const FRESH_MS = 30_000;

function load(userId: string): Promise<Journey> {
  if (!cached || cached.userId !== userId || Date.now() - cached.at > FRESH_MS) {
    cached = {
      userId, at: Date.now(),
      promise: Promise.all([
        apiGet<JourneyVerification>("/api/journey/verification"),
        apiGet<JourneyCredit>("/api/journey/credit"),
      ]).then(([verification, credit]) => ({ verification, credit })),
    };
  }
  return cached.promise;
}

export function useJourney(): Journey & { loaded: boolean } {
  const { user, demoMode } = useAuth();
  const userId = !API_URL || demoMode ? "" : user?.id ?? "";
  const [state, setState] = React.useState<Journey & { loaded: boolean; for: string }>({ verification: null, credit: null, loaded: false, for: "" });
  React.useEffect(() => {
    if (!userId) return;
    let cancelled = false;
    void load(userId).then((j) => { if (!cancelled) setState({ ...j, loaded: true, for: userId }); });
    return () => { cancelled = true; };
  }, [userId]);
  // Never hand back another account's answer while the new one loads.
  if (state.for !== userId) return { verification: null, credit: null, loaded: !userId };
  return state;
}
