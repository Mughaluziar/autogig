"use client";
/**
 * Monthly statement for one credit agreement (backend/app/credit/statements.py): a month picker, the month's opening,
 * paid, due and closing figures, the movements dated in the month, the installment schedule as it stood at month end,
 * and a CSV download. SIMULATED: a statement of a simulation, not a regulated loan statement.
 */
import * as React from "react";
import { Download } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { SummaryBar } from "@/components/shared/summary-bar";
import { apiGet, apiUrl } from "@/lib/api";
import { usd } from "@/lib/capital";
import { statementUrl, type AgreementStatement, type CreditAgreement, type InstallmentState } from "@/lib/credit";
import { dateOnly } from "@/components/credit/common";

const STATE: Record<InstallmentState, { label: string; variant: "success" | "warning" | "destructive" | "secondary" | "default" }> = {
  paid: { label: "Paid", variant: "success" }, part_paid: { label: "Part paid", variant: "warning" }, due: { label: "Due", variant: "warning" },
  overdue: { label: "Overdue", variant: "destructive" }, upcoming: { label: "Upcoming", variant: "secondary" },
};

const monthLabel = (m: string) => new Date(`${m}-01T00:00:00Z`).toLocaleDateString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
const signed = (cents: number) => (cents < 0 ? `−${usd(-cents)}` : usd(cents));

export function AgreementStatementDialog({ agreement, onClose }: { agreement: CreditAgreement; onClose: () => void }) {
  const [month, setMonth] = React.useState<string | null>(null);
  const [state, setState] = React.useState<{ data: AgreementStatement | null; loaded: boolean }>({ data: null, loaded: false });
  React.useEffect(() => {
    let cancelled = false;
    setState((s) => ({ ...s, loaded: false }));
    const path = month ? statementUrl(agreement.id, month)
      : `/api/credit/agreements/${encodeURIComponent(agreement.id)}/statement`;      // newest month by default
    void apiGet<AgreementStatement>(path).then((data) => { if (!cancelled) setState({ data, loaded: true }); });
    return () => { cancelled = true; };
  }, [agreement.id, month]);
  const s = state.data;
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>Statement</DialogTitle>
        <DialogDescription>{agreement.title}{s && ` · ref ${s.agreement.reference} · ${s.agreement.productLabel}`}</DialogDescription>
      </DialogHeader>
      {!s ? (
        <p className="py-6 text-center text-sm text-muted-foreground">{state.loaded ? "This statement couldn't be loaded. Try again." : "Loading…"}</p>
      ) : (
        <div className="space-y-4 text-sm" data-testid="credit-statement" aria-busy={!state.loaded}>
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div className="min-w-[12rem] space-y-1.5">
              <Label htmlFor="stmt-month">Month</Label>
              <Select id="stmt-month" value={s.month} onChange={(e) => setMonth(e.target.value)}>
                {s.availableMonths.map((m) => <option key={m} value={m}>{monthLabel(m)}</option>)}
              </Select>
            </div>
            <Button variant="outline" size="sm" asChild>
              <a href={apiUrl(statementUrl(agreement.id, s.month, true))} download><Download /> Download CSV</a>
            </Button>
          </div>

          <SummaryBar items={[
            { label: "Closing balance owed", value: usd(s.closingOwedCents), hint: `End of ${monthLabel(s.month)}` },
            { label: "Opening balance", value: usd(s.openingOwedCents) },
            { label: "Paid this month", value: usd(s.paidThisMonthCents), tone: s.paidThisMonthCents > 0 ? "success" : undefined },
            { label: "Due this month", value: usd(s.dueThisMonthCents) },
          ]} />
          {s.nextInstallment && (
            <p className="text-xs text-muted-foreground">Next installment: {usd(s.nextInstallment.amountCents - s.nextInstallment.paidCents)} due {dateOnly(s.nextInstallment.dueAt)}.</p>
          )}

          <section aria-labelledby="stmt-rows">
            <h3 id="stmt-rows" className="mb-1.5 font-semibold">Activity</h3>
            {s.rows.length === 0 ? <p className="text-muted-foreground">Nothing happened on this agreement in {monthLabel(s.month)}.</p> : (
              <div className="overflow-x-auto rounded-xl border">
                <table className="w-full min-w-[440px] text-left text-xs">
                  <caption className="sr-only">Activity in {monthLabel(s.month)}</caption>
                  <thead className="bg-muted/40 text-muted-foreground"><tr>
                    <th scope="col" className="px-3 py-2 font-medium">Date</th><th scope="col" className="px-3 py-2 font-medium">Description</th>
                    <th scope="col" className="px-3 py-2 text-right font-medium">Amount</th><th scope="col" className="px-3 py-2 text-right font-medium">Owed after</th>
                  </tr></thead>
                  <tbody className="divide-y">
                    {s.rows.map((r, i) => (
                      <tr key={r.reference ?? `${r.type}-${i}`}>
                        <td className="whitespace-nowrap px-3 py-2">{dateOnly(r.date)}</td>
                        <td className="px-3 py-2">{r.description}</td>
                        <td className={`whitespace-nowrap px-3 py-2 text-right tabular-nums ${r.amountCents < 0 ? "text-success" : ""}`}>{signed(r.amountCents)}</td>
                        <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{usd(r.balanceOwedCents)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section aria-labelledby="stmt-inst">
            <h3 id="stmt-inst" className="mb-1.5 font-semibold">Installments at month end</h3>
            <div className="overflow-x-auto rounded-xl border">
              <table className="w-full min-w-[400px] text-left text-xs">
                <caption className="sr-only">Installment schedule</caption>
                <thead className="bg-muted/40 text-muted-foreground"><tr>
                  <th scope="col" className="px-3 py-2 font-medium">#</th><th scope="col" className="px-3 py-2 font-medium">Due</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Amount</th><th scope="col" className="px-3 py-2 text-right font-medium">Paid</th>
                  <th scope="col" className="px-3 py-2 font-medium">State</th>
                </tr></thead>
                <tbody className="divide-y">
                  {s.installments.map((i) => (
                    <tr key={i.n} className={i.dueThisMonth ? "bg-primary/5" : undefined}>
                      <td className="px-3 py-2">{i.n}</td><td className="whitespace-nowrap px-3 py-2">{dateOnly(i.dueAt)}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{usd(i.amountCents)}</td><td className="px-3 py-2 text-right tabular-nums">{usd(i.paidCents)}</td>
                      <td className="px-3 py-2"><Badge variant={STATE[i.state].variant}>{STATE[i.state].label}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <p className="text-xs text-muted-foreground">Simulated statement: no real money moved.</p>
        </div>
      )}
      <DialogFooter><Button variant="ghost" onClick={onClose}>Close</Button></DialogFooter>
    </Dialog>
  );
}
