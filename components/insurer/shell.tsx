"use client";
import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { BarChart3, FileText, Inbox, LayoutDashboard, LogOut, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/insurer", label: "Overview", icon: LayoutDashboard },
  { href: "/insurer/products", label: "Products", icon: FileText },
  { href: "/insurer/applications", label: "Applications", icon: Inbox },
  { href: "/insurer/analytics", label: "Analytics", icon: BarChart3 },
];

/** Own light shell for insurance partners: they never see agency or freelancer navigation. */
export function InsurerShell({ children }: { children: React.ReactNode }) {
  const { user, restored, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  React.useEffect(() => { if (restored && !user) router.replace("/login?next=/insurer"); }, [restored, user, router]);
  if (!restored || !user) return <p role="status" className="p-10 text-center text-sm text-muted-foreground">Loading…</p>;
  return (
    <div className="min-h-screen bg-background">
      <header className="sticky top-0 z-30 border-b bg-background/85 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-2.5">
          <Link href="/insurer" className="flex items-center gap-2 font-semibold">
            <span className="flex size-8 items-center justify-center rounded-xl bg-gradient-to-br from-violet-600 to-emerald-500 text-white"><ShieldCheck className="size-4" /></span>
            Insurance partner portal
          </Link>
          <nav aria-label="Partner portal" className="order-3 flex w-full gap-1 overflow-x-auto sm:order-none sm:w-auto">
            {NAV.map(({ href, label, icon: Icon }) => {
              const active = href === "/insurer" ? pathname === href : pathname.startsWith(href);
              return (
                <Link key={href} href={href} aria-current={active ? "page" : undefined}
                  className={cn("flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium", active ? "bg-primary/10 text-primary" : "text-muted-foreground hover:text-foreground")}>
                  <Icon className="size-4" />{label}
                </Link>
              );
            })}
          </nav>
          <div className="ml-auto flex items-center gap-2 text-xs text-muted-foreground">
            <span className="hidden sm:inline">{user.email}</span>
            <Button size="sm" variant="ghost" onClick={() => { logout(); router.replace("/login"); }}><LogOut /> Sign out</Button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl space-y-6 px-4 py-6 pb-16">{children}</main>
    </div>
  );
}
