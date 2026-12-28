"""Protection & Benefits Center: the freelancer safety net. SIMULATED PARTNERS, NO REAL MONEY.

AutoGig is the technology platform and, through licensed partners, a distributor. It is not an insurer, bank, lender or
investment fund. Every partner here is a simulated adapter until a contracted partner's API, sandbox and approved terms
exist (docs/protection-benefits-center.md, "Before anything is real").

Modules
  catalog.py       the nine sections, insurance categories, disclosures and wording rules
  ledger.py        segregated fund ledger: insurance premiums, assistance funds, member savings and protection
                   operations each live in their own fund, and one entry can never touch two funds
  store.py         record collections (versioned, unique constraints in both storage modes)
  consents.py      versioned disclosures and per-partner data-sharing consent (no partner call without one)
  partners/        adapter contracts, simulated partners, registry and the call wrapper that logs every partner call
  events.py        partner webhook events (authenticated by providers/webhooks.py), idempotent and order-safe
  insurance.py     marketplace: browse, compare, quote, enroll, premiums, renewals, cancellations, claims, documents,
                   commissions. Coverage is active only on the insurer's confirmation
  sponsored.py     automatic and platform-sponsored coverage based on work activity
  earnings.py      historical earnings verification from platform-verified sources
  funding.py       Safety Net advances: financial profile, reliability ranking, assisted assessment, personal limits,
                   applications and approvals. Repayable funding, kept separate from income protection insurance; the
                   agreement, schedule, repayment and default machinery is the project-credit module's (credit/)
  assistance.py    emergency assistance grants (platform-funded, not loans) with maker-checker decisions
  savings.py       emergency, long-term and tax set-aside pockets held by a bank partner, never by AutoGig
  legal.py, cyber.py, retirement.py, career.py   the remaining sections
  liquidity.py     crypto liquidity facility for future freelancer funding (allocation, monitoring, exposure limits,
                   reserves); allocations are simulated and real transfers are refused
  entitlements.py  which plan unlocks what; essential fraud tools and safety resources are never paywalled
  score.py         Freelancer Safety Score (coverage and stability, never worthiness) and income-interruption alerts
  overview.py      dashboard, protection wallet (separate balances, never summed), records export
  products.py      staff-managed product records, seeded from each insurance partner's adapter
  statements.py    partner statement import and two-way matching (reconciliation issues)
  fieldcrypt.py    field-level encryption of documents, claim descriptions and incident notes
  admin.py         operator views: reconciliation, commissions and revenue, program budgets, search, manual status
  jobs.py          the scheduled pass: retries, partner polling, renewals, sponsored coverage, alerts, renewal and
                   premium notices

HTTP routes: app/routers/protection.py. Lending capital and investments stay in the capital ledger (bridge:* and
cpool:* accounts); insurance premiums, assistance funds and savings are in this package's ledger. Nothing moves
between them.
"""
