import type { LucideIcon } from "lucide-react";
import { SUBSCRIPTIONS_LIVE } from "@/lib/landing";
import {
  LayoutDashboard,
  Gauge,
  Bot,
  Briefcase,
  Gavel,
  Megaphone,
  Users,
  FileText,
  ListChecks,
  Network,
  UsersRound,
  MessagesSquare,
  Mic,
  ShieldCheck,
  CreditCard,
  BarChart3,
  TrendingUp,
  Settings,
  Plug,
  ScrollText,
  Bell,
  UserCog,
  User,
  Wallet,
  DollarSign,
  FolderKanban,
  Files,
  Receipt,
  Command,
  UserPlus,
  ClipboardCheck,
  Rocket,
  Radar,
  Gift,
  Zap,
  PackageCheck,
  Landmark,
  Coins,
  HandCoins,
  BadgeCheck,
  Scale,
  CircleDollarSign,
  LifeBuoy,
  ShieldPlus,
} from "lucide-react";

export type NavItem = {
  href: string; label: string; icon: LucideIcon; badge?: string; simulated?: boolean;
  /** Shown only to accounts holding this compliance permission (owners hold all). */
  permission?: string;
  /** Show a live count as the badge: "messages" = unread freelancer/agency messages (lib/messages.ts). */
  live?: "messages";
  /** Listed only when the session's `modules[module]` is true (the server's switch for that area). */
  module?: "protection";
  /** Hidden when the session's `modules[module]` is true: a placeholder that the module's own page replaces. */
  hideWithModule?: "protection";
};
export type NavSection = {
  title: string;
  items: NavItem[];
  /** Render as a collapsible group (used for the "Advanced" power-user menu). */
  collapsible?: boolean;
  /** Initial open state when collapsible. Defaults to collapsed. */
  defaultOpen?: boolean;
};

/**
 * Pages that only show the shared demo dataset (or nothing yet). The backend doesn't serve that data to real accounts
 * (see backend/app/main.py), so outside the frontend-only demo they aren't listed and their URLs open the live page
 * that covers the same work. In the demo they still render.
 */
export const RETIRED_ROUTES: Record<string, string> = {
  "/dashboard/arbitrage": "/dashboard/pool",
  "/dashboard/bidding": "/dashboard/gigs",
  "/dashboard/calendar": "/dashboard/pool?tab=contracts",
  "/dashboard/clients": "/dashboard/conversations",
  "/dashboard/contracts": "/dashboard/pool?tab=contracts",
  "/dashboard/freelancers": "/dashboard/pool",
  "/dashboard/hitl": "/dashboard/agents/approvals",
  "/dashboard/job-hunter": "/dashboard/job-radar",
  "/dashboard/margins": "/dashboard/analytics/earnings",
  "/dashboard/marketing": "/dashboard/growth",
  "/dashboard/milestones": "/dashboard/pool?tab=contracts",
  "/dashboard/personas": "/dashboard/profile",
  "/dashboard/portfolio": "/dashboard/profile",
  "/freelancer/qa": "/freelancer/contracts",
};

/** Where a retired page sends the visitor, or null for a live page. */
export const retiredTarget = (path: string): string | null =>
  Object.entries(RETIRED_ROUTES).find(([r]) => path === r || path.startsWith(`${r}/`))?.[1] ?? null;

