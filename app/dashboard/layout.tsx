"use client";
import { DashboardShell } from "@/components/dashboard/dashboard-shell";
import { RequireVerifiedEmail } from "@/components/auth/require-verified-email";
import { RoleGate } from "@/components/auth/role-gate";
import { adminNav } from "@/components/dashboard/nav-config";
import { FleetProvider } from "@/components/agents/fleet-provider";

export default function AdminDashboardLayout({ children }: { children: React.ReactNode }) {
  return (
    <RequireVerifiedEmail>
      {/* Agency URLs show an access-denied page to other roles. */}
      <RoleGate>
        {/* The provider shows server fleet state throughout the dashboard. */}
        <FleetProvider>
          <DashboardShell nav={adminNav} roleLabel="Administrator">
            {children}
          </DashboardShell>
        </FleetProvider>
      </RoleGate>
    </RequireVerifiedEmail>
  );
}
