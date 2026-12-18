"use client";
import { DashboardShell } from "@/components/dashboard/dashboard-shell";
import { RequireVerifiedEmail } from "@/components/auth/require-verified-email";
import { RoleGate } from "@/components/auth/role-gate";
import { freelancerNav } from "@/components/dashboard/nav-config";
import { FleetProvider } from "@/components/agents/fleet-provider";

export default function FreelancerLayout({ children }: { children: React.ReactNode }) {
  return (
    <RequireVerifiedEmail>
      <RoleGate>
        <FleetProvider>
          <DashboardShell nav={freelancerNav} roleLabel="Freelancer">
            {children}
          </DashboardShell>
        </FleetProvider>
      </RoleGate>
    </RequireVerifiedEmail>
  );
}
