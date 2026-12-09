# Circle sandbox (testnet USDC, Base Sepolia)

Status: adapter implemented and unit-tested against mocked Circle responses. **Not yet verified against the real Circle
sandbox**: that needs the client's key (below). No real money moves: live keys are refused, the chain and token are fixed
to Base Sepolia testnet USDC, and transfers are capped (`CIRCLE_MAX_TRANSFER_USDC`, default 25).

## Credentials
| Variable | Needed for | Where it comes from |
|---|---|---|
| `CIRCLE_API_KEY` (`TEST_API_KEY:...`) | any Circle call, auth check | Circle console, sandbox |
| `CIRCLE_ENTITY_SECRET` (64 hex chars) | creating wallets/wallet sets and transfers (Circle developer-controlled wallets require it, sealed per request) | generated once and **registered** with Circle; Circle returns a recovery file, store it offline |
| `CIRCLE_WALLET_SET_ID` | creating wallets | `POST /api/circle/wallet-sets` once the two above are set |
| Webhook subscription | confirmations | Circle console: subscribe `https://autopilot-api-ybq7.onrender.com/api/circle/webhook`; the public signing key is fetched from Circle automatically, no extra secret |

## Where to enter them
- **Local:** `backend/.env` (gitignored). **Production:** Render dashboard -> `autopilot-api` -> Environment (marked secret).
- **Never** in Vercel, in any `NEXT_PUBLIC_*` variable, in GitHub, in chat or in logs. The API never returns the key.

## Operations (staff with `finance.configure`; routes under `/api/circle`)
`GET /status` · `POST /verify` (authenticated read of the entity public key) · `POST /wallet-sets` · `POST /wallets` ·
`GET /wallets/{id}/balances` · `POST /transfers` · `GET /transactions/{id}` · `GET /confirmed`.
Every mutating call needs an `idempotencyKey`; the same key yields the same Circle idempotency UUID, so a retry cannot create
a second wallet or transfer.

## Webhook
`POST /api/circle/webhook`: ECDSA (SHA-256) signature checked against Circle's public key before parsing; unsigned or forged
calls get 401. Each `notificationId` is stored once and each Circle transaction id is recorded once (`circle_transactions`).

## Pool integration (deliberate limit)
Confirmed testnet transactions are recorded as evidence only. The crypto pools stay on the simulated ledger: nothing
credits a pool balance from a webhook yet. Doing that safely needs wallet-to-investor binding and operator approval rules,
to be designed once the sandbox flow is verified with the real key.
