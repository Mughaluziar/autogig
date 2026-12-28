"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { EmbeddedBanking, Frame } from "@/components/marketplace/common";
import { bankingLinks } from "./links";
import { BankingOverviewView } from "./overview";
import { TransactionsView } from "./history";
import { TransfersView } from "./transfers";
import { CryptoView } from "./crypto";
import { BankAccountsView } from "./accounts";
const sections = {transfers:"Move money", transactions:"Transactions", crypto:"Crypto wallet", accounts:"Bank accounts"};
export function BankingHub({base,marketBase,full}:{base:string;marketBase:string;full:boolean}) {
  const path=usePathname();
  const selected=path.startsWith(base+"/") ? path.slice(base.length+1) : "";
  const props={base,full};
  return <Frame title="Banking" description="Manage balances, transfers and linked accounts from your financial workspace." kind="banking" links={bankingLinks(base,{full})}>
    <EmbeddedBanking.Provider value={true}>
      <nav aria-label="Banking actions" className="mb-5 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {Object.entries(sections).map(([id,label])=><Link key={id} aria-expanded={selected===id} href={selected===id?base:base+"/"+id} className="flex min-h-12 items-center justify-center rounded-xl border bg-card p-2 text-center text-sm font-medium hover:border-primary aria-expanded:bg-primary aria-expanded:text-primary-foreground">{label}</Link>)}
      </nav>
      {selected && <section className="mb-6 rounded-2xl border bg-card/50 p-3 sm:p-5">
        <div className="mb-4 flex items-center justify-between gap-2"><h2 className="font-semibold">{sections[selected as keyof typeof sections]}</h2><Link className="text-sm text-primary" href={base}>Close</Link></div>
        {selected==="transfers" && <TransfersView {...props}/>}
        {selected==="transactions" && <TransactionsView {...props}/>}
        {selected==="crypto" && <CryptoView {...props}/>}
        {selected==="accounts" && <BankAccountsView {...props}/>}
      </section>}
      <BankingOverviewView {...props} marketBase={marketBase}/>
    </EmbeddedBanking.Provider>
  </Frame>;
}
