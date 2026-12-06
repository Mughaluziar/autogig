"use client";
import { use } from "react";
import { PoolDetailView } from "@/components/crypto-pools/pool-detail";

export default function CryptoPoolPage(props: { params: Promise<{ slug: string }> }) {
  const params = use(props.params);
  return <PoolDetailView slug={decodeURIComponent(params.slug)} base="/investor/pools" bankingBase="/investor/banking" />;
}
