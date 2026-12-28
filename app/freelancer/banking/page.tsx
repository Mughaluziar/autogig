"use client";
import { useAuth } from "@/lib/auth";
import { BankingHub } from "@/components/banking/hub";
import Link from "next/link";

export default function FreelancerBankingPage() {
  const {user}=useAuth();
  if (user?.modules?.simulated === true) return <BankingHub base="/dashboard/banking" marketBase="/dashboard/marketplace" full />;
  return <main className="mx-auto max-w-4xl space-y-6 pb-12">
    <header className="workspace-hero"><p className="text-sm font-medium text-primary">Finance</p><h1 className="mt-2 text-3xl font-semibold tracking-tight">Banking</h1>
      <p className="mt-3 max-w-2xl text-sm text-muted-foreground">Bank accounts, deposits, withdrawals, and transfers are not available. Your recorded contract earnings are shown in Earnings.</p></header>
    <Link href="/freelancer/earnings" className="inline-flex rounded-md border px-4 py-2 text-sm font-medium hover:bg-muted">View earnings</Link>
  </main>;
}
