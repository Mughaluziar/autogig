import Link from "next/link";
import { ShieldCheck, ArrowRight } from "lucide-react";

export default function InsurancePage() {
  return <main className="mx-auto max-w-5xl space-y-8 pb-12">
    <header className="border-b pb-6">
      <p className="text-sm font-medium text-primary">Financial protection</p>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight">Insurance</h1>
      <p className="mt-3 max-w-2xl text-sm text-muted-foreground">Explore how protection could fit your freelance business. AutoGig does not currently issue policies, collect premiums, or provide active coverage.</p>
    </header>
    <div className="grid gap-6 md:grid-cols-[1.5fr_1fr]">
      <section className="rounded-xl border p-6">
        <ShieldCheck className="size-6 text-primary" aria-hidden="true" />
        <h2 className="mt-4 text-lg font-semibold">Protection status</h2>
        <p className="mt-2 text-sm text-muted-foreground">Insurance services are unavailable while providers, legal approvals, and payment safeguards are being established. No policy or claim is active through this page.</p>
      </section>
      <section className="rounded-xl border p-6">
        <h2 className="text-lg font-semibold">Your financial workspace</h2>
        <p className="mt-2 text-sm text-muted-foreground">Review recorded income, invoices, and transactions in Money.</p>
        <Link className="mt-5 inline-flex items-center gap-2 text-sm font-medium text-primary hover:underline" href="/dashboard/money">Open Money <ArrowRight className="size-4" /></Link>
      </section>
    </div>
  </main>;
}
