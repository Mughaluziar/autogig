"use client";
import { usePathname } from "next/navigation";

/**
 * Agent Fleet is one experience for agencies and freelancers (the fleet API serves both). The pages live under
 * /dashboard/agents for agencies and /freelancer/agents for freelancers; this returns the right links for the area
 * the fleet is open in, so the shared components never send a freelancer to an agency-only page.
 */
export function fleetRoutes(pathname: string) {
  const freelancer = pathname === "/freelancer" || pathname.startsWith("/freelancer/");
  const base = freelancer ? "/freelancer/agents" : "/dashboard/agents";
  return {
    freelancer,
    base,
    approvals: `${base}/approvals`,
    runs: `${base}/runs`,
    templates: `${base}/templates`,
    guardrails: `${base}/guardrails`,
    create: `${base}/new`,
    agent: (id: string) => `${base}/${id}`,
    jobRadar: freelancer ? "/freelancer/job-radar" : "/dashboard/job-radar",
    inbox: freelancer ? "/freelancer/messages" : "/dashboard/conversations",
    accounts: freelancer ? "/freelancer/connected-accounts" : "/dashboard/accounts",
    accountsLabel: freelancer ? "Connected accounts" : "Accounts & Gigs",
  };
}

export type FleetRoutes = ReturnType<typeof fleetRoutes>;

export function useFleetRoutes(): FleetRoutes {
  return fleetRoutes(usePathname() ?? "");
}

/** True on any Agent Fleet page, for either account type. */
export const isFleetPath = (pathname: string) =>
  pathname.startsWith("/dashboard/agents") || pathname.startsWith("/freelancer/agents");
