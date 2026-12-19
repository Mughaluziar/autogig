"use client";
import { FinancingView } from "@/components/banking/financing";

export default function FreelancerFinancingPage() {
  return <FinancingView base="/freelancer/banking" accountsHref="/freelancer/contracts" />;
}
