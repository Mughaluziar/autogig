"use client";
import { BankingHub } from "@/components/banking/hub";

export default function BankingPage() {
  return <BankingHub base="/dashboard/banking" marketBase="/dashboard/marketplace" full={true} />;
}
