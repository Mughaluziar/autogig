"""Real Circle SANDBOX check. Run from backend/ after putting the credentials in backend/.env (gitignored):

    cd backend && PYTHONPATH=. python ../scripts/ops/circle-sandbox-check.py [--wallet-set] [--wallet] [--balance WALLET_ID]
                                                                           [--transfer WALLET_ID 0xDEST AMOUNT]

Default (no flags): authentication only, which reads Circle's entity public key and moves nothing. Each flag adds one
real sandbox call (testnet, Base Sepolia). Prints results, never the key or the entity secret. Output lines start with
"REAL:" because they come from Circle, unlike the mocked unit tests.
"""
import asyncio
import sys

from app.circle import client
from app.config import get_settings


async def main(argv: list[str]) -> int:
    s = get_settings()
    print("config:", client.status())
    if not client.configured():
        print("CIRCLE_API_KEY is not set in backend/.env"); return 2
    try:
        print("REAL: auth ->", await client.verify_auth())
        missing = [n for n, v in (("CIRCLE_ENTITY_SECRET", s.circle_entity_secret), ("CIRCLE_WALLET_SET_ID", s.circle_wallet_set_id)) if not (v or "").strip()]
        if "--wallet-set" in argv:
            print("REAL: wallet set ->", await client.create_wallet_set("check-wallet-set"))
            print("Put that id in CIRCLE_WALLET_SET_ID.")
        if "--wallet" in argv:
            print("REAL: wallet ->", await client.create_wallet("check-wallet-1"))
        if "--balance" in argv:
            print("REAL: balances ->", await client.balances(argv[argv.index("--balance") + 1]))
        if "--transfer" in argv:
            i = argv.index("--transfer")
            wallet, dest, amount = argv[i + 1:i + 4]
            out = await client.transfer(f"check-{wallet}-{dest}-{amount}", wallet, dest, amount)
            print("REAL: transfer submitted ->", out)
            print("Poll with --tx", out.get("id"), "or wait for the webhook; a transfer isn't confirmed until state is COMPLETE.")
        if "--tx" in argv:
            print("REAL: transaction ->", await client.get_transaction(argv[argv.index("--tx") + 1]))
        if missing:
            print("Still needed for wallets/transfers:", ", ".join(missing))
    except client.CircleError as exc:
        print("FAILED:", exc); return 1
    return 0


sys.exit(asyncio.run(main(sys.argv[1:])))
