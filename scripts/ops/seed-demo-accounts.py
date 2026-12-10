"""Create pre-verified DEMO accounts in the configured database (idempotent, accounts only, no money, no data).

    cd backend && MONGODB_URI=... MONGODB_DB=autopilot PYTHONPATH=. python ../scripts/ops/seed-demo-accounts.py --yes [--out FILE]

Passwords are random, written ONLY to the private file (mode 600; default ~/autogig-backups/demo-accounts.txt) and never printed
or logged. Addresses are on the reserved `.example.test` domain: they can't receive mail, so nobody can take them over via reset.
Existing accounts are left untouched. Compliance/operator staff roles are granted by the owner in the app (Compliance console),
and the owner account itself comes from OWNER_EMAILS. Simulated modules stay labelled; nothing here enables real money."""
import asyncio
import os
import secrets
import sys
from pathlib import Path

from app import auth, db

ACCOUNTS = [
    ("Demo Agency", "agency@demo.example.test", "admin", "Demo Agency Ltd"),
    ("Demo Freelancer One", "freelancer1@demo.example.test", "freelancer", None),
    ("Demo Freelancer Two", "freelancer2@demo.example.test", "freelancer", None),
    ("Demo Investor One", "investor1@demo.example.test", "investor", None),
    ("Demo Investor Two", "investor2@demo.example.test", "investor", None),
]


async def main(argv: list[str]) -> int:
    if "--yes" not in argv:
        print("Refusing without --yes (this writes to the database named by MONGODB_URI/MONGODB_DB)."); return 2
    if not db.enabled():
        print("No database configured."); return 2
    out = Path(argv[argv.index("--out") + 1] if "--out" in argv else Path.home() / "autogig-backups" / "demo-accounts.txt")
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for name, email, role, company in ACCOUNTS:
        password = "Demo-" + secrets.token_urlsafe(14)
        created = await db.create_user(name, email, auth.hash_password(password), role, company, {"email_verified": True})
        print(("created " if created else "exists  ") + f"{role:10} {email}")
        if created:
            lines.append(f"{email}\t{password}")
    if lines:
        fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a") as f:
            f.write("\n".join(lines) + "\n")
        print(f"passwords for the new accounts: {out}")
    return 0


sys.exit(asyncio.run(main(sys.argv[1:])))
