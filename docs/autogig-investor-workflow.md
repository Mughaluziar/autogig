# AutoGig investor experience (simulated prototype)

**Everything on these screens is a simulation.** No real money is accepted, held, lent or paid out; no return is promised; the
AutoGig token is not issued. Real investor access is a regulated activity and is BLOCKED pending legal advice (`docs/autogig-funding-requirements.md` #4).

## Screens (`/investor/credit`)
| Section | Content | Notes |
|---|---|---|
| Simulation banner | Plain statement that nothing is real | On every page; also the platform-wide simulated banner |
| Funding pool overview | Contributions, available to allocate, committed, outstanding credit, fees, defaults written off, cash | Losses are shown next to fees |
| Add a demo contribution | $10-$10,000, risk acknowledgement required, idempotency key per form | Cannot be withdrawn in this prototype |
| Simulated statement | Contributed, share of pool, attributed fees (70% of fee income pro rata), attributed losses, **simulated net result (can be negative)** | Wording: "never a forecast". Integer maths |
| Allocations | Every credit funded from the pool, anonymised: reference, date, grade, amount, principal repaid, status | Transparency without personal data |
| Transaction history | Own contributions | |
| Risk disclosures | Default, concentration, no insurance/guarantee, token not issued | |
| Wallet (read-only) | Chooser of discovered browser wallets, shows shortened address and network name | The page only calls `eth_requestAccounts` and `eth_chainId`: no signing, no transaction, no key or seed input; nothing stored or sent to the server. Enforced by a build check and a browser test that records every call |

## Crypto pools (`/investor/pools`, simulated USDC)
Added 2026-12-06. Two USDC pools with simulated deposit, withdrawal and payout workflows:

- **Deposits** come from the Autopilot USDC balance or a linked wallet, which shows simulated confirmations.
- **Withdrawals** go through a review threshold, a notice period and a first-in, first-out queue limited by the pool's
  liquid USDC.
- **Payouts** are declared only from realised income, split pro rata and approved by a second person. Each investor takes
  them as USDC or reinvests them.

No USDC is held or moved and no chain is contacted. Details, rules and the demo script are in `docs/crypto-pools.md`. Real
pools stay BLOCKED for the same legal reasons as the credit pool.

## Not provided on purpose
No projected-return calculator or chart, no "APY", no revenue-share contract, no withdrawal of credit-pool contributions (the crypto
pools have a *simulated* withdrawal queue), no secondary market, no token purchase, no exchange listing. Making any of them real is a
legal decision first.

## Open questions for counsel
Who may be an investor and where; whether a pooled credit product is a collective investment scheme, a note or a loan participation;
what disclosures and cooling-off periods apply; how contributions are held; what the platform may call "interest"; whether fee-share
attribution constitutes a profit-sharing arrangement. See `docs/legal-review-questions.md`.
