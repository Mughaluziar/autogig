"use client";
import * as React from "react";
import { Scale } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmptyState } from "@/components/shared/empty-state";
import { API_URL } from "@/lib/api";
import { useFetch, usePermissions, type Overview } from "@/lib/compliance";
import { UserCaseContext } from "./common";
import { ConfigPanel } from "./config";
import { OverviewPanel, UserCaseDialog } from "./overview";
import { AuditPanel, DisputesPanel, ProvidersPanel, StaffPanel } from "./panels";
import { ApprovalsPanel, FlagsPanel, VerificationsPanel } from "./queues";

const TABS = ["overview", "approvals", "verifications", "flags", "disputes", "config", "audit", "providers", "staff"] as const;

/** The compliance console: queues to work, configuration, audit and provider readiness. Staff only. */
export function ComplianceConsole() {
  const { can } = usePermissions();
  const allowed = can("compliance.view");
  const overview = useFetch<Overview>(allowed && API_URL ? "/api/compliance/overview" : null);
  const [tab, setTab] = React.useState<string>("overview");
  const [caseUser, setCaseUser] = React.useState<string | null>(null);
  // ?tab=approvals opens a tab directly (links from notifications and the overview).
  React.useEffect(() => {
    const t = new URLSearchParams(window.location.search).get("tab");
    if (t && (TABS as readonly string[]).includes(t)) setTab(t);
  }, []);
  const go = React.useCallback((t: string) => {
    setTab(t);
    window.history.replaceState(null, "", `?tab=${t}`);
  }, []);
  if (!API_URL) {
    return <EmptyState icon={<Scale className="size-6" />} title="Needs the backend"
      description="The compliance console reads the server's records, so it isn't available in the frontend-only demo." />;
  }
  if (!allowed) {
    return <EmptyState icon={<Scale className="size-6" />} title="Staff only"
      description="The compliance console is for staff with a compliance role. A platform owner can grant one." />;
  }
  const o = overview.data;
  const count = (n: number | undefined) => (n ? <Badge variant="warning" className="ml-1.5 px-1.5">{n}</Badge> : null);
  const refresh = overview.refresh;
  return (
    <UserCaseContext.Provider value={setCaseUser}>
      <div className="mb-4 flex flex-wrap items-center gap-2 text-xs">
        <Badge variant="warning">Simulated settlement</Badge>
        {o && <Badge variant={o.approvals.dualControl ? "success" : "destructive"}>Dual control {o.approvals.dualControl ? "on" : "OFF"}</Badge>}
        {o && <Badge variant={o.providers.allSimulated ? "secondary" : "default"}>{o.providers.allSimulated ? "All providers simulated" : "Live provider selected"}</Badge>}
        {o && <span className="text-muted-foreground">Updated {o.asOf.slice(11, 16)} UTC</span>}
      </div>
      <Tabs value={tab} onValueChange={go}>
        <div className="-mx-1 mb-4 overflow-x-auto px-1">
          <TabsList className="w-max">
            <TabsTrigger value="overview">Overview</TabsTrigger>
            <TabsTrigger value="approvals">Approvals{count(o?.approvals.open)}</TabsTrigger>
            <TabsTrigger value="verifications">Verifications{count(o ? o.verification.inReview + o.verification.legacyPending : 0)}</TabsTrigger>
            <TabsTrigger value="flags">Risk flags{count(o?.flags.open)}</TabsTrigger>
            <TabsTrigger value="disputes">Disputes{count(o?.disputes.open)}</TabsTrigger>
            <TabsTrigger value="config">Fees &amp; policy</TabsTrigger>
            <TabsTrigger value="audit">Audit log</TabsTrigger>
            <TabsTrigger value="providers">Providers &amp; ledger</TabsTrigger>
            <TabsTrigger value="staff">Staff</TabsTrigger>
          </TabsList>
        </div>
        <TabsContent value="overview"><OverviewPanel data={o} go={go} /></TabsContent>
        <TabsContent value="approvals"><ApprovalsPanel onChanged={refresh} /></TabsContent>
        <TabsContent value="verifications"><VerificationsPanel onChanged={refresh} /></TabsContent>
        <TabsContent value="flags"><FlagsPanel onChanged={refresh} /></TabsContent>
        <TabsContent value="disputes"><DisputesPanel onChanged={refresh} /></TabsContent>
        <TabsContent value="config"><ConfigPanel onChanged={refresh} /></TabsContent>
        <TabsContent value="audit"><AuditPanel /></TabsContent>
        <TabsContent value="providers"><ProvidersPanel onChanged={refresh} /></TabsContent>
        <TabsContent value="staff"><StaffPanel /></TabsContent>
      </Tabs>
      {caseUser && <UserCaseDialog userId={caseUser} onClose={() => setCaseUser(null)} />}
    </UserCaseContext.Provider>
  );
}
