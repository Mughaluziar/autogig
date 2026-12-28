"use client";
import { TransactionsView } from "@/components/banking/history";

export default function Page() {
  return <TransactionsView base="/freelancer/banking" full={true} />;
}
