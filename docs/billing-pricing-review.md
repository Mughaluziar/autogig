# Billing and pricing review (December 2026)

The client asked: "All subscription plan prices must end in .99. The referenced $19 plan should be $19.99. Review backend subscription pricing and billing logic to ensure consistency."

## Prices now

| Item | Kind | Before | Now |
|---|---|---|---|
| Basic (`free`) | plan, monthly | $0 | $0 |
| Plus (`plus`) | plan, monthly | $9 | **$9.99** |
| Pro (`pro`) | plan, monthly | $19 | **$19.99** |
| 10 Job Bids (`bids`) | credit pack, one-off | $9.90 | **$9.99** (decision 2 below) |
| 1 Platform Profile (`profiles`) | credit pack, one-off | $5.99 | $5.99 |
| Featured Listing, Priority Dispatch, Verified Badge, Custom Micro-site Domain, Market Rate Reports, White-Label Pack | marketplace add-ons, monthly | $29, $49, $19, $15, $99, $199 /mo | $29.99, $49.99, $19.99, $15.99, $99.99, $199.99 /mo |

Add-ons sold per project, per 10 hours or per minute aren't subscriptions and keep their prices.

## What was inconsistent

1. **Two Pro prices on the server.** `routers/billing.py` had its own `PRO_PLAN` price ($19) for the simulated upgrade (no Stripe, outside production), separate from the plan catalogue that checkout charges. Changing one would leave the other behind.
2. **Money as floats.** Stripe amounts were computed as `int(round(price * 100))`, and the credit pack webhook compared Stripe's cents with a value built the same way.
3. **Prices copied in many places.** The plan prices were typed out in `seed.py` and in six frontend files (checkout fallback, landing plans, mock data, paywall, refer page, plan page). The demo engine's Pro upgrade also recorded $19.
4. **A price nobody could buy.** The pricing page had a Monthly/Yearly switch with "Save 20%" (`Math.round(price * 0.8)`), but checkout only creates monthly subscriptions. There is no yearly plan.
5. **Cents hidden.** `formatCurrency` rounded to whole dollars, so $19.99 would have shown as "$20". The paywall showed the bids pack as "$9.9".

## What changed

- **`backend/app/pricing.py`** is the one place prices are set, in integer cents. When the module is imported, `check_prices()` checks that every price (plans, monthly add-ons and credit packs) ends in 99 cents (the free plan's 0 is allowed) and that every amount is whole cents. A bad edit stops the app at startup and fails the tests instead of reaching checkout.
- **`seed.py`** builds the plans and monthly add-ons from it. Plans keep `price` (dollars, the field clients already read) and gain `priceCents`. `/api/plans` and `/api/billing/checkout-config` serve both. Checkout-config packs also carry `priceCents`.
- **`routers/billing.py`**: `PAID_PLANS`, `CREDIT_PACKS`, the simulated upgrade, the Stripe amounts and the pack webhook check all come from the catalogue in cents. `PRO_PLAN` is gone. Nothing else about billing changed (trials, grants, refunds and webhooks work as before).
- **Frontend**: `lib/pricing.ts` mirrors the backend catalogue, and every page reads its prices from there. `formatCurrency` shows cents when an amount has them ($19.99, $9.99) and none when it doesn't ($0, $48,250). The yearly switch is gone from the pricing page.
- **Tests**: `backend/tests/test_pricing.py` covers the .99 rule, the exact cents sent to Stripe for each plan and pack, the simulated upgrade recording $19.99, the monthly add-ons, and a parity check that `lib/pricing.ts` matches the backend (skipped when only `backend/` is deployed, as on Render).

Plan checkout sends the amount inline (`price_data`) rather than referring to a Stripe Price ID, so no Stripe dashboard change is needed: the next checkout charges the new price.

## Decisions (December 16, 2026)

Taken as our recommended defaults. Each is easy to change if the client says otherwise.

1. **Yearly billing: not offered.** Plans are monthly only, so the site shows no yearly price. Adding yearly billing later needs a yearly Stripe price, and that price must also end in .99. For example, 20% off 12 × $19.99 is $191.90, which would have to become $191.99 or $189.99.
   `main` (commit `3e0d185`, December 15) brought the switch back on the pricing page, showing $7.99 and $15.99 a month "billed yearly". It changes the page only: checkout still creates monthly subscriptions at $9.99 and $19.99. This branch removes the switch again when it merges `main`. The repository owner must confirm this before merge. To keep yearly prices, add a yearly Stripe price (ending in .99) and a yearly checkout first.
2. **The bids pack is $9.99.** It's a one-off pack rather than a subscription, but every price now ends in .99 so the catalogue reads the same everywhere, and it matches the open UI branch (`feat/ui-improvements-mascot`). `check_prices()` now holds packs to the rule too. Going back to $9.90 means editing `PACK_PRICE_CENTS` in both pricing files and relaxing the pack rule.
3. **Existing subscribers keep their old price.** Stripe doesn't reprice a subscription that already exists. Stripe is in test mode only, so no paying customer is affected. If live subscriptions exist at $9 or $19 before launch, they would need migrating in Stripe (or cancelling and starting again) to move to $9.99 or $19.99.
4. **Marketplace add-ons keep the .99 prices** in the table above. They have no checkout yet; the client should confirm them before add-ons go on sale.

## Merging with `feat/ui-improvements-mascot`

That branch changes some of the same prices in the frontend only. Where the two differ, keep this branch's version: prices come from `lib/pricing.ts` (the bids pack is $9.99 on both branches now), and the pricing page has no yearly switch (that branch computes yearly prices as `Math.floor(p * 0.8) + 0.99`). The `formatCurrency` change is identical on both branches.
