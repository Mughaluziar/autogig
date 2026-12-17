"""Storage for marketplace accounts and the proofs that verified them.

  marketplace_accounts  one per profile a user added (unique per user, platform and handle)
  account_proofs        one per piece of evidence used: a profile, an email's DKIM signature, a platform mailbox.
                        `key` is an HMAC, unique across all users, so one proof can't verify two accounts.
"""
from .. import records
from ..records import Unique

accounts = records.collection(
    "marketplace_accounts",
    uniques=[Unique(("user_id", "platform", "handle_key"), "one_profile_per_handle", "You already added this profile.")],
    indexes=[[("user_id", 1), ("created_at", -1)]],
)
proofs = records.collection(
    "account_proofs",
    uniques=[Unique(("key",), "one_use_per_proof", "This proof was already used.")],
    indexes=[[("user_id", 1)], [("account_id", 1)]],
)

MAX_ACCOUNTS = 30


async def list_for(user_id: str) -> list[dict]:
    return await accounts.find({"user_id": user_id}, limit=MAX_ACCOUNTS * 2)


async def get(user_id: str, account_id: str) -> dict | None:
    return await accounts.get(account_id[:64], user_id=user_id)


async def drop_proofs(user_id: str, account_id: str) -> None:
    for row in await proofs.find({"user_id": user_id, "account_id": account_id}, limit=50):
        await proofs.delete(row["id"], user_id=user_id)
