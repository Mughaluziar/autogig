# Investor and partner demonstration, Monday 2026-12-14

## Say this up front
AutoGig is in beta. No real money moves. Order protection, early pay, investing, pools, tokens and crypto are
simulations; cards and lending are not available; online payment is not switched on; AutoBot chat is not switched on.

## Safe to show on the live site (https://autogig-pi.vercel.app), no account needed
Home page and persona switch, job radar preview, protection calculator (say "simulated"), AutoBot guided tour,
pricing, transparency (simulated figures), legal pages.

## Signed in on the live site
* Create the demo account yourself the day before, with a team-owned email, and sign in once on the demo device.
* A new account sees the work tools. **Money modules (banking, marketplace, capital, token) are hidden**: in production
  only owners and accounts an owner has invited can open them. To show them live, use an owner account you already have.
* Do not type real client data, bank details or card numbers.
* Open the site a few minutes early: the API host can take a while to answer the first request after being idle.

## Showing the simulated money features without production access
Run the local stack on the demo laptop (`scripts/qa/local-api.py` with `SIMULATED_MODULES=all`, seeded by
`scripts/qa/crypto-pools-seed.mjs`, and the website built with `BACKEND_API_URL=http://localhost:8010`). All data is
fabricated test data: say so.

## Do not promise
Insurance cover or payouts, returns, a card or loan date, live payments, bank partners, or the Financial Safety Net
(designed, not built).

## If something fails
Refresh once; then continue with screenshots. Do not deploy anything on the day.
