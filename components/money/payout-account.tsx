"use client";
import * as React from "react";
import { useSearchParams } from "next/navigation";
import { ArrowUpRight, Banknote, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useToast } from "@/components/ui/toast";
import { API_URL, apiCall } from "@/lib/api";
import { useApi, errorText } from "@/lib/marketplace";
import { formatCurrency, formatDate } from "@/lib/utils";

export type StripePayoutAccount = {
  configured: boolean; connected: boolean; accountId: string | null;
  status: "not_connected" | "onboarding" | "pending" | "restricted" | "active";
  chargesEnabled: boolean; payoutsEnabled: boolean; detailsSubmitted: boolean;
  requirementsDue: string[]; disabledReason: string | null;
  lastPayout: { id: string; status: string; amount_cents: number; arrival_date: number | null; failure_message: string | null } | null;
  deauthorized: boolean; country: string | null; updatedAt: string | null; payoutPage: string; railActive: boolean;
};

const STATUS: Record<StripePayoutAccount["status"], { label: string; variant: "secondary" | "warning" | "destructive" | "success" }> = {
  not_connected: { label: "Not set up", variant: "secondary" },
  onboarding: { label: "Setup not finished", variant: "warning" },
  pending: { label: "Stripe is reviewing", variant: "warning" },
  restricted: { label: "Action needed", variant: "destructive" },
  active: { label: "Ready", variant: "success" },
};

/** Requirement ids from Stripe ("individual.verification.document") as short readable text. */
const requirementText = (id: string) => id.split(".").pop()!.replace(/_/g, " ");

/**
 * The member's Stripe payout account (Stripe Connect Express) as one banking-style panel: status, what Stripe still
 * needs, the last payout, and one action. Shown inline on Earnings and Money, never as its own page. Without Stripe
 * configured on the server it says so plainly and offers nothing.
 */
export function PayoutAccount({ className }: { className?: string }) {
  return <React.Suspense fallback={null}><PayoutAccountInner className={className} /></React.Suspense>;
}

function PayoutAccountInner({ className }: { className?: string }) {
  const params = useSearchParams();
  const returned = params?.get("stripe") === "return" || params?.get("stripe") === "refresh";
  const { data, loaded, refresh } = useApi<StripePayoutAccount>(API_URL ? `/api/payouts/stripe-account${returned ? "?refresh=true" : ""}` : null);
  const { toast } = useToast();
  const [busy, setBusy] = React.useState<"onboard" | "dashboard" | null>(null);

  if (!API_URL || !loaded || !data) return null;

  const go = async (kind: "onboard" | "dashboard") => {
    setBusy(kind);
    const res = await apiCall<{ url?: string }>(`/api/payouts/stripe-account/${kind}`);
    setBusy(null);
    if (res && res.status < 400 && res.data?.url) {
      window.location.assign(res.data.url);
      return;
    }
    toast({ title: kind === "onboard" ? "Payout setup didn't open" : "Stripe dashboard didn't open", description: errorText(res?.data) });
    refresh();
  };

  const st = STATUS[data.status] ?? STATUS.not_connected;
  return (
    <section className={`panel p-0 ${className ?? ""}`} data-testid="payout-account">
      <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
        <h3 className="flex items-center gap-2 text-sm font-semibold"><Banknote className="size-4 text-primary" /> Payout account</h3>
        {data.configured && <Badge variant={st.variant}>{st.label}</Badge>}
      </div>
      <div className="space-y-3 px-4 py-3 text-sm">
        {!data.configured ? (
          <p className="text-muted-foreground">Payouts to your bank through Stripe aren&apos;t switched on yet. Your earnings are recorded here until they are.</p>
        ) : (
          <>
            <p className="text-muted-foreground">
              {data.status === "active" ? "Stripe pays your approved earnings to your bank account." :
                data.status === "not_connected" ? "Set up a Stripe payout account to receive approved earnings in your bank. Stripe asks for your identity and bank details; AutoGig never sees your bank login." :
                data.deauthorized ? "This payout account was disconnected from AutoGig. Set it up again to receive payouts." :
                "Stripe needs a few more details before it can pay you."}
            </p>
            {data.requirementsDue.length > 0 && (
              <ul className="divide-y rounded-lg border text-xs">
                {data.requirementsDue.slice(0, 5).map((r) => <li key={r} className="px-3 py-2 capitalize">{requirementText(r)}</li>)}
                {data.requirementsDue.length > 5 && <li className="px-3 py-2 text-muted-foreground">and {data.requirementsDue.length - 5} more</li>}
              </ul>
            )}
            {data.lastPayout && (
              <dl className="flex items-center justify-between rounded-lg border px-3 py-2 text-xs">
                <dt className="text-muted-foreground">Last payout · {data.lastPayout.status}{data.lastPayout.arrival_date ? ` · ${formatDate(new Date(data.lastPayout.arrival_date * 1000).toISOString())}` : ""}</dt>
                <dd className="font-semibold tabular-nums">{formatCurrency(data.lastPayout.amount_cents / 100)}</dd>
              </dl>
            )}
            {data.lastPayout?.failure_message && <p role="alert" className="text-xs text-destructive">{data.lastPayout.failure_message}</p>}
            <div className="flex flex-wrap gap-2">
              {data.status !== "active" && (
                <Button size="sm" disabled={busy !== null} onClick={() => void go("onboard")}>
                  {busy === "onboard" && <Loader2 className="animate-spin" />}
                  {data.status === "not_connected" || data.deauthorized ? "Set up payouts" : "Continue setup"}
                </Button>
              )}
              {data.detailsSubmitted && !data.deauthorized && (
                <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => void go("dashboard")}>
                  {busy === "dashboard" ? <Loader2 className="animate-spin" /> : <ArrowUpRight />} Stripe dashboard
                </Button>
              )}
            </div>
          </>
        )}
      </div>
    </section>
  );
}
