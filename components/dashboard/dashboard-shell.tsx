"use client";
import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  AlertTriangle,
  Bell,
  Bot,
  ChevronDown,
  ChevronRight,
  Gift,
  LogOut,
  Menu,
  MessagesSquare,
  Search,
  ShieldOff,
  ShieldCheck,
  User,
  X,
  Zap,
  Loader2,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useDemoStore } from "@/lib/demo-store";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { PhotoAvatar } from "@/components/shared/photo-picker";
import { API_URL } from "@/lib/api";
import { Dropdown, DropdownItem, DropdownLabel, DropdownSeparator } from "@/components/ui/dropdown";
import { ThemeToggle } from "@/components/theme-toggle";
import { useAuth, dashboardHomeFor, SIGNUP_WALL, type Role } from "@/lib/auth";
import { notifications as notificationsSeed } from "@/lib/mock-data";
import { useEntity } from "@/lib/use-entity";
import { useUnreadMessages } from "@/lib/messages";
import { MessagesPopup } from "@/components/messages/popup";
import { CoverOfferPrompt } from "@/components/capital/cover-offer-prompt";
import { PageTransition } from "@/components/page-transition";
import { adminNav, freelancerNav, investorNav, retiredTarget, type NavItem, type NavSection } from "./nav-config";
import { isSimulatedPath } from "@/lib/access";
import { SUBSCRIPTIONS_LIVE } from "@/lib/landing";

const ROLE_NAMES: Record<string, string> = { admin: "Administrator", freelancer: "Freelancer", investor: "Investor" };