export const adminNav: NavSection[] = [
  {
    title: "Workspace",
    items: [
      { href: "/dashboard/command", label: "Dashboard", icon: Command },
      { href: "/dashboard/agents", label: "Agent Fleet", icon: Bot },
      { href: "/dashboard/job-radar", label: "Job Radar", icon: Radar },
      { href: "/dashboard/gigs", label: "Gig Radar", icon: Briefcase },
      { href: "/dashboard/orders", label: "Orders", icon: PackageCheck },
      { href: "/dashboard/pool?tab=contracts", label: "Contracts", icon: FolderKanban },
      { href: "/dashboard/pool", label: "Freelancer Pool", icon: Users, live: "messages" },
      { href: "/dashboard/connected-accounts", label: "Connected Accounts", icon: Plug },
    ],
  },
  {
    title: "Finance",
    items: [
      { href: "/dashboard/money", label: "Money", icon: DollarSign },
      { href: "/dashboard/banking", label: "Banking", icon: Wallet, simulated: true },
      // Insurance is a section of Protection & Benefits: the placeholder shows only while that center is closed.
      { href: "/dashboard/protection", label: "Protection & Benefits", icon: LifeBuoy, module: "protection" },
      { href: "/dashboard/insurance", label: "Insurance", icon: ShieldCheck, simulated: true, hideWithModule: "protection" },
      { href: "/dashboard/marketplace", label: "Marketplace", icon: Coins, simulated: true },
      { href: "/dashboard/capital", label: "Capital", icon: Landmark, simulated: true },
      { href: "/dashboard/protection/admin", label: "Benefits admin", icon: ShieldPlus, module: "protection", permission: "protection.view" },
      { href: "/dashboard/compliance", label: "Compliance", icon: Scale, permission: "compliance.view" },
      { href: "/dashboard/crypto-pools", label: "Crypto pools", icon: CircleDollarSign, permission: "compliance.view" },
    ],
  },
  {
    title: "Grow",
    items: [
      { href: "/dashboard/refer", label: SUBSCRIPTIONS_LIVE ? "Refer & Extend" : "Refer & Share", icon: Gift },
      { href: "/dashboard/growth", label: "Outreach", icon: Megaphone },
      { href: "/dashboard/onboarding", label: "Client Onboarding", icon: UserPlus },
    ],
  },
  {
    title: "Advanced",
    collapsible: true,
    items: [
      { href: "/dashboard/profile", label: "My Profile", icon: User },
      { href: "/dashboard/settings", label: "Settings", icon: Settings },
      { href: "/dashboard/account-settings", label: "Account settings", icon: UserCog },
      { href: "/dashboard/users", label: "Team & Invites", icon: UserCog },
      { href: "/dashboard/integrations", label: "Integrations", icon: Plug },
      { href: "/dashboard/security", label: "Security & API", icon: ShieldCheck },
      { href: "/dashboard/your-data", label: "Account & data", icon: FileText },
      { href: "/dashboard/analytics", label: "Analytics", icon: BarChart3 },
      { href: "/dashboard/audit-log", label: "Audit Log", icon: ScrollText },
    ],
  },
];

export const freelancerNav: NavSection[] = [
  {
    title: "Work",
    items: [
      { href: "/freelancer", label: "Dashboard", icon: LayoutDashboard },
      { href: "/freelancer/agents", label: "Agent Fleet", icon: Bot },
      { href: "/freelancer/job-radar", label: "Job Radar", icon: Radar },
      { href: "/freelancer/gig-radar", label: "Gig Radar", icon: Briefcase },
      { href: "/freelancer/contracts", label: "My Contracts", icon: FolderKanban },
      { href: "/freelancer/messages", label: "Messages", icon: MessagesSquare, live: "messages" },
      { href: "/freelancer/connected-accounts", label: "Connected Accounts", icon: Plug },
    ],
  },
  {
    // Same order and icons as the agency Finance section for the shared areas.
    title: "Finance",
    items: [
      { href: "/freelancer/earnings", label: "Money & Earnings", icon: DollarSign },
      { href: "/freelancer/banking", label: "Banking", icon: Wallet, simulated: true },
      { href: "/freelancer/protection", label: "Protection & Benefits", icon: LifeBuoy, module: "protection" },
      { href: "/freelancer/insurance", label: "Insurance", icon: ShieldCheck, simulated: true, hideWithModule: "protection" },
      { href: "/freelancer/billing", label: "Billing & Plan", icon: CreditCard },
    ],
  },
  {
    title: "Account",
    items: [
      { href: "/freelancer/profile", label: "My Profile", icon: User },
      { href: "/freelancer/settings", label: "Settings", icon: Settings },
      { href: "/freelancer/your-data", label: "Account & data", icon: ShieldCheck },
    ],
  },
];

export const investorNav: NavSection[] = [
  {
    title: "Historical records",
    items: [
      { href: "/investor", label: "Portfolio", icon: Landmark, simulated: true },
      { href: "/investor/marketplace/portfolio", label: "Marketplace portfolio", icon: TrendingUp, simulated: true },
      { href: "/investor/marketplace/agreements", label: "Agreements", icon: HandCoins, simulated: true },
      { href: "/investor/banking/transactions", label: "Transactions", icon: Wallet, simulated: true },
      { href: "/investor/banking/statements", label: "Statements", icon: Coins, simulated: true },
    ],
  },
  {
    title: "Account",
    items: [{ href: "/investor/your-data", label: "Account & data", icon: ShieldCheck }],
  },
];
