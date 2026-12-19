"use client";
import { TransactionsView } from "@/components/banking/history";

export default function FreelancerTransactionsPage() {
  return <TransactionsView base="/freelancer/banking" full={true} />;
}
