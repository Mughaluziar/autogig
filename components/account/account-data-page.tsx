"use client";
import Link from "next/link";
import { Download, KeyRound, Mail, ShieldCheck, Trash2, UserRound } from "lucide-react";
import { Button } from "@/components/ui/button";
import { EmailSection, NameSection } from "@/components/account/profile-form";
import { DeleteSection, ExportSection, PrivacySection } from "@/components/account/your-data";
import { JumpNav, type JumpItem } from "@/components/shared/jump-nav";
import { SectionHero } from "@/components/shared/section-hero";
import { useAuth } from "@/lib/auth";

const SECTIONS: JumpItem[] = [
  { id: "personal", label: "Personal info", icon: UserRound },
  { id: "email", label: "Sign-in email", icon: Mail },
  { id: "privacy", label: "Privacy", icon: ShieldCheck },
  { id: "export", label: "Download data", icon: Download },
  { id: "delete", label: "Delete account", icon: Trash2, tone: "danger" },
];

/** Account & data: the person's name and sign-in email, privacy, export and deletion, on one page with section nav. */
export function AccountDataPage({ settingsHref }: { settingsHref?: string }) {
  const { user } = useAuth();
  return (
    <div className="space-y-4 sm:space-y-5">
      <SectionHero eyebrow="Account" icon={UserRound} title="Account &" accent="data"
        description="Correct your name, change your sign-in email, download everything we hold about you, or delete your account."
        actions={settingsHref ? <Button asChild variant="outline" size="sm"><Link href={settingsHref}><KeyRound /> Security settings</Link></Button> : undefined}
        pulse={user ? [
          { label: "Signed in as", value: user.name || "—" },
          { label: "Email", value: user.emailVerified === false ? "Not verified" : "Verified", tone: user.emailVerified === false ? "warning" : "success" },
          { label: "Sign-in", value: user.hasPassword === false ? "Social only" : "Password" },
        ] : undefined} />
      <div className="block lg:grid lg:grid-cols-[220px,minmax(0,1fr)] lg:items-start lg:gap-6">
        <JumpNav items={SECTIONS} label="Account and data sections" />
        <div className="mt-3 space-y-4 lg:mt-0 sm:space-y-5">
          <NameSection id="personal" />
          <EmailSection id="email" />
          <PrivacySection id="privacy" settingsHref={settingsHref} />
          <ExportSection id="export" />
          <DeleteSection id="delete" />
        </div>
      </div>
    </div>
  );
}
