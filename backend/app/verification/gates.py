"""One place that answers "may this member do X, and if not, what do they still need to verify?".

Every money feature (project credit, bank transfers, member transfers, cards, early payment) asks `check(user_id,
action)` instead of reading the capital profile's KYC field itself, so verification expiry, the levels and the
requirements are decided the same way everywhere.

The answer is machine-readable so the frontend can open the right verification step in place:

    {"ok": False, "action": "credit", "requires": ["identity"], "levelNeeded": 1, "level": 0,
     "identityStatus": "expired", "message": "Your identity verification expired on Dec 01, 2026. Verify again ..."}

`requires` lists check types from verification.service.TYPES (identity, bank_account, income, background, credit) in
the order the member should do them. `detail(answer)` is the subset the API adds to a refusal (see `error_extra`).
"""
from .. import records
from . import service

# What each action asks for. `level` is the verification level (service.LEVELS) that satisfies it.
ACTIONS = {
    "credit": {"label": "request project credit", "requires": ("identity",), "level": 1},
    "early_pay": {"label": "get paid early", "requires": ("identity",), "level": 1},
    "card": {"label": "get a card", "requires": ("identity",), "level": 1},
    "internal_send": {"label": "send money to other members", "requires": ("identity",), "level": 1},
    "bank_transfer": {"label": "move money to or from your bank", "requires": ("identity", "bank_account"), "level": 2},
    "investor_withdraw": {"label": "withdraw", "requires": ("identity",), "level": 1},
    "invest": {"label": "invest", "requires": ("identity",), "level": 1},
    "raise": {"label": "publish a raise", "requires": ("identity",), "level": 1},
}


def _identity_status(state: dict) -> tuple[str, object]:
    """verified | expired | in_review | pending | failed | none, and when it expired (or expires)."""
    identity = state["checks"].get("identity")
    if state["identity_ok"]:
        return "verified", (identity or {}).get("expires_at") if service.is_current_pass(identity) else None
    if identity and identity["status"] in ("passed", "expired"):
        return "expired", identity.get("expires_at")
    if state.get("kyc_status") == "expired":
        return "expired", (identity or {}).get("expires_at")
    if identity and identity["status"] in ("pending", "in_review", "failed", "needs_info"):
        return identity["status"], None
    return "none", None


async def check(user_id: str, action: str) -> dict:
    spec = ACTIONS[action]
    state = await service.state(user_id, with_bank_checks=False)
    identity_status, expires = _identity_status(state)
    if identity_status == "expired":
        # Lazily catch up with the expiry job so every other reader of the capital profile agrees from now on.
        await service.expire_identity(user_id)
    have = {"identity": state["identity_ok"], "bank_account": state["bank_ok"], "income": state["income_ok"],
            "background": state["background_ok"]}
    missing = [r for r in spec["requires"] if not have.get(r, False)]
    answer = {"ok": not missing, "action": action, "requires": missing, "levelNeeded": spec["level"],
              "level": state["level"], "identityStatus": identity_status,
              "identityExpiresAt": records.aware(expires) if expires else None, "message": ""}
    if missing:
        answer["message"] = _message(spec["label"], missing, identity_status, expires)
    return answer


def _message(label: str, missing: list[str], identity_status: str, expires) -> str:
    if "identity" in missing:
        if identity_status == "expired":
            when = f" on {records.aware(expires):%b %d, %Y}" if expires else ""
            return f"Your identity verification expired{when}. Verify your identity again to {label}."
        if identity_status in ("pending", "in_review"):
            return f"Your identity check is still being reviewed. You can {label} once it passes."
        return f"Verify your identity to {label}."
    names = {"bank_account": "a payout bank account", "income": "your income", "background": "a background check",
             "credit": "a credit check"}
    return f"Verify {' and '.join(names.get(m, m) for m in missing)} to {label}."


def detail(answer: dict) -> dict:
    """What an API refusal carries next to its human-readable `detail` message."""
    return {"code": "verification_required", "requires": answer["requires"], "levelNeeded": answer["levelNeeded"],
            "level": answer["level"], "identityStatus": answer["identityStatus"], "message": answer["message"]}


async def identity_verified(user_id: str) -> bool:
    return (await check(user_id, "internal_send"))["ok"]
