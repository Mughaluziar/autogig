"use client";
import * as React from "react";
import Link from "next/link";
import { LifeBuoy, ShieldAlert, ShieldOff } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/shared/empty-state";
import { apiCall, API_URL } from "@/lib/api";
import {
  BASE, TABS, consentLabel, docIdFor, partnerLabel, useProtectionGet,
  type Consent, type Disclosure, type Overview, type TabId,
} from "@/lib/protection";
import { cn } from "@/lib/utils";
import { BusyButton, CenterContext, ErrorText, Note, describe, goToTab, useActiveTab, useProtectionStaff, type CenterValue } from "./common";
import { OverviewSection } from "./overview";
import { InsuranceSection } from "./insurance";
import { AssistanceSection } from "./assistance";
import { SavingsSection } from "./savings";
import { AdvancesSection } from "./advances";
import { LegalSection } from "./legal";
import { CyberSection } from "./cyber";
import { RetirementSection } from "./retirement";
import { FamilySection } from "./family";
import { CareerSection } from "./career";
import { PrivacySection } from "./privacy";
import { FreeSafetyTools } from "./safety-tools";

/**
 * The member's Protection & Benefits Center: one design for freelancers and agencies. `basePath` ("/freelancer" or
 * "/dashboard") is where that role's verification and billing pages live.
 */
export function ProtectionCenter({ basePath, only }: { basePath: string; only?: "insurance" }) {
  const [version, setVersion] = React.useState(0);
  const overview = useProtectionGet<Overview>(`${BASE}/overview`, version);
  const disclosures = useProtectionGet<Disclosure[]>(`${BASE}/disclosures`, version);
  const consents = useProtectionGet<Consent[]>(`${BASE}/consents`, version);
  const [pending, setPending] = React.useState<{ kind: string; resolve: (ok: boolean) => void } | null>(null);

  const refreshAll = React.useCallback(() => setVersion((v) => v + 1), []);
  const requestConsent = React.useCallback((kind: string) => new Promise<boolean>((resolve) => setPending({ kind, resolve })), []);
  const center = React.useMemo<CenterValue>(() => ({
    basePath, version, refreshAll, requestConsent, disclosures: disclosures.data ?? [], consents: consents.data ?? [],
  }), [basePath, version, refreshAll, requestConsent, disclosures.data, consents.data]);

  if (!API_URL) {
    return <EmptyState icon={<ShieldAlert className="size-6" />} title="Needs the backend"
      description="The Protection & Benefits Center keeps its records on the server, so it isn't available in the frontend-only demo." />;
  }
  if (!overview.loaded) return <p role="status" className="py-10 text-center text-sm text-muted-foreground">Loading the Protection & Benefits Center…</p>;
  if (overview.status === 404 || overview.status === 403) {
    const off = overview.status === 404;
    return (
      <div className="space-y-6">
        <EmptyState icon={off ? <ShieldOff className="size-6" /> : <LifeBuoy className="size-6" />}
          title={off ? "Not switched on yet" : "Not open to your account yet"}
          description={off
            ? "The Protection & Benefits Center is turned off on this server while partners are being set up."
            : "The Protection & Benefits Center is being tested with invited accounts first. You'll see it here once it opens to you."} />
        <FreeSafetyTools intro="The free safety tools work for every account, on every plan." />
      </div>
    );
  }
  if (!overview.data) {
    return (
      <div role="alert" className="space-y-3 rounded-lg border p-4 text-sm">
        <p>The Protection & Benefits Center could not be loaded. Try again.</p>
        <Button size="sm" onClick={overview.refresh}>Try again</Button>
      </div>
    );
  }
  return (
    <CenterContext.Provider value={center}>
      {only === "insurance"
        ? <div className="space-y-5"><Note tone="warn" title="Simulated">{overview.data.notice}</Note><InsuranceSection /></div>
        : <CenterBody overview={overview.data} />}
      {pending && (
        <ConsentDialog kind={pending.kind} disclosures={disclosures.data} reload={disclosures.refresh}
          onClose={(ok) => { pending.resolve(ok); setPending(null); if (ok) refreshAll(); }} />
      )}
    </CenterContext.Provider>
  );
}

function CenterBody({ overview }: { overview: Overview }) {
  const active = useActiveTab();
  const staff = useProtectionStaff();
  const warn = new Set(overview.sections.filter((s) => s.tone === "warn").map((s) => s.id as string));
  return (
    <div className="space-y-5">
      <Note tone="warn" title="Simulated">{overview.notice}</Note>
      {staff.view && (
        <p className="text-sm">
          <Link className="font-medium text-primary underline-offset-4 hover:underline" href="/dashboard/protection/admin">Open the staff console</Link>
          <span className="text-muted-foreground"> for partners, reconciliation and the liquidity facility.</span>
        </p>
      )}
      <SectionTabs active={active} warn={warn} />
      <section id={active} role="tabpanel" aria-labelledby={`protection-tab-${active}`} tabIndex={-1} className="scroll-mt-24 outline-none">
        <Panel tab={active} overview={overview} />
      </section>
    </div>
  );
}

