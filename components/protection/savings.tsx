"use client";
import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Stat } from "@/components/credit/common";
import { usd } from "@/lib/capital";
import {
  BASE, POCKETS, POCKET_LABEL, bpsToPercentInput, day, parseBps, parseCents, useProtectionGet,
  type Pocket, type Savings, type SavingsTransfer,
} from "@/lib/protection";
import { BusyButton, DemoTag, ErrorText, Field, Loadable, Note, Panel, useAct, useCenter, useIntentKey } from "./common";

const MAX_POCKET_PCT = 30;
const MAX_TOTAL_PCT = 50;

export function SavingsSection() {
  const { version } = useCenter();
  const res = useProtectionGet<Savings>(`${BASE}/savings`, version);
  return (
    <Loadable resource={res} what="your savings">
      {(s) => (
        <div className="space-y-5">
          <Note title={s.custody}>
            Savings pockets are accounts in your name at AutoGig's bank partner. AutoGig never holds, lends or invests this money, and it
            never pays premiums, grants or advances. Deposit insurance applies only as the bank partner's account terms say.
          </Note>
          {!s.linked ? <LinkCard /> : (
            <>
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                {POCKETS.map((p) => <Stat key={p} label={`${POCKET_LABEL[p]} pocket`} value={usd(s.pocketsCents[p] ?? 0)} hint="Held by the bank partner." />)}
                <Stat label="All your pockets" value={usd(s.totalCents)} hint="Your money, at the bank partner." />
              </div>
              <RulesPanel key={JSON.stringify(s.rules) + String(s.paused)} savings={s} />
              <MovePanel savings={s} />
              <TransfersPanel transfers={s.transfers} />
            </>
          )}
          <Panel title="Setting money aside for tax"><p className="text-sm text-muted-foreground">{s.taxGuide}</p></Panel>
        </div>
      )}
    </Loadable>
  );
}

function LinkCard() {
  const { run, busy, error } = useAct();
  const [key, renew] = useIntentKey();
  return (
    <Panel title="Set up savings pockets" description="Open emergency, long-term and tax pockets at the bank partner. Income verified before you link is never swept.">
      <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
        <li>Choose a share of each new verified payment for each pocket, or pause any time.</li>
        <li>Move money in or out whenever you like: it is yours.</li>
        <li>You'll be asked to read the savings disclosure and to allow sharing your details with the bank partner.</li>
      </ul>
      <ErrorText>{error}</ErrorText>
      <BusyButton busy={busy} onClick={async () => { const r = await run(`${BASE}/savings/link`, { idempotencyKey: key }); if (r.ok) renew(); }}>
        Link the bank partner
      </BusyButton>
    </Panel>
  );
}

function RulesPanel({ savings }: { savings: Savings }) {
  const { run, busy, error } = useAct();
  const [values, setValues] = React.useState<Record<Pocket, string>>(() => ({
    emergency: bpsToPercentInput(savings.rules.emergency ?? 0), long_term: bpsToPercentInput(savings.rules.long_term ?? 0),
    tax: bpsToPercentInput(savings.rules.tax ?? 0),
  }));
  const [paused, setPaused] = React.useState(savings.paused);
  const bps = POCKETS.map((p) => parseBps(values[p]));
  const parsed = bps.every((b): b is number => b !== null);
  const totalPct = parsed ? bps.reduce((s, b) => s + (b ?? 0), 0) / 100 : null;
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!parsed) return;
    await run(`${BASE}/savings/rules`, { rules: Object.fromEntries(POCKETS.map((p, i) => [p, bps[i]])), paused }, "PUT");
  };
  return (
    <Panel title="Automatic savings" description={`A share of each new verified payment goes to each pocket: up to ${MAX_POCKET_PCT}% per pocket and ${MAX_TOTAL_PCT}% in total.`}
      actions={<Badge variant={paused ? "secondary" : "success"}>{paused ? "Paused" : "On"}</Badge>}>
      <form onSubmit={(e) => void save(e)} className="space-y-4" aria-label="Savings rules">
        <div className="grid gap-4 sm:grid-cols-3">
          {POCKETS.map((p, i) => (
            <Field key={p} label={`${POCKET_LABEL[p]} (% of each payment)`} htmlFor={`rule-${p}`}>
              <Input id={`rule-${p}`} inputMode="decimal" value={values[p]} aria-invalid={bps[i] === null}
                onChange={(e) => setValues((v) => ({ ...v, [p]: e.target.value }))} />
            </Field>
          ))}
        </div>
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {totalPct === null ? "Enter a percentage for each pocket (0 for none)." : `${totalPct}% of each new verified payment in total.`}
          {totalPct !== null && totalPct > MAX_TOTAL_PCT && <span className="text-warning"> The bank partner rules allow at most {MAX_TOTAL_PCT}%.</span>}
        </p>
        <label htmlFor="rule-paused" className="flex items-center gap-3 text-sm">
          <Switch id="rule-paused" checked={paused} onCheckedChange={setPaused} />
          Pause automatic savings
        </label>
        <ErrorText>{error}</ErrorText>
        <BusyButton type="submit" busy={busy} disabled={!parsed}>Save savings rules</BusyButton>
      </form>
    </Panel>
  );
}

