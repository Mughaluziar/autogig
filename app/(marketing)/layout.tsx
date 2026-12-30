"use client";
import { usePathname } from "next/navigation";
import { BetaNotice } from "@/components/beta-notice";
import { SiteHeader } from "@/components/marketing/site-header";
import { SiteFooter } from "@/components/marketing/site-footer";

export default function MarketingLayout({ children }: { children: React.ReactNode }) {
  if (usePathname() === "/") return children;
  return (
    <div className="dark flex min-h-screen flex-col bg-background text-foreground [color-scheme:dark]">
      <SiteHeader />
      <BetaNotice />
      <main className="flex-1">{children}</main>
      <SiteFooter />
    </div>
  );
}