function Panel({ tab, overview }: { tab: TabId; overview: Overview }) {
  switch (tab) {
    case "overview": return <OverviewSection overview={overview} />;
    case "insurance": return <InsuranceSection />;
    case "emergency": return <AssistanceSection />;
    case "savings": return <SavingsSection />;
    case "advances": return <AdvancesSection />;
    case "legal": return <LegalSection />;
    case "cyber": return <CyberSection />;
    case "retirement": return <RetirementSection />;
    case "family": return <FamilySection />;
    case "career": return <CareerSection />;
    case "privacy": return <PrivacySection />;
  }
}

/** WAI-ARIA tabs: arrow keys, Home and End move between tabs; the active tab is the only one in the Tab order. */
function SectionTabs({ active, warn }: { active: TabId; warn: Set<string> }) {
  const onKeyDown = (e: React.KeyboardEvent) => {
    const i = TABS.findIndex((t) => t.id === active);
    const next = e.key === "ArrowRight" ? (i + 1) % TABS.length : e.key === "ArrowLeft" ? (i - 1 + TABS.length) % TABS.length
      : e.key === "Home" ? 0 : e.key === "End" ? TABS.length - 1 : -1;
    if (next < 0) return;
    e.preventDefault();
    goToTab(TABS[next].id);
    document.getElementById(`protection-tab-${TABS[next].id}`)?.focus();
  };
  return (
    <div id="protection-tabs" className="-mx-1 scroll-mt-20 overflow-x-auto px-1 pb-1">
      <div role="tablist" aria-label="Protection & Benefits sections" onKeyDown={onKeyDown}
        className="inline-flex w-max items-center gap-1 rounded-lg bg-muted p-1 text-muted-foreground">
        {TABS.map((t) => {
          const selected = t.id === active;
          return (
            <button key={t.id} id={`protection-tab-${t.id}`} type="button" role="tab" aria-selected={selected}
              aria-controls={selected ? t.id : undefined} tabIndex={selected ? 0 : -1} onClick={() => goToTab(t.id)}
              className={cn("inline-flex min-h-9 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 text-sm font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                selected ? "bg-background text-foreground shadow-sm" : "hover:text-foreground")}>
              {t.label}
              {warn.has(t.id) && <span className="size-1.5 rounded-full bg-warning" aria-hidden />}
              {warn.has(t.id) && <span className="sr-only"> (needs attention)</span>}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/** The disclosure behind a 428 answer. Data-sharing consents use the data_sharing document, per partner. */
function ConsentDialog({ kind, disclosures, reload, onClose }: {
  kind: string; disclosures: Disclosure[] | null; reload: () => void; onClose: (ok: boolean) => void;
}) {
  const doc = disclosures?.find((d) => d.id === docIdFor(kind)) ?? null;
  const [agree, setAgree] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  const titleId = React.useId();
  const sharing = kind.startsWith("data_sharing:");
  const accept = async () => {
    if (!doc) return;
    setBusy(true);
    setError("");
    const res = await apiCall(`${BASE}/consents`, { kind, version: doc.version });
    setBusy(false);
    if (!res) return setError("Can't reach the server. Try again.");
    if (res.status >= 400) return setError(describe(res.data, res.status));
    onClose(true);
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose(false)}>
      <div role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <DialogHeader>
          <DialogTitle><span id={titleId}>{doc?.title ?? "Disclosure"}</span></DialogTitle>
          <DialogDescription>
            {sharing ? `Before this request, AutoGig needs your permission to share the details it needs with ${partnerLabel(kind.slice(13))}.`
              : "Read this before you continue. You can withdraw your agreement later under Privacy & consents."}
          </DialogDescription>
        </DialogHeader>
        {disclosures === null ? (
          <div role="status" className="space-y-2 text-sm text-muted-foreground">
            <p>Loading the disclosure…</p>
            <Button size="sm" variant="outline" onClick={reload}>Load again</Button>
          </div>
        ) : !doc ? (
          <p role="alert" className="text-sm text-destructive">This disclosure isn't available. Close this and try again later.</p>
        ) : (
          <div className="space-y-3 text-sm">
            <p className="max-h-56 overflow-y-auto rounded-md border bg-muted/40 p-3 text-xs leading-relaxed" tabIndex={0}>{doc.text}</p>
            <p className="text-xs text-muted-foreground">Version {doc.version}</p>
            <label className="flex items-start gap-2">
              <Checkbox checked={agree} onCheckedChange={setAgree} className="mt-0.5" />
              <span>{sharing ? `I allow AutoGig to share what this request needs with ${partnerLabel(kind.slice(13))}.` : "I have read this and agree."}
                <span className="sr-only"> ({consentLabel(kind, disclosures)})</span></span>
            </label>
            <ErrorText>{error}</ErrorText>
          </div>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={() => onClose(false)}>Not now</Button>
          <BusyButton busy={busy} disabled={!agree || !doc} onClick={() => void accept()}>Agree and continue</BusyButton>
        </DialogFooter>
      </div>
    </Dialog>
  );
}
