"use client";
import { BankingOverviewView } from "@/components/banking/overview";

export default function FreelancerBankingPage() {
  return <BankingOverviewView base="/freelancer/banking" marketBase="/dashboard/marketplace" full={true} />;
}
