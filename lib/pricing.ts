/**
 * Prices AutoGig sells, for the frontend. Mirrors backend/app/pricing.py, which is
 * the source of truth: checkout charges what the server's catalogue says
 * (/api/plans, /api/billing/checkout-config). These values are the fallbacks the
 * pages show before the server answers, in the frontend-only demo, and in copy.
 * backend/tests/test_pricing.py checks the cents below match the server's, so
 * change both files together.
 *
 * Amounts are integer cents. Every recurring price ends in .99 (the free plan is
 * 0). Plans are billed monthly only; there is no yearly price. Credit packs are
 * one-off purchases.
 *
 * Keep each catalogue as a flat `key: cents` object: the backend test reads this
 * file as text.
 */

/** Subscription plans, billed monthly. */
export const PLAN_PRICE_CENTS = {
  free: 0,
  plus: 999,
  pro: 1999,
} as const;

/** One-off credit packs (not subscriptions). */
export const PACK_PRICE_CENTS = {
  bids: 999,
  profiles: 599,
} as const;

/** Marketplace add-ons billed monthly (lib/mock-data.ts addonMarketplace). */
export const ADDON_MONTHLY_CENTS = {
  ad1: 2999,
  ad2: 4999,
  ad3: 1999,
  ad7: 1599,
  ad8: 9999,
  ad9: 19999,
} as const;

export type PlanPriceId = keyof typeof PLAN_PRICE_CENTS;
export type PackPriceId = keyof typeof PACK_PRICE_CENTS;
export type AddonPriceId = keyof typeof ADDON_MONTHLY_CENTS;

/** Dollars for display and for the `price` fields the API also carries. Do arithmetic in cents. */
export const dollars = (cents: number) => cents / 100;

/** Plan prices in dollars: free 0, plus 9.99, pro 19.99. */
export const PLAN_PRICE: Record<PlanPriceId, number> = {
  free: dollars(PLAN_PRICE_CENTS.free),
  plus: dollars(PLAN_PRICE_CENTS.plus),
  pro: dollars(PLAN_PRICE_CENTS.pro),
};

/** Credit pack prices in dollars: bids 9.99, profiles 5.99. */
export const PACK_PRICE: Record<PackPriceId, number> = {
  bids: dollars(PACK_PRICE_CENTS.bids),
  profiles: dollars(PACK_PRICE_CENTS.profiles),
};

/** "$19.99" from cents, always to the cent, without float arithmetic. */
export function usdFromCents(cents: number): string {
  const whole = Math.trunc(cents / 100);
  return `$${whole.toLocaleString("en-US")}.${String(cents % 100).padStart(2, "0")}`;
}

/** "$29.99/mo" from cents. */
export const monthlyLabel = (cents: number) => `${usdFromCents(cents)}/mo`;
