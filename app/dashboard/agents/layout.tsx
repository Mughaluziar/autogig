"use client";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { FleetNav } from "@/components/agents/fleet-nav";
import { CopilotLauncher } from "@/components/agents/copilot";
import { fleetRoutes } from "@/components/agents/fleet-routes";

/** Agent Fleet pages share the fleet from the area layout (app/dashboard/layout.tsx or app/freelancer/layout.tsx: one
 *  scheduler for the whole dashboard); this adds the fleet nav and Copilot. Freelancers reuse it under /freelancer/agents. */
export default function AgentsLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { user } = useAuth();
  return (
    <>
      <FleetNav />
      {children}
      {/* The control center shows Copilot inline on desktop. */}
      <CopilotLauncher hideOnDesktop={pathname === fleetRoutes(pathname).base} userName={user?.name} />
    </>
  );
}
