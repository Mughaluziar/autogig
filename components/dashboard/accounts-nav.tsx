"use client";
import { usePathname } from "next/navigation";
import { Plug, Store, Workflow } from "lucide-react";
import { SubNav } from "@/components/radar/bits";

/**
 * Agencies have three related account pages (marketplace profiles, gig drafts and platform setup, server integrations).
 * One tab strip ties them together; freelancers only have Connected Accounts, so nothing renders for them.
 */
export function AccountsNav({ className }: { className?: string }) {
  const pathname = usePathname() ?? "";
  if (!pathname.startsWith("/dashboard/")) return null;
  return (
    <SubNav className={className} items={[
      { href: "/dashboard/connected-accounts", label: "Marketplace profiles", icon: Plug },
      { href: "/dashboard/accounts", label: "Gigs & setup", icon: Store },
      { href: "/dashboard/integrations", label: "Integrations", icon: Workflow },
    ]} />
  );
}
