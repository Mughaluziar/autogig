"""Payment and card provider integration layer (provider-ready, SIMULATED).

What exists so that a partner can be switched in without touching product code:

  base.py      the interfaces a partner adapter implements: PaymentRails (payouts and collections) and CardIssuing
  simulated.py the simulated adapters used until partner APIs and approved financial terms arrive
  registry.py  picks the adapter per capability from settings and refuses a live one until
               FINANCE_PROVIDERS_APPROVED=true; readiness report for the dashboard
  outbox.py    every money movement a partner would have to execute, recorded once (idempotency key), dispatched
               with retries and backoff, and tracked to settled / failed / returned
  webhooks.py  signed (HMAC-SHA256, timestamped) and de-duplicated provider events, routed to the outbox,
               verification results and issuer card authorizations

The capital ledger stays the source of truth for balances; an outbox operation points at the ledger entry it
executes. HTTP routes: app/routers/providers.py. Docs: docs/finance-compliance.md (provider integration checklist).
"""
