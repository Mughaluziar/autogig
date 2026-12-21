"use client";
import { BankingOverviewView } from "@/components/banking/overview";

// Banking is open to every signed-in role on the API (backend/app/routers/banking.py); freelancers get the same views.
export default function FreelancerBankingPage() {
  return <BankingOverviewView base="/freelancer/banking" marketBase="" full={true} />;
}
