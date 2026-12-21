"use client";
import { usePathname } from "next/navigation";
import type { Kind } from "./types";

/**
 * Job Radar and Gigs are one experience for both account types: agencies open them under /dashboard, freelancers
 * under /freelancer/job-radar and /freelancer/gig-radar. These links follow the area the radar is open in.
 */
export function radarLinks(pathname: string) {
  const freelancer = pathname === "/freelancer" || pathname.startsWith("/freelancer/");
  const BASE: Record<Kind, string> = freelancer
    ? { job: "/freelancer/job-radar", gig: "/freelancer/gig-radar" }
    : { job: "/dashboard/job-radar", gig: "/dashboard/gigs" };
  const listingHref = (kind: Kind, id: string) => `${BASE[kind]}/${encodeURIComponent(id)}`;
  const applyHref = (kind: Kind, id: string) => `${listingHref(kind, id)}/apply`;
  return { freelancer, BASE, listingHref, applyHref };
}

export const useRadarLinks = () => radarLinks(usePathname() ?? "");
