"""Who may open the simulated money modules (Banking, Marketplace, Capital, Token).

These record entries in AutoGig's own ledger and move no real money. They are meant for controlled investor
demonstrations, not for ordinary public users, so access is a setting (SIMULATED_MODULES):
  off      only platform owners
  invited  platform owners and accounts an owner has granted access to (the production default)
  all      every signed-in user (the default outside production)
"""
from fastapi import Depends, HTTPException, Request

from .auth import current_user, is_owner
from .config import get_settings

DENIED = "This module is a demonstration and is not available to your account."


def allowed(account: dict | None, user: dict) -> bool:
    if is_owner(user):
        return True
    mode = get_settings().simulated_modules_mode
    if mode == "all":
        return True
    return mode == "invited" and bool((account or {}).get("simulated_access"))


def protection_state(account: dict | None, user: dict) -> str:
    """'off' (the center doesn't exist: 404 for everyone, owners included), 'denied' or 'open'."""
    mode = get_settings().protection_center_mode
    if mode == "off":
        return "off"
    if mode == "all" or is_owner(user):
        return "open"
    acct = account or {}
    return "open" if acct.get("simulated_access") or acct.get("protection_access") else "denied"


def require_simulated_access(request: Request, user: dict = Depends(current_user)) -> dict:
    if (get_settings().environment == "production" and user.get("role") == "investor"
            and request.method not in {"GET", "HEAD", "OPTIONS"}):
        raise HTTPException(403, "Investor actions are closed. Historical records remain available.")
    if not allowed(getattr(request.state, "account", None), user):
        raise HTTPException(403, DENIED)
    return user