export function DashboardShell({
  nav: navItems,
  roleLabel,
  children,
}: {
  nav: NavSection[];
  roleLabel: string;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, restored, logout, setRole, demoMode } = useAuth();
  // Banking, Marketplace, Capital and Token are simulated demonstrations: the server decides who may open them.
  const hideSimulated = !demoMode && user?.modules?.simulated === false;
  // Compliance areas are listed only for staff holding the permission (the server enforces it on every route).
  const permissions = user?.owner ? null : new Set(user?.permissions ?? []);
  const permissionKey = user?.owner ? "owner" : (user?.permissions ?? []).join(",");
  // A module page (the Protection & Benefits Center) is listed only when the server says this account may open it:
  // with the module off the server answers 404, so there is nothing to link to (also in the frontend-only demo).
  const modules = user?.modules;
  const moduleOpen = (item: NavItem) => (!item.module || (!demoMode && modules?.[item.module] === true))
    // Insurance is a section of the Protection & Benefits Center: list the placeholder only while that center is closed.
    && !(item.hideWithModule && !demoMode && modules?.[item.hideWithModule] === true);
  const nav = React.useMemo(
    () => (demoMode ? navItems.map((section) => ({ ...section, items: section.items.filter(moduleOpen) })) : navItems.map((section) => ({
      ...section,
      items: section.items
        .filter(moduleOpen)
        .filter((item) => !(hideSimulated && item.simulated))
        .filter((item) => !item.permission || permissions === null || permissions.has(item.permission)),
    }))).filter((section) => section.items.length > 0),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [navItems, demoMode, hideSimulated, permissionKey, modules?.protection]
  );
  // Demo-only pages open the live page that covers the same work (nav-config.ts). The agency targets mean nothing to a
  // freelancer or investor, who go to their own dashboard instead.
  const retired = demoMode ? null : retiredTarget(pathname);
  React.useEffect(() => {
    if (!retired || !user) return;
    const reachable = user.role === "admin" || user.owner || pathname.startsWith("/freelancer");
    router.replace(reachable ? retired : dashboardHomeFor(user.role));
  }, [retired, user, pathname, router]);
  // Live badges (unread messages) on the items that ask for one.
  const wantsMessages = navItems.some((section) => section.items.some((item) => item.live === "messages"));
  const unreadMessages = useUnreadMessages(!demoMode && wantsMessages && Boolean(user));
  const navWithBadges = React.useMemo(
    () => (unreadMessages > 0 ? nav.map((section) => ({
      ...section,
      items: section.items.map((item) => (item.live === "messages" ? { ...item, badge: unreadMessages > 99 ? "99+" : String(unreadMessages) } : item)),
    })) : nav),
    [nav, unreadMessages]
  );

  // Every API request reports whether the server answered (lib/api.ts).
  const [serverDown, setServerDown] = React.useState(false);
  React.useEffect(() => {
    const onStatus = (e: Event) => setServerDown(!(e as CustomEvent<{ ok: boolean }>).detail.ok);
    window.addEventListener("api:status", onStatus);
    return () => window.removeEventListener("api:status", onStatus);
  }, []);
  const demo = useDemoStore();
  const [open, setOpen] = React.useState(false);
  const [navQuery, setNavQuery] = React.useState("");
  const navMatches = navQuery.trim()
    ? nav.flatMap((section) => section.items).filter((item) =>
        item.label.toLowerCase().includes(navQuery.trim().toLowerCase())).slice(0, 6)
    : [];

  // Auth guard — when the dev bypass is off (NEXT_PUBLIC_DEV_BYPASS_AUTH=false),
  // unauthenticated visitors are sent to signup (launch wall) or login.
  // `restored` prevents a race where a valid stored session gets redirected
  // before AuthProvider finishes reading localStorage.
  React.useEffect(() => {
    if (restored && user === null) router.replace(SIGNUP_WALL ? "/signup" : "/login");
  }, [restored, user, router]);
  const notifications = useEntity("notifications", notificationsSeed);
  const unread = notifications.filter((n: any) => !n.read).length;
  const isPro = demo?.state.monetization?.plan === "pro";
  const bidCredits = demo?.state.monetization?.bidCredits ?? 0;
  const growth = demo?.state.growth;
  const trialLeft = growth ? Math.max(0, Math.ceil(growth.trialDays - (Date.now() - Date.parse(growth.trialStartedAt)) / 86400000)) : 0;

  const switchRole = (r: Role) => {
    setRole(r);
    router.push(dashboardHomeFor(r));
  };

  const SidebarContent = (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center gap-2 border-b px-5">
        <Link href="/" className="flex items-center gap-2 font-bold">
          <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-white">
            <Bot className="size-4" />
          </span>
          AutoGig
        </Link>
      </div>
      <nav className="flex-1 space-y-5 overflow-y-auto p-4">
        {navWithBadges.map((section: any) => (
          <NavGroup
            key={section.title}
            section={section}
            pathname={pathname}
            onNavigate={() => setOpen(false)}
          />
        ))}
      </nav>
    </div>
  );

  // Compact icon rail — desktop. Radically slimmer than the old labeled sidebar.
  const IconRail = (
    <div className="flex h-full flex-col items-center py-3">
      <Link href="/" title="AutoGig" className="mb-2">
        <span className="glow-primary animate-glow-pulse flex size-10 items-center justify-center rounded-xl bg-primary text-white">
          <Bot className="size-5" />
        </span>
      </Link>
      <nav className="mt-2 flex flex-1 flex-col items-center gap-1 overflow-y-auto">
        {navWithBadges.map((section, si) => (
          <div key={section.title} className="flex flex-col items-center gap-1">
            {si > 0 && <div className="my-2 h-px w-6 bg-border" />}
            {section.items.map((item: any) => {
              const active = isActive(pathname, item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  prefetch={false}
                  title={item.label}
                  className={cn(
                    "relative flex size-10 items-center justify-center rounded-xl transition-all duration-200 hover:scale-105 active:scale-95",
                    active
                      ? "bg-primary/15 text-primary ring-1 ring-primary/40 shadow-[0_0_12px_hsl(var(--primary)/0.5)]"
                      : "text-muted-foreground hover:bg-accent hover:text-foreground"
                  )}
                >
                  <item.icon className="size-[18px]" />
                  {item.badge && (
                    <span className="absolute -right-0.5 -top-0.5 flex size-4 items-center justify-center rounded-full bg-destructive text-[9px] font-bold text-destructive-foreground">
                      {item.badge}
                    </span>
                  )}
                  {active && <span className="absolute -left-3 top-1/2 h-5 w-1 -translate-y-1/2 rounded-r-full bg-primary" />}
                </Link>
              );
            })}
          </div>
        ))}
      </nav>
    </div>
  );

  return (
    <div className="aurora flex h-screen overflow-hidden bg-background supports-[height:100dvh]:h-dvh">
      {/* Desktop icon rail */}
      <aside className="hidden w-[68px] shrink-0 border-r border-border/60 bg-card/80 backdrop-blur-xl lg:block">{IconRail}</aside>

      {/* Mobile sidebar */}
      {open && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div className="animate-fade-in absolute inset-0 bg-black/50 backdrop-blur-sm" onClick={() => setOpen(false)} />
          <aside className="animate-drawer-in absolute left-0 top-0 h-full w-64 bg-card shadow-xl">
            <button aria-label="Close navigation" className="absolute right-3 top-4 z-10 rounded-md p-1 text-muted-foreground hover:bg-accent hover:text-foreground" onClick={() => setOpen(false)}>
              <X className="size-5" />
            </button>
            {SidebarContent}
          </aside>
        </div>
      )}

      <div className="flex flex-1 flex-col overflow-hidden">
        {/* Topbar — floating glass */}
        <header className="relative z-30 flex h-14 shrink-0 items-center gap-2 border-b border-border bg-card px-3 pt-[env(safe-area-inset-top)] box-content sm:gap-3 sm:px-4 md:h-14">
          <button aria-label="Open navigation" className="rounded-md p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground lg:hidden" onClick={() => setOpen(true)}>
            <Menu className="size-5" />
          </button>

          <form className="relative hidden max-w-sm flex-1 md:block" role="search"
            onSubmit={(event) => {
              event.preventDefault();
              if (navMatches[0]) {
                router.push(navMatches[0].href);
                setNavQuery("");
              }
            }}>
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input aria-label="Find a page" placeholder="Find a page..." className="pl-9"
              value={navQuery} onChange={(event) => setNavQuery(event.target.value)}
              onKeyDown={(event) => { if (event.key === "Escape") setNavQuery(""); }} />
            {navQuery.trim() && (
              <div className="animate-scale-in absolute inset-x-0 top-full z-50 mt-1 rounded-md border bg-popover p-1 shadow-lg">
                {navMatches.length ? navMatches.map((item) => (
                  <Link key={item.href} href={item.href} prefetch={false} onClick={() => setNavQuery("")}
                    className="block rounded px-3 py-2 text-sm hover:bg-accent focus:bg-accent">
                    {item.label}
                  </Link>
                )) : <p className="px-3 py-2 text-sm text-muted-foreground">No matching page</p>}
              </div>
            )}
          </form>

          <div className="ml-auto flex items-center gap-1.5">
            {/* Trial countdown */}
            {SUBSCRIPTIONS_LIVE && roleLabel === "Administrator" && !isPro && growth && trialLeft > 0 && (
              <Link href="/dashboard/refer" className="hidden md:block">
                <Button
                  variant="outline"
                  size="sm"
                  className={cn("gap-1.5", trialLeft <= 1 && "border-destructive/50 text-destructive")}
                  title="Trial — share or refer to extend to 7 days"
                >
                  <Gift className="size-4" />
                  {trialLeft}d trial
                </Button>
              </Link>
            )}

            {/* Plan / credits */}
            {roleLabel === "Administrator" && (
              <Link href="/dashboard/money" className="hidden md:block">
                <Button
                  variant={isPro ? "default" : "outline"}
                  size="sm"
                  className={cn("gap-1.5", !isPro && bidCredits <= 3 && "border-destructive/50 text-destructive")}
                  title="Plan & credits"
                >
                  <Zap className="size-4" />
                  {isPro ? "Pro" : `${bidCredits} bids left`}
                </Button>
              </Link>
            )}

            <ThemeToggle />

            {/* Messages on phones and tablets: the floating Messages button is desktop-only (components/messages/popup.tsx). */}
            {!demoMode && API_URL && user && wantsMessages && (user.role === "freelancer" || user.role === "admin") && (
              <Button asChild variant="ghost" size="icon" className="relative lg:hidden">
                <Link href={user.role === "freelancer" ? "/freelancer/messages" : "/dashboard/pool?tab=messages"} prefetch={false}
                  aria-label={unreadMessages ? `Messages, ${unreadMessages} unread` : "Messages"} data-testid="topbar-messages">
                  <MessagesSquare className="size-5" />
                  {unreadMessages > 0 && (
                    <span className="absolute right-1 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-bold text-destructive-foreground">
                      {unreadMessages > 99 ? "99+" : unreadMessages}
                    </span>
                  )}
                </Link>
              </Button>
            )}

            {/* Notifications */}
            <Dropdown
              trigger={
                <Button variant="ghost" size="icon" className="relative" aria-label="Notifications">
                  <Bell className="size-5" />
                  {unread > 0 && (
                    <span className="absolute right-1.5 top-1.5 flex size-4 items-center justify-center rounded-full bg-destructive text-[10px] font-bold text-destructive-foreground">
                      {unread}
                    </span>
                  )}
                </Button>
              }
              className="w-80"
            >
              <DropdownLabel>Notifications</DropdownLabel>
              {notifications.slice(0, 4).map((n: any) => (
                <DropdownItem key={n.id} className="flex-col items-start">
                  <span className="text-sm font-medium">{n.title}</span>
                  <span className="text-xs text-muted-foreground">{n.body}</span>
                </DropdownItem>
              ))}
              <DropdownSeparator />
              <Link href={`${basePath(pathname)}/notifications`}>
                <DropdownItem className="justify-center text-primary">View all</DropdownItem>
              </Link>
            </Dropdown>

            {/* User menu */}
            <Dropdown
              trigger={
                <button className="flex items-center gap-2 rounded-lg px-2 py-1.5 hover:bg-accent">
                  <PhotoAvatar name={user?.name ?? "User"} size={32} />
                  <div className="hidden text-left sm:block">
                    <p className="text-sm font-medium leading-tight">{user?.name}</p>
                    <p className="text-xs text-muted-foreground">{user ? ROLE_NAMES[user.role] ?? roleLabel : roleLabel}</p>
                  </div>
                  <ChevronDown className="size-4 text-muted-foreground" />
                </button>
              }
              className="w-56"
            >
              <DropdownLabel>{user?.email}</DropdownLabel>
              <DropdownSeparator />
              {demoMode && (
                <>
                  <DropdownLabel>Switch role (demo)</DropdownLabel>
                  <DropdownItem onClick={() => switchRole("admin")}>Admin Dashboard</DropdownItem>
                  <DropdownItem onClick={() => switchRole("freelancer")}>Freelancer Dashboard</DropdownItem>
                  <DropdownItem onClick={() => switchRole("investor")}>Investor Portal</DropdownItem>
                  <DropdownSeparator />
                </>
              )}
              <Link href={`${basePath(pathname)}/profile`}>
                <DropdownItem>
                  <User className="size-4" /> My Profile
                </DropdownItem>
              </Link>
              <DropdownItem onClick={() => { logout(); router.push("/login"); }}>
                <LogOut className="size-4" /> Log out
              </DropdownItem>
            </Dropdown>
          </div>
        </header>

        {/* Bottom padding keeps the last row clear of the AutoBot button, which also steps aside while scrolling down on phones. */}
        <main className="flex-1 overflow-y-auto overscroll-contain p-3 pb-[calc(4.5rem+env(safe-area-inset-bottom))] sm:p-4 sm:pb-[calc(4.5rem+env(safe-area-inset-bottom))] md:p-5 md:pb-28">
          {demo?.conflict && !demoMode && (
            <div role="alert" className="mx-auto mb-4 flex max-w-7xl flex-wrap items-center gap-3 rounded-lg border border-destructive/40 bg-destructive/10 px-4 py-2.5 text-sm">
              <AlertTriangle className="size-4 shrink-0 text-destructive" />
              <span className="min-w-0 flex-1">
                This workspace was changed in another tab or device, so your latest change here was <strong>not saved</strong> and
                nothing more will be saved from this page. Reload to get the latest version, then redo that change.
              </span>
              <Button size="sm" onClick={() => window.location.reload()}>Reload now</Button>
            </div>
          )}
          {serverDown && !demoMode && (
            <div role="alert" className="mx-auto mb-4 flex max-w-7xl items-center gap-2 rounded-lg border border-warning/40 bg-warning/10 px-4 py-2.5 text-sm">
              <AlertTriangle className="size-4 shrink-0 text-warning" />
              Can&apos;t reach the server — some data may be missing or out of date, and changes you make now may not be saved.
            </div>
          )}
          {isSimulatedPath(pathname) && !retired && (
            <div role="note" data-testid="simulated-banner" className="mx-auto mb-4 flex max-w-7xl items-start gap-2 rounded-lg border bg-muted/40 px-3 py-2 text-xs sm:text-sm">
              <AlertTriangle className="mt-0.5 size-4 shrink-0 text-primary" />
              <span>
                <strong>Simulated demonstration.</strong> Banking, Marketplace, Capital and the pool token record entries in AutoGig&apos;s own ledger.
                They are not financial services, hold no money in escrow, and no real money moves. Nothing here is a bank, investment or insurance product.
              </span>
            </div>
          )}
          <PageTransition>
            <div className="mx-auto max-w-7xl">
              {retired || (!demoMode && !user) ? (
                // Not signed in (or the session is still being restored): never mount the page, so it
                // can't fire data requests that would only come back 401. The redirect to login is above.
                <div role="status" className="flex justify-center py-16"><Loader2 className="size-6 animate-spin text-primary" /></div>
              ) : (
                children
              )}
            </div>
          </PageTransition>
        </main>
        {!demoMode && user && <MessagesPopup role={user.role} />}
        <CoverOfferPrompt />
      </div>
    </div>
  );
}

