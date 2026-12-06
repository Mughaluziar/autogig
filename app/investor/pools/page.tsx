"use client";
import { PoolsView } from "@/components/crypto-pools/pools-view";

export default function CryptoPoolsPage() {
  return <PoolsView base="/investor/pools" bankingBase="/investor/banking" verificationHref="/investor/verification" />;
}
