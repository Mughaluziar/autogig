"use client";
import { FinancingView } from "@/components/banking/financing";

export default function Page() {
  return <FinancingView base="/freelancer/banking" accountsHref="/freelancer/connected-accounts" />;
}
