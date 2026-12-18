import Link from "next/link";
import { ShieldCheck, ArrowRight } from "lucide-react";

export default function FreelancerInsurancePage() {
  return <main className="mx-auto max-w-4xl space-y-7 pb-12">
    <header className="border-b pb-6">
      <p className="text-sm font-medium text-primary">Financial protection</p>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight">Insurance</h1>
      <p className="mt-3 max-w-2xl text-sm text-muted-foreground">AutoGig does not currently provide insurance policies or active coverage. Provider and regulatory approval are still required.</p>
    </header>
    <section className="rounded-xl border p-6"><ShieldCheck className="size-6 text-primary" aria-hidden="true" />
      <h2 className="mt-4 text-lg font-semibold">Coverage unavailable</h2>
      <p className="mt-2 text-sm text-muted-foreground">There are no premiums to pay or claims to submit here. Your approved contract earnings remain available in your financial overview.</p>
      <Link className="mt-5 inline-flex items-center gap-2 text-sm font-medium text-primary hover:underline" href="/freelancer/earnings">View earnings <ArrowRight className="size-4" /></Link>
    </section>
  </main>;
}
