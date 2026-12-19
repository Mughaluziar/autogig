"use client";
import { BankAccountsView } from "@/components/banking/accounts";

export default function FreelancerAccountsPage() {
  return <BankAccountsView base="/freelancer/banking" full={true} />;
}
