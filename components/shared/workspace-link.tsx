"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { forwardRef, type ComponentPropsWithoutRef } from "react";

export function workspacePath(path: string, href: string) {
  if (!path.startsWith("/freelancer/")) return href;
  return href.replace(/^\/dashboard\/(agents|job-radar)(?=\/|$|[?#])/, "/freelancer/$1")
    .replace("/dashboard/gigs", "/freelancer/gig-radar")
    .replace("/dashboard/accounts", "/freelancer/connected-accounts")
    .replace("/dashboard/conversations", "/freelancer/messages")
    .replace("/dashboard/money/plan", "/freelancer/billing");
}
export default forwardRef<HTMLAnchorElement, ComponentPropsWithoutRef<typeof Link>>(function WorkspaceLink({ href, ...props }, ref) {
  const path = usePathname();
  return <Link ref={ref} href={typeof href === "string" ? workspacePath(path, href) : href} {...props} />;
});
export function useWorkspaceRouter() {
  const router = useRouter();
  const path = usePathname();
  return {
    ...router,
    push: (href: string) => router.push(workspacePath(path, href)),
    replace: (href: string) => router.replace(workspacePath(path, href)),
  };
}
