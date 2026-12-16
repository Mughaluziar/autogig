"""Staff roles and permissions for the finance compliance modules.

Platform owners (OWNER_EMAILS) hold every permission. Any other account holds none until an owner grants it a staff
role; the grant lives on the account (`staff_roles`) and is written to the audit log. Account roles (freelancer,
investor, admin) are about what someone does on the platform; staff roles are about what they may review, and the two
are independent.

Separation of duties is enforced where decisions are made (compliance/approvals.py), not here: holding a permission
never lets someone decide their own case, approve their own request, or count twice toward a two-person approval.
"""
from fastapi import Depends, HTTPException, Request

from .. import db
from ..auth import current_user, is_owner

PERMISSIONS = {
    "compliance.view": "See the compliance dashboard: verification statuses, risk flags, approvals, disputes, audit log.",
    "compliance.review": "Decide verification reviews, triage risk flags and work disputes.",
    "compliance.approve": "Approve or reject early payments, claim payouts, dispute payouts, large crypto-pool "
                          "withdrawals, investor payouts, Safety Net advances, assistance grants, liquidity allocations "
                          "and sponsored coverage programs.",
    "finance.configure": "Propose and approve protection fees, advance terms and approval thresholds.",
    "audit.export": "Export the audit log and verify its hash chain.",
    "protection.view": "See the Protection & Benefits Center operations: partners, enrollments, claims, assistance, "
                       "fund ledgers, commissions, liquidity and reconciliation.",
    "protection.manage": "Run Protection & Benefits operations: partner status, sponsored programs, assistance budget, "
                         "commission remittance, liquidity requests and simulated partner events.",
    "staff.manage": "Grant and remove staff roles (platform owners only).",
}

STAFF_ROLES: dict[str, dict] = {
    "compliance_analyst": {"label": "Compliance analyst",
                           "permissions": {"compliance.view", "compliance.review"}},
    "compliance_officer": {"label": "Compliance officer",
                           "permissions": {"compliance.view", "compliance.review", "compliance.approve", "audit.export"}},
    "finance_admin": {"label": "Finance admin", "permissions": {"compliance.view", "finance.configure"}},
    "auditor": {"label": "Auditor (read-only)", "permissions": {"compliance.view", "audit.export", "protection.view"}},
    "benefits_admin": {"label": "Benefits operations", "permissions": {"compliance.view", "protection.view", "protection.manage"}},
}

OWNER_ONLY = {"staff.manage"}


def staff_roles_of(account: dict | None) -> list[str]:
    return sorted(r for r in (account or {}).get("staff_roles") or [] if r in STAFF_ROLES)


def permissions_for(user: dict, account: dict | None) -> set[str]:
    if is_owner(user):
        return set(PERMISSIONS)
    granted: set[str] = set()
    for role in staff_roles_of(account):
        granted |= STAFF_ROLES[role]["permissions"]
    return granted - OWNER_ONLY


def has(user: dict, account: dict | None, permission: str) -> bool:
    return permission in permissions_for(user, account)


def require(permission: str):
    """FastAPI dependency: the signed-in user must hold `permission`."""
    if permission not in PERMISSIONS:
        raise ValueError(f"Unknown permission {permission}")

    def guard(request: Request, user: dict = Depends(current_user)) -> dict:
        account = getattr(request.state, "account", None)
        if not has(user, account, permission):
            raise HTTPException(403, "Your account doesn't have access to this compliance area.")
        return {**user, "permissions": sorted(permissions_for(user, account)),
                "staff_roles": staff_roles_of(account)}
    return guard


def actor_of(user: dict) -> dict:
    """The audit/approval identity of a person acting through the API."""
    return {"id": user["id"], "email": user.get("email", ""), "kind": "staff" if user.get("permissions") else "user"}


SYSTEM = {"id": "system", "email": "", "kind": "system"}


async def set_staff_roles(owner: dict, user_id: str, roles: list[str]) -> dict:
    """Owner only (checked by the route). Replaces the account's staff roles."""
    from . import audit

    unknown = sorted(set(roles) - set(STAFF_ROLES))
    if unknown:
        raise HTTPException(422, f"Unknown staff role(s): {', '.join(unknown)}.")
    target = await db.find_user_by_id(user_id[:64])
    if not target:
        raise HTTPException(404, "No such account.")
    before = staff_roles_of(target)
    after = sorted(set(roles))
    await db.update_user(target["email"], {"staff_roles": after})
    await audit.record(actor_of(owner), "staff.roles_changed", "account", target["id"], user_id=target["id"],
                       detail={"before": before, "after": after})
    return {"userId": target["id"], "email": target["email"], "staffRoles": after}


async def staff_members() -> list[dict]:
    """Accounts holding a staff role. Owners are listed by the dashboard from OWNER_EMAILS separately."""
    rows = []
    for doc in await db.list_users():
        roles = staff_roles_of(doc)
        if roles:
            rows.append({"userId": doc.get("id"), "email": doc.get("email") or doc.get("_id"), "staffRoles": roles})
    return sorted(rows, key=lambda r: r["email"] or "")
