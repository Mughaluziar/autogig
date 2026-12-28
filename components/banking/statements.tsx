"use client";
import * as React from "react";
import { Download, FileText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { usd } from "@/lib/capital";
import { statementCsv, thisMonth, useStatement } from "@/lib/banking";

import { cn } from "@/lib/utils";
import { Figure, Frame, Loading } from "@/components/marketplace/common";
import { bankingLinks } from "./links";

function recentMonths(n: number): string[] {
  const out: string[] = [];
  const d = new Date();
  d.setUTCDate(1);
  for (let i = 0; i < n; i++) {
    out.push(d.toISOString().slice(0, 7));
    d.setUTCMonth(d.getUTCMonth() - 1);
  }
  return out;
}

const monthLabel = (m: string) => new Date(`${m}-01T00:00:00Z`).toLocaleDateString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });

export function StatementsView({ base, full }: { base: string; full: boolean }) {
  const months = React.useMemo(() => recentMonths(12), []);
  const [month, setMonth] = React.useState(thisMonth());
  const { data: response, loaded,refresh } = useStatement(month);
  const data = response?.month === month ? response : null;
  const [from,setFrom] = React.useState("");
  const [to,setTo] = React.useState("");
  const first = new Date(month+"-01T00:00:00Z");
  const end = new Date(Date.UTC(first.getUTCFullYear(),first.getUTCMonth()+1,0));
  const last = end.toISOString().slice(0,10);
  const selectMonth = (value:string) => {
    if (!months.includes(value)) return;
    setFrom(""); setTo(""); setMonth(value);
  };
  const utc = (at:string) => new Date(at).toISOString().slice(0,10);
  const days = new Set(data?.rows.map(row=>utc(row.at)));
  const rows = (data?.rows??[]).filter(row=>(!from||utc(row.at)>=from)&&(!to||utc(row.at)<=to));
  const net = rows.reduce((sum,r)=>sum+r.usdCents+r.usdcCents,0);

  const download = () => {
    if (!data) return;
    const url = URL.createObjectURL(new Blob([statementCsv({...data,rows},!from && !to)], { type: "text/csv" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: `autogig-statement-${month}.csv` });
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <Frame kind="banking" links={bankingLinks(base, { full })} title="Statements"
      description="Every movement in your USD and USDC balances, month by month, from the same ledger that settles them.">
      <div className="space-y-4">
        <input aria-label="Statement month" className="min-h-11 rounded-xl border bg-background px-3 md:hidden" type="month" min={months[months.length-1]} max={months[0]} value={month} onChange={e=>selectMonth(e.target.value)} />
        <div className="hidden gap-2 overflow-x-auto pb-1 md:flex">
          {months.map((m) => (
            <button key={m} type="button" aria-pressed={month === m} onClick={() => selectMonth(m)}
              className={cn("h-9 shrink-0 rounded-full border px-3.5 text-xs font-medium",
                month === m ? "border-primary bg-primary/15 text-primary" : "text-muted-foreground hover:text-foreground")}>
              {new Date(`${m}-01T00:00:00Z`).toLocaleDateString("en-US", { month: "short", year: "2-digit", timeZone: "UTC" })}
            </button>
          ))}
        </div>
        {!loaded ? <Loading /> : !data ? (
          <p role="alert">Couldn&apos;t load this statement. <Button onClick={refresh}>Retry</Button></p>
        ) : (
          <section className="panel min-w-0 p-0">
            <div className="flex flex-col gap-3 border-b p-5 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="flex items-center gap-2 font-semibold"><FileText className="size-4 text-primary" /> {monthLabel(month)}</p>
                <p className="text-xs text-muted-foreground">Simulated settlement · amounts in USD and USDC</p>
              </div>
              <Button variant="outline" size="sm" onClick={download} disabled={!rows.length}><Download /> CSV</Button>
            </div>
            <div className="workspace-hero grid grid-cols-2 gap-4 md:grid-cols-4">
              <Figure label="Opening" value={usd(data.openingCents.usd + data.openingCents.usdc)} />
              <Figure label="Money in" value={usd(data.inCents)} tone={data.inCents ? "good" : undefined} />
              <Figure label="Money out" value={usd(data.outCents)} />
              <Figure label="Closing" value={usd(data.closingCents.usd + data.closingCents.usdc)}
                hint={`${usd(data.closingCents.usd)} USD · ${usd(data.closingCents.usdc)} USDC`} />
            </div>
            <div className="grid gap-5 border-b p-3 sm:p-5 lg:grid-cols-2">
              <div>
                <label className="flex flex-wrap items-center justify-between gap-2 text-sm font-medium">Activity · UTC
                  <select className="min-h-11 rounded-lg border bg-background px-3" value={month} onChange={e=>selectMonth(e.target.value)}>
                    {months.map(m=><option key={m} value={m}>{monthLabel(m)}</option>)}
                  </select>
                </label>
                <div className="mt-3 grid grid-cols-7 text-center text-xs">
                  {["Su","Mo","Tu","We","Th","Fr","Sa"].map(d=><span className="text-muted-foreground" key={d}>{d}</span>)}
                  {Array.from({length:end.getUTCDate()},(_,i)=>{
                    const date=month+"-"+String(i+1).padStart(2,"0");
                    const selected=!!from && date>=from && date<=(to||last);
                    return <button key={date} aria-label={date+(days.has(date)?" · activity":"")} aria-pressed={selected}
                      style={!i?{gridColumnStart:first.getUTCDay()+1}:undefined}
                      className={cn("relative min-h-11 rounded-lg hover:bg-accent",selected && "bg-primary text-primary-foreground hover:bg-primary")}
                      onClick={()=>{ if(!from||to||date<from){setFrom(date);setTo("");}else setTo(date); }}>
                      {i+1}{days.has(date)&&<span className="absolute bottom-1 left-1/2 size-1 rounded-full bg-current"/>}
                    </button>;
                  })}
                </div>
              </div>
              <div className="space-y-3 text-sm">
                <p className="font-semibold">Filter this month</p>
                <p className="text-xs text-muted-foreground">Pick a start and end date. Dots mark days with activity. Balances above cover the full month.</p>
                {(["From","To"] as const).map(label=><label className="grid gap-1" key={label}>{label}
                  <input type="date" className="min-h-11 rounded-lg border bg-background px-3" min={label==="To"&&from?from:month+"-01"} max={label==="From"&&to?to:last}
                    value={label==="From"?from:to} onChange={e=>{if(e.target.validity.valid)(label==="From"?setFrom:setTo)(e.target.value);}}/>
                </label>)}
                <p aria-live="polite">{rows.length} movements · Net {usd(net)} equivalent</p>
                <Button variant="outline" onClick={()=>{setFrom("");setTo("")}}>Reset dates</Button>
              </div>
            </div>
            {rows.length === 0 ? (
              <p className="px-5 py-10 text-center text-sm text-muted-foreground">No activity for these dates.</p>
            ) : (
              <ul className="divide-y text-sm">
                {rows.map((r) => (
                  <li key={r.seq} className="flex items-start justify-between gap-3 px-5 py-3">
                    <div className="min-w-0">
                      <p className="truncate">{r.memo}</p>
                      <p className="text-xs text-muted-foreground">{utc(r.at)}</p>
                    </div>
                    <div className="shrink-0 text-right tabular-nums">
                      {r.usdCents !== 0 && <p className={r.usdCents > 0 ? "text-success" : ""}>{r.usdCents > 0 ? "+" : "−"}{usd(Math.abs(r.usdCents))}</p>}
                      {r.usdcCents !== 0 && <p className={cn("text-xs", r.usdcCents > 0 ? "text-success" : "text-muted-foreground")}>{r.usdcCents > 0 ? "+" : "−"}{usd(Math.abs(r.usdcCents))} USDC</p>}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
      </div>
    </Frame>
  );
}
