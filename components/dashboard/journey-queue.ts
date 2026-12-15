"use client";
import * as React from "react";
import { BellRing, HandCoins } from "lucide-react";
import type { QueueItem } from "@/components/dashboard/mission-control";
import { apiGet } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { usd } from "@/lib/capital";
import { useJourney } from "@/lib/journey";
import { formatDate } from "@/lib/utils";

const SOON_MS = 7 * 24 * 3600 * 1000;

/**
 * Action Queue items from the money and protection programs, for both Mission Control dashboards: a credit offer
 * waiting for an answer, a credit payment due within a week, and unread Protection & Benefits alerts. Only what this
 * account can open; nothing when the programs are off for it.
 */
export function useJourneyQueue(base: "/dashboard" | "/freelancer"): QueueItem[] {
  const { user } = useAuth();
  const { credit } = useJourney();
  const protectionOpen = user?.modules?.protection === true;
  const [unread, setUnread] = React.useState(0);

  React.useEffect(() => {
    if (!protectionOpen) return;
    let cancelled = false;
    void apiGet<{ id: string; read: boolean }[]>("/api/protection/alerts").then((rows) => {
      if (!cancelled && Array.isArray(rows)) setUnread(rows.filter((a) => !a.read).length);
    });
    return () => { cancelled = true; };
  }, [protectionOpen]);

  const items: QueueItem[] = [];
  if (credit?.available) {
    const { application, agreement } = credit;
    if (application?.status === "offered") {
      items.push({ id: "credit-offer", icon: HandCoins, title: "Credit offer waiting", sub: `${usd(application.requestedCents)} requested · answer before it expires`,
        href: credit.href, cta: "Review", tone: "bg-primary/10 text-primary" });
    }
    if (agreement?.nextDueAt && (agreement.status === "late" || new Date(agreement.nextDueAt).getTime() - Date.now() < SOON_MS)) {
      items.push({ id: "credit-due", icon: HandCoins, title: agreement.status === "late" ? "Credit payment late" : "Credit payment due",
        sub: `${usd(agreement.nextDueCents)} · ${formatDate(agreement.nextDueAt)} (simulated)`, href: credit.href, cta: "Pay",
        tone: agreement.status === "late" ? "bg-destructive/10 text-destructive" : "bg-warning/10 text-warning" });
    }
  }
  if (protectionOpen && unread > 0) {
    items.push({ id: "protection-alerts", icon: BellRing, title: `${unread} protection alert${unread === 1 ? "" : "s"}`,
      sub: "Coverage, savings and safety updates", href: `${base}/protection`, cta: "Open", tone: "bg-primary/10 text-primary" });
  }
  return items;
}
