"use client";
import Link from "next/link";
import { ShieldCheck } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { ProtectionCenter } from "@/components/protection/center";

export default function InsurancePage() {
  const {user} = useAuth();
  const freelancer=user?.role==="freelancer";
  const enabled = user?.modules?.protection;
  return <main className="mx-auto max-w-5xl space-y-5 pb-12">
    <header className="workspace-hero">
      <p className="eyebrow flex items-center gap-2"><ShieldCheck className="size-5"/> Financial protection</p>
      <h1>Insurance Marketplace</h1>
      <p className="mt-2 max-w-xl text-sm text-muted-foreground">Compare partner plans, waiting periods and exclusions. AutoGig does not issue policies or provide coverage.</p>
    </header>
    {enabled ? <ProtectionCenter insuranceOnly basePath={freelancer?"/freelancer":"/dashboard"} /> :
      <section className="panel space-y-3 p-6">
        <h2 className="font-semibold">Coverage unavailable</h2>
        <p className="text-sm text-muted-foreground">Partner plans are unavailable for this account. No premiums are collected and no policy is active here.</p>
        <Link href={freelancer?"/freelancer/earnings":"/dashboard/money"} className="inline-block py-3 font-medium text-primary">View earnings →</Link>
      </section>}
  </main>;
}