const NAV_HREFS = [...adminNav, ...freelancerNav, ...investorNav].flatMap((section) => section.items.map((item) => item.href));

const matches = (pathname: string, href: string) =>
  pathname === href || (href.split("/").length > 2 && pathname.startsWith(`${href}/`));

/** A nav item stays highlighted on its sub-pages (a job's detail page, etc.), unless a deeper nav entry
 *  owns the page (/dashboard/protection/admin highlights only itself). Portal roots like /freelancer only match exactly. */
function isActive(pathname: string, href: string) {
  return matches(pathname, href) && !NAV_HREFS.some((h) => h.startsWith(`${href}/`) && matches(pathname, h));
}

function basePath(pathname: string) {
  if (pathname.startsWith("/freelancer")) return "/freelancer";
  return "/dashboard";
}

function NavGroup({
  section,
  pathname,
  onNavigate,
}: {
  section: NavSection;
  pathname: string;
  onNavigate: () => void;
}) {
  const hasActive = section.items.some((i: any) => isActive(pathname, i.href));
  const [open, setOpen] = React.useState(section.defaultOpen ?? hasActive ?? false);

  const Items = (
    <div className="space-y-1">
      {section.items.map((item: any) => {
        const active = isActive(pathname, item.href);
        return (
          <Link
            key={item.href}
            href={item.href}
            prefetch={false}
            onClick={onNavigate}
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              active
                ? "bg-primary text-primary-foreground shadow-sm"
                : "text-muted-foreground hover:bg-accent hover:text-foreground"
            )}
          >
            <item.icon className="size-4 shrink-0" />
            <span className="flex-1 truncate">{item.label}</span>
            {item.badge && (
              <Badge variant={active ? "secondary" : "destructive"} className="h-5 px-1.5">
                {item.badge}
              </Badge>
            )}
          </Link>
        );
      })}
    </div>
  );

  if (section.collapsible) {
    return (
      <div>
        <button
          onClick={() => setOpen((v) => !v)}
          className="mb-1 flex w-full items-center gap-1 px-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground transition-colors hover:text-foreground"
        >
          <ChevronRight className={cn("size-3.5 transition-transform", open && "rotate-90")} />
          {section.title}
        </button>
        {open && Items}
      </div>
    );
  }

  return (
    <div>
      <p className="mb-2 px-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
        {section.title}
      </p>
      {Items}
    </div>
  );
}