function MovePanel({ savings }: { savings: Savings }) {
  const { run, busy, error } = useAct();
  const [key, renew] = useIntentKey();
  const [pocket, setPocket] = React.useState<Pocket>("emergency");
  const [direction, setDirection] = React.useState<"in" | "out">("in");
  const [amount, setAmount] = React.useState("");
  const cents = parseCents(amount);
  const held = savings.pocketsCents[pocket] ?? 0;
  const ok = cents !== null && cents >= 100 && (direction === "in" || cents <= held);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await run(`${BASE}/savings/transfers`, { pocket, amountCents: cents, direction, idempotencyKey: key });
    if (res.ok) { renew(); setAmount(""); }
  };
  return (
    <Panel title="Move money" description="A one-off deposit, or a withdrawal at any time (simulated: no money moves).">
      <form onSubmit={(e) => void submit(e)} className="grid gap-4 sm:grid-cols-[1fr_1fr_1fr_auto] sm:items-end" aria-label="Move money between your pockets">
        <Field label="Pocket" htmlFor="mv-pocket">
          <Select id="mv-pocket" value={pocket} onChange={(e) => setPocket(e.target.value as Pocket)}>
            {POCKETS.map((p) => <option key={p} value={p}>{POCKET_LABEL[p]} ({usd(savings.pocketsCents[p] ?? 0)})</option>)}
          </Select>
        </Field>
        <Field label="Direction" htmlFor="mv-direction">
          <Select id="mv-direction" value={direction} onChange={(e) => setDirection(e.target.value as "in" | "out")}>
            <option value="in">Deposit into the pocket</option>
            <option value="out">Withdraw from the pocket</option>
          </Select>
        </Field>
        <Field label="Amount (USD)" htmlFor="mv-amount">
          <Input id="mv-amount" inputMode="decimal" value={amount} aria-invalid={amount !== "" && !ok} onChange={(e) => setAmount(e.target.value)} />
        </Field>
        <BusyButton type="submit" busy={busy} disabled={!ok}>{direction === "in" ? "Deposit" : "Withdraw"}</BusyButton>
      </form>
      {direction === "out" && cents !== null && cents > held && <p className="text-sm text-warning">You can withdraw up to {usd(held)} from this pocket.</p>}
      <ErrorText>{error}</ErrorText>
    </Panel>
  );
}

function TransfersPanel({ transfers }: { transfers: SavingsTransfer[] }) {
  const rows = [...transfers].sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  return (
    <Panel title="Recent transfers" actions={<DemoTag />}>
      {rows.length === 0 ? <p className="text-sm text-muted-foreground">No transfers yet. New verified payments are split by your rules automatically.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[480px] text-left text-sm">
            <caption className="sr-only">Savings transfers at the bank partner</caption>
            <thead className="text-xs text-muted-foreground">
              <tr><th scope="col" className="py-1 font-medium">Date</th><th scope="col" className="py-1 font-medium">Pocket</th>
                <th scope="col" className="py-1 font-medium">From</th><th scope="col" className="py-1 text-right font-medium">Amount</th>
                <th scope="col" className="py-1 text-right font-medium">Status</th></tr>
            </thead>
            <tbody>
              {rows.map((t) => (
                <tr key={t.id} className="border-t">
                  <td className="py-1.5">{day(t.createdAt)}</td>
                  <td className="py-1.5">{POCKET_LABEL[t.pocket] ?? t.pocket}</td>
                  <td className="py-1.5 text-muted-foreground">{t.source.startsWith("income:") ? "A verified payment" : "You"}</td>
                  <td className="py-1.5 text-right tabular-nums">{t.direction === "out" ? "−" : "+"}{usd(t.amountCents)}</td>
                  <td className="py-1.5 text-right">{t.status === "settled" ? "Done" : t.status === "pending" ? "In progress" : t.error || t.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}
