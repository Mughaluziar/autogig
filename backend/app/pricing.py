"""Prices AutoGig sells, in one place.

Every amount here is integer cents. The dollar `price` that API responses carry
(existing clients read it) is derived from the cents for display only; anything
sent to Stripe or compared against a Stripe amount uses the cents, so no money
goes through float arithmetic.

The client's rule (December 2026): every price ends in .99. It was asked for
the subscription plans; the add-ons billed monthly and the one-off credit packs
follow it too, so the whole catalogue reads the same (the bids pack moved from
$9.90 to $9.99). The free plan (0) is allowed. check_prices() runs when this
module is imported, so a price that breaks the rule stops the app at startup
(and fails the tests) instead of reaching checkout.

Plans are billed monthly only: checkout creates a monthly Stripe subscription
and there is no yearly price.

The frontend mirrors these numbers in lib/pricing.ts; tests/test_pricing.py
checks the two agree. Change both together.
"""

PLAN_INTERVAL = "month"

#: Subscription plans, billed every PLAN_INTERVAL. Basic ("free") costs nothing.
PLAN_PRICE_CENTS: dict[str, int] = {
    "free": 0,
    "plus": 999,
    "pro": 1999,
}

#: One-off credit packs (not subscriptions).
PACK_PRICE_CENTS: dict[str, int] = {
    "bids": 999,
    "profiles": 599,
}

#: Marketplace add-ons billed monthly (seed.ADDON_MARKETPLACE shows them as "$X.99/mo").
#: Add-ons sold per project, per block of hours or per minute aren't subscriptions and stay in seed.py.
ADDON_MONTHLY_CENTS: dict[str, int] = {
    "ad1": 2999,   # Featured Listing
    "ad2": 4999,   # Priority Dispatch
    "ad3": 1999,   # Verified Badge
    "ad7": 1599,   # Custom Micro-site Domain
    "ad8": 9999,   # Market Rate Reports
    "ad9": 19999,  # White-Label Pack
}


class PricingError(ValueError):
    """A price in this module breaks a pricing rule."""


def dollars(cents: int) -> float:
    """Dollars for the `price` fields clients already read. For display and records only: do the
    arithmetic in cents."""
    return cents / 100


def usd(cents: int) -> str:
    """'$19.99' from cents, always to the cent."""
    return f"${cents // 100:,}.{cents % 100:02d}"


def monthly_label(cents: int) -> str:
    """'$29.99/mo' from cents."""
    return f"{usd(cents)}/mo"


def plan_price_cents(plan_id: str) -> int:
    return PLAN_PRICE_CENTS[plan_id]


def plan_price(plan_id: str) -> float:
    return dollars(PLAN_PRICE_CENTS[plan_id])


def pack_price_cents(pack_id: str) -> int:
    return PACK_PRICE_CENTS[pack_id]


def pack_price(pack_id: str) -> float:
    return dollars(PACK_PRICE_CENTS[pack_id])


def recurring_prices() -> dict[str, int]:
    """Every recurring price, keyed 'plan:<id>' or 'addon:<id>'."""
    return {**{f"plan:{k}": v for k, v in PLAN_PRICE_CENTS.items()},
            **{f"addon:{k}": v for k, v in ADDON_MONTHLY_CENTS.items()}}


def ends_in_99(cents: int) -> bool:
    """True for a price like $19.99. Free (0) passes too."""
    return cents == 0 or cents % 100 == 99


def _whole_cents(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def check_prices() -> None:
    """Every amount is whole, non-negative cents; every recurring price ends in .99; a credit pack
    costs something and ends in .99 too. Raises PricingError naming every price that doesn't."""
    problems = [f"{key} = {cents!r}: not whole cents"
                for key, cents in {**recurring_prices(), **{f"pack:{k}": v for k, v in PACK_PRICE_CENTS.items()}}.items()
                if not _whole_cents(cents)]
    problems += [f"{key} = {cents}: a recurring price must end in .99" for key, cents in recurring_prices().items()
                 if _whole_cents(cents) and not ends_in_99(cents)]
    problems += [f"pack:{key} = 0: a credit pack can't be free" for key, cents in PACK_PRICE_CENTS.items() if cents == 0]
    problems += [f"pack:{key} = {cents}: a credit pack must end in .99" for key, cents in PACK_PRICE_CENTS.items()
                 if _whole_cents(cents) and cents and not ends_in_99(cents)]
    if problems:
        raise PricingError("Invalid prices in app/pricing.py: " + "; ".join(problems))


check_prices()
