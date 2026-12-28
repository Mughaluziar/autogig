"use client";
import { BankingHub } from "@/components/banking/hub";

export default function BankingPage() {
  return <BankingHub base="/investor/banking" marketBase="/investor/marketplace" full={false} />;
}
