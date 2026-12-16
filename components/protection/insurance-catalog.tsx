"use client";
import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { usd } from "@/lib/capital";
import {
  BASE, PENDING_LABEL, day, type Category, type Enrollment, type Product, type ProductsResponse, type Quote,
} from "@/lib/protection";
import { BusyButton, DemoTag, ErrorText, Field, Note, Row, StepLink, useAct, useIntentKey } from "./common";

const MAX_COMPARE = 3;

/** Plans grouped by category, the member's recommended categories first. `only` limits the categories (Family tab). */
export function ProductCatalog({ data, only, idPrefix }: { data: ProductsResponse; only?: string[]; idPrefix: string }) {
  const [compare, setCompare] = React.useState<string[]>([]);
  const [showMore, setShowMore] = React.useState(!!only);
  const categories = data.categories.filter((c) => !only || only.includes(c.id));
  const byCategory = new Map<string, Product[]>();
  for (const p of data.products) {
    if (!categories.some((c) => c.id === p.category)) continue;
    byCategory.set(p.category, [...(byCategory.get(p.category) ?? []), p]);
  }
  const recommended = data.recommended.filter((id) => byCategory.has(id));
  const others = categories.map((c) => c.id).filter((id) => byCategory.has(id) && !recommended.includes(id));
  const catalog = new Map(categories.map((c) => [c.id, c]));
  const compared = compare.map((id) => data.products.find((p) => p.id === id)).filter((p): p is Product => !!p);
  const toggle = (id: string, on: boolean) => setCompare((list) => (on ? [...list, id].slice(-MAX_COMPARE) : list.filter((x) => x !== id)));

  if (data.needsProfile) {
    return <Note>Add your country and region to your protection profile above to see the plans offered where you live.</Note>;
  }
  if (byCategory.size === 0) return <p className="text-sm text-muted-foreground">No plans in these categories are offered where you live yet.</p>;
  return (
    <div className="space-y-5">
      {compared.length >= 2 && <CompareTable products={compared} onClear={() => setCompare([])} />}
      {compared.length === 1 && <p role="status" className="text-sm text-muted-foreground">Pick one or two more plans to compare.</p>}
      <div className="grid gap-5 xl:grid-cols-2">
        {recommended.map((id) => (
          <CategoryGroup key={id} category={catalog.get(id)} products={byCategory.get(id) ?? []} recommended compare={compare} onCompare={toggle} idPrefix={idPrefix} />
        ))}
      </div>
      {others.length > 0 && (
        <div className="space-y-5">
          {!only && (
            <Button variant="outline" size="sm" aria-expanded={showMore} onClick={() => setShowMore((v) => !v)}>
              {showMore ? "Hide other categories" : `Show ${others.length} more categor${others.length === 1 ? "y" : "ies"}`}
            </Button>
          )}
          {showMore && (
            <div className="grid gap-5 xl:grid-cols-2">
              {others.map((id) => (
                <CategoryGroup key={id} category={catalog.get(id)} products={byCategory.get(id) ?? []} compare={compare} onCompare={toggle} idPrefix={idPrefix} />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** A limit of 0 means the plan has no single dollar limit (health, family leave): the plan documents set it. */
export const limitLabel = (cents: number) => (cents > 0 ? usd(cents) : "Per plan documents");

function CategoryGroup({ category, products, recommended, compare, onCompare, idPrefix }: {
  category?: Category; products: Product[]; recommended?: boolean; compare: string[]; onCompare: (id: string, on: boolean) => void; idPrefix: string;
}) {
  if (!category) return null;
  return (
    <section aria-labelledby={`${idPrefix}-cat-${category.id}`} className="space-y-3">
      <div className="flex flex-wrap items-baseline gap-2">
        <h3 id={`${idPrefix}-cat-${category.id}`} className="text-sm font-semibold">{category.label}</h3>
        {recommended && <Badge variant="default">Suggested for you</Badge>}
        <span className="text-sm text-muted-foreground">{category.protects}</span>
      </div>
      <div className="grid gap-3">
        {products.map((p) => <ProductCard key={p.id} product={p} comparing={compare.includes(p.id)} onCompare={onCompare} idPrefix={idPrefix} />)}
      </div>
    </section>
  );
}

function ProductCard({ product, comparing, onCompare, idPrefix }: {
  product: Product; comparing: boolean; onCompare: (id: string, on: boolean) => void; idPrefix: string;
}) {
  const [quoting, setQuoting] = React.useState(false);
  const compareId = `${idPrefix}-compare-${product.id}`;
  return (
    <Card>
      <CardHeader className="space-y-1 pb-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <CardTitle className="text-base"><h4>{product.name}</h4></CardTitle>
          <div className="flex flex-wrap gap-1">
            {product.manual && <Badge variant="secondary">Reviewed by hand</Badge>}
            {product.waitingDays > 0 && <Badge variant="secondary">{product.waitingDays}-day wait</Badge>}
          </div>
        </div>
        <p className="text-sm text-muted-foreground">{product.partnerName}</p>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <OptionsTable product={product} />
        <p className="text-xs text-muted-foreground"><span className="font-medium text-foreground">Not covered: </span>{product.exclusions}</p>
        <ul className="list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">
          {product.manual && <li>The insurer reviews this application by hand, which can take longer.</li>}
          {product.waitingDays > 0 && <li>Benefits start after a {product.waitingDays}-day waiting period, counted once the insurer confirms the policy.</li>}
          <li>{product.premiumCollection === "agency_bill"
            ? `AutoGig collects the premium for ${product.partnerName} and holds it in trust until it is passed on.`
            : `You pay ${product.partnerName} directly.`}</li>
          {product.commissionDisclosed && <li>AutoGig may receive a commission from the partner. It doesn't change your premium.</li>}
        </ul>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <label htmlFor={compareId} className="flex items-center gap-2 text-sm">
            <Checkbox id={compareId} checked={comparing} onCheckedChange={(on) => onCompare(product.id, on)} />
            Compare
          </label>
          <Button size="sm" variant={quoting ? "ghost" : "default"} aria-expanded={quoting} onClick={() => setQuoting((v) => !v)}>
            {quoting ? "Close" : "Get a quote"}
          </Button>
        </div>
        {quoting && <QuoteAndEnroll product={product} idPrefix={`${idPrefix}-${product.id}`} />}
      </CardContent>
    </Card>
  );
}

function OptionsTable({ product }: { product: Product }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[360px] text-left text-xs">
        <caption className="sr-only">Coverage options for {product.name}</caption>
        <thead className="text-muted-foreground">
          <tr>
            <th scope="col" className="py-1 font-medium">Option</th>
            <th scope="col" className="py-1 text-right font-medium">Limit</th>
            <th scope="col" className="py-1 text-right font-medium">Deductible</th>
            <th scope="col" className="py-1 text-right font-medium">From / month <DemoTag className="ml-1 align-middle" /></th>
          </tr>
        </thead>
        <tbody>
          {product.options.map((o) => (
            <tr key={o.key} className="border-t">
              <th scope="row" className="py-1.5 font-medium">{o.label}</th>
              <td className="py-1.5 text-right tabular-nums">{limitLabel(o.limitCents)}</td>
              <td className="py-1.5 text-right tabular-nums">{o.deductibleCents ? usd(o.deductibleCents) : "None"}</td>
              <td className="py-1.5 text-right tabular-nums">{usd(o.basePremiumCents)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-1 text-[11px] text-muted-foreground">Indicative prices. The insurer quotes the real premium for you.</p>
    </div>
  );
}

function CompareTable({ products, onClear }: { products: Product[]; onClear: () => void }) {
  const rows = products.flatMap((p) => p.options.map((o) => ({ p, o })));
  return (
    <section aria-labelledby="protection-compare" className="panel space-y-3 p-4">
      <div className="flex items-center justify-between gap-2">
        <h3 id="protection-compare" className="text-sm font-semibold">Compare plans</h3>
        <Button size="sm" variant="ghost" onClick={onClear}>Clear</Button>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[720px] text-left text-xs">
          <caption className="sr-only">Plans side by side: limit, deductible, indicative premium, waiting period, exclusions and partner</caption>
          <thead className="text-muted-foreground">
            <tr>
              <th scope="col" className="py-1.5 font-medium">Plan and option</th>
              <th scope="col" className="py-1.5 text-right font-medium">Limit</th>
              <th scope="col" className="py-1.5 text-right font-medium">Deductible</th>
              <th scope="col" className="py-1.5 text-right font-medium">From / month <DemoTag className="ml-1 align-middle" /></th>
              <th scope="col" className="py-1.5 text-right font-medium">Waiting</th>
              <th scope="col" className="py-1.5 pl-3 font-medium">Not covered</th>
              <th scope="col" className="py-1.5 pl-3 font-medium">Partner</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ p, o }) => (
              <tr key={`${p.id}:${o.key}`} className="border-t align-top">
                <th scope="row" className="py-2 font-medium">{p.name}<span className="block font-normal text-muted-foreground">{o.label}</span></th>
                <td className="py-2 text-right tabular-nums">{limitLabel(o.limitCents)}</td>
                <td className="py-2 text-right tabular-nums">{o.deductibleCents ? usd(o.deductibleCents) : "None"}</td>
                <td className="py-2 text-right tabular-nums">{usd(o.basePremiumCents)}</td>
                <td className="py-2 text-right">{p.waitingDays ? `${p.waitingDays} days` : "None"}</td>
                <td className="max-w-[220px] py-2 pl-3 text-muted-foreground">{p.exclusions}</td>
                <td className="py-2 pl-3">{p.partnerName}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** Ask the insurer for a quote, then enroll with the terms accepted. Enrolling is an application, not cover. */
function QuoteAndEnroll({ product, idPrefix }: { product: Product; idPrefix: string }) {
  const quoteAct = useAct();
  const [quoteKey, renewQuoteKey] = useIntentKey();
  const [option, setOption] = React.useState(product.options[0]?.key ?? "");
  const [prior, setPrior] = React.useState("0");
  const [quote, setQuote] = React.useState<Quote | null>(null);
  const priorClaims = Number(prior);
  const priorOk = Number.isInteger(priorClaims) && priorClaims >= 0 && priorClaims <= 10;
  const ask = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await quoteAct.run<Quote>(`${BASE}/insurance/quotes`, {
      productId: product.id, option, answers: { prior_claims: priorClaims }, idempotencyKey: quoteKey,
    });
    if (res.ok && res.data) { setQuote(res.data); renewQuoteKey(); }
  };
  return (
    <div className="space-y-3 rounded-lg border bg-muted/30 p-3">
      <form onSubmit={(e) => void ask(e)} className="grid gap-3 sm:grid-cols-[1fr_auto_auto] sm:items-end" aria-label={`Quote for ${product.name}`}>
        <Field label="Coverage option" htmlFor={`${idPrefix}-option`}>
          <Select id={`${idPrefix}-option`} value={option} onChange={(e) => { setOption(e.target.value); setQuote(null); }}>
            {product.options.map((o) => <option key={o.key} value={o.key}>{o.label}{o.limitCents > 0 ? ` · limit ${usd(o.limitCents)}` : ""}</option>)}
          </Select>
        </Field>
        <Field label="Past claims" htmlFor={`${idPrefix}-prior`}>
          <Input id={`${idPrefix}-prior`} type="number" min={0} max={10} inputMode="numeric" className="sm:w-24" value={prior}
            onChange={(e) => setPrior(e.target.value)} aria-invalid={!priorOk} aria-describedby={`${idPrefix}-prior-hint`} />
        </Field>
        <BusyButton type="submit" busy={quoteAct.busy} disabled={!option || !priorOk}>Ask for a quote</BusyButton>
        <p id={`${idPrefix}-prior-hint`} className="text-xs text-muted-foreground sm:col-span-3">
          Insurance claims you made in the past (0 to 10). Only your country, region, occupation, age band, work setting and
          dependents go to the insurer for a quote.
        </p>
      </form>
      <ErrorText>{quoteAct.error}</ErrorText>
      {quote && <QuoteCard quote={quote} idPrefix={idPrefix} />}
    </div>
  );
}

export function QuoteCard({ quote, idPrefix }: { quote: Quote; idPrefix: string }) {
  const act = useAct();
  const [key, renew] = useIntentKey();
  const [agree, setAgree] = React.useState(false);
  const [sent, setSent] = React.useState<Enrollment | null>(null);
  const expired = Date.parse(quote.expiresAt) <= Date.now();
  const enroll = async () => {
    const res = await act.run<Enrollment>(`${BASE}/insurance/enrollments`, { quoteId: quote.id, idempotencyKey: key, acceptTerms: agree });
    if (res.ok && res.data) { setSent(res.data); renew(); }
  };
  const agreeId = `${idPrefix}-agree-${quote.id}`;
  return (
    <div className="space-y-3 rounded-lg border bg-background p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-medium">{quote.productName} · {quote.coverage.label}</p>
          <p className="text-xs text-muted-foreground">Quote {quote.partnerQuoteRef} from {quote.partnerName}</p>
        </div>
        <DemoTag />
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1">
        <Row label="Premium">{usd(quote.premiumCents)} / {quote.period}</Row>
        <Row label="Limit">{limitLabel(quote.coverage.limitCents)}</Row>
        <Row label="Deductible">{quote.coverage.deductibleCents ? usd(quote.coverage.deductibleCents) : "None"}</Row>
        <Row label="Waiting period">{quote.waitingDays ? `${quote.waitingDays} days` : "None"}</Row>
        <Row label="Quote valid until">{day(quote.expiresAt)}</Row>
      </dl>
      {sent ? (
        <Note title="Application sent to the insurer">
          {PENDING_LABEL[sent.status] ?? sent.status}. Choosing a plan is not cover: it starts only when {quote.partnerName} confirms
          the policy and its start date arrives. <StepLink href="#insurance">Track it under Insurance</StepLink>.
        </Note>
      ) : expired || quote.status !== "received" ? (
        <p className="text-sm text-muted-foreground">{quote.status === "used" ? "This quote was already used." : "This quote has expired. Ask for a new one."}</p>
      ) : (
        <>
          <label htmlFor={agreeId} className="flex items-start gap-2">
            <Checkbox id={agreeId} checked={agree} onCheckedChange={setAgree} className="mt-0.5" />
            <span>I have read the plan details and the insurance marketplace disclosure. I understand I am not covered until the insurer confirms the policy.</span>
          </label>
          <BusyButton busy={act.busy} disabled={!agree} onClick={() => void enroll()}>Apply for this plan</BusyButton>
        </>
      )}
      <ErrorText>{act.error}</ErrorText>
    </div>
  );
}
