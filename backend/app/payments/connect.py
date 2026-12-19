"""Stripe Connect: Express connected accounts for member payouts, and the `stripe_connect` payment rail.

Collection
  stripe_connect_accounts   one per user: the Express account id and Stripe's capability flags as last reported
                            (charges_enabled, payouts_enabled, details_submitted, requirements_due, disabled_reason),
                            plus the last bank payout Stripe told us about. No bank details: Stripe holds those.

Flow
  1. POST /api/payouts/stripe-account/onboard creates the Express account once per user (idempotency key per user,
     so a double click or a retry can't make two) and returns a single-use Stripe onboarding link.
  2. Stripe sends account.updated to the Connect webhook as the person fills in details; the flags here follow it.
     GET /api/payouts/stripe-account?refresh=true reads the account directly when the person comes back.
  3. Outbox payouts (providers/outbox.py) for that user go out as POST /v1/transfers to the connected account when
     PAYMENT_RAILS_PROVIDER=stripe_connect (and FINANCE_PROVIDERS_APPROVED=true, see providers/registry.py). The
     outbox idempotency key is Stripe's idempotency key, so a retried dispatch never pays twice. Stripe moves the
     transfer into the connected balance at once, so the operation is settled when Stripe accepts it; Stripe then
     pays the balance out to the person's bank on the account's schedule (payout.paid / payout.failed).
  4. transfer.reversed (a platform event) marks the operation returned.

Nothing here runs without STRIPE_SECRET_KEY; the status endpoint then answers configured:false.
"""
import logging

from .. import records
from ..config import get_settings
from ..providers.base import RailResult
from ..records import Unique
from . import stripe_api

log = logging.getLogger("autopilot.payments")

accounts = records.collection(
    "stripe_connect_accounts",
    uniques=[Unique(("user_id",), "one_connect_account_per_user", "This account already has a payout account."),
             Unique(("account_id",), "one_user_per_connect_account", "This payout account is linked elsewhere.")],
    indexes=[[("account_id", 1)]],
)

CONNECT_EVENTS = ("account.updated", "account.application.deauthorized", "payout.paid", "payout.failed",
                  "transfer.reversed")
# Delivered to the platform endpoint (transfers are the platform's objects); the rest arrive on the Connect endpoint.
PLATFORM_CONNECT_EVENTS = ("transfer.reversed",)
RAIL_NAME = "stripe_connect"


class ConnectError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def configured() -> bool:
    return stripe_api.configured(get_settings())


def payout_page(user: dict) -> str:
    """Where a person manages payouts; Stripe's onboarding returns here."""
    return "/freelancer/earnings" if user.get("role") == "freelancer" else "/dashboard/money"


def _fields_from(acct: dict) -> dict:
    req = acct.get("requirements") if isinstance(acct.get("requirements"), dict) else {}
    due = [str(x)[:100] for x in (req.get("currently_due") or []) + (req.get("past_due") or [])
           if isinstance(x, str)]
    return {
        "charges_enabled": bool(acct.get("charges_enabled")), "payouts_enabled": bool(acct.get("payouts_enabled")),
        "details_submitted": bool(acct.get("details_submitted")),
        "requirements_due": sorted(set(due))[:50],
        "disabled_reason": str(req.get("disabled_reason") or "")[:100] or None,
        "country": str(acct.get("country") or "")[:2] or None,
    }


def view(row: dict | None) -> dict:
    """What the payouts page shows."""
    if not row or row.get("deauthorized"):
        return {"configured": configured(), "connected": False, "accountId": None, "chargesEnabled": False,
                "payoutsEnabled": False, "detailsSubmitted": False, "requirementsDue": [], "disabledReason": None,
                "status": "not_connected", "lastPayout": None, "deauthorized": bool((row or {}).get("deauthorized"))}
    payouts = bool(row.get("payouts_enabled"))
    # onboarding: details not sent yet; active: Stripe pays out; restricted: Stripe wants more; pending: under review
    status = ("onboarding" if not row.get("details_submitted") else "active" if payouts
              else "restricted" if row.get("disabled_reason") or row.get("requirements_due") else "pending")
    updated = records.aware(row.get("updated_at"))
    return {
        "configured": configured(), "connected": True, "accountId": row.get("account_id"),
        "chargesEnabled": bool(row.get("charges_enabled")), "payoutsEnabled": payouts,
        "detailsSubmitted": bool(row.get("details_submitted")), "requirementsDue": list(row.get("requirements_due") or []),
        "disabledReason": row.get("disabled_reason"), "status": status, "lastPayout": row.get("last_payout"),
        "deauthorized": False, "country": row.get("country"),
        "updatedAt": updated.isoformat() if hasattr(updated, "isoformat") else None,
    }


async def of_user(user_id: str) -> dict | None:
    return await accounts.find_one({"user_id": user_id})


async def _save(row: dict, fields: dict) -> dict:
    for _ in range(4):
        updated = await accounts.update(row["id"], fields, expect_version=row["version"])
        if updated:
            return updated
        row = await accounts.get(row["id"]) or row
    return row


async def ensure_account(user: dict) -> dict:
    """The user's connected account, creating it on first use."""
    settings = get_settings()
    if not stripe_api.configured(settings):
        raise ConnectError("Payouts through Stripe aren't switched on yet.", 503)
    row = await of_user(user["id"])
    if row and not row.get("deauthorized"):
        return row
    try:
        acct = await stripe_api.create_express_account(settings, user_id=user["id"], email=user.get("email"),
                                                       country=None, generation=int((row or {}).get("generation") or 0)
                                                       + (1 if row else 0))
    except stripe_api.StripeError:
        raise ConnectError("Stripe didn't respond, so no payout account was created. Try again in a moment.", 502)
    account_id = str(acct.get("id") or "")
    if not account_id.startswith("acct_"):
        raise ConnectError("Stripe returned no payout account.", 502)
    fields = {"account_id": account_id, "deauthorized": False, **_fields_from(acct)}
    if row:  # the earlier account was disconnected: a new generation gets a new idempotency key, so a fresh account
        return await _save(row, {**fields, "generation": int(row.get("generation") or 0) + 1, "last_payout": None})
    try:
        return await accounts.insert({"user_id": user["id"], "last_payout": None, "generation": 0, **fields})
    except records.Conflict:
        return await of_user(user["id"]) or {}


async def onboarding_link(user: dict) -> str:
    settings = get_settings()
    row = await ensure_account(user)
    page = f"{settings.site_url}{payout_page(user)}"
    try:
        return await stripe_api.create_account_link(settings, account_id=row["account_id"],
                                                    refresh_url=f"{page}?stripe=refresh",
                                                    return_url=f"{page}?stripe=return")
    except stripe_api.StripeError:
        raise ConnectError("Stripe didn't open the onboarding page. Try again in a moment.", 502)


async def dashboard_link(user: dict) -> str:
    settings = get_settings()
    if not stripe_api.configured(settings):
        raise ConnectError("Payouts through Stripe aren't switched on yet.", 503)
    row = await of_user(user["id"])
    if not row or row.get("deauthorized"):
        raise ConnectError("Set up payouts first.", 404)
    if not row.get("details_submitted"):
        raise ConnectError("Finish setting up payouts first; the Stripe dashboard opens once your details are in.")
    try:
        return await stripe_api.create_login_link(settings, row["account_id"])
    except stripe_api.StripeError:
        raise ConnectError("Stripe didn't open the payouts dashboard. Try again in a moment.", 502)


async def refresh(user: dict) -> dict | None:
    """Read the account from Stripe (the person just came back from onboarding)."""
    settings = get_settings()
    row = await of_user(user["id"])
    if not row or row.get("deauthorized") or not stripe_api.configured(settings):
        return row
    try:
        acct = await stripe_api.retrieve_connected_account(settings, row["account_id"])
    except stripe_api.StripeError:
        return row  # the stored flags are still the best answer
    return await _save(row, _fields_from(acct))


# --------------------------------------------------------------------------- #
# Webhook events (Connect endpoint, plus transfer.reversed from the platform endpoint)
# --------------------------------------------------------------------------- #
async def _notify(user_id: str, title: str, body: str, kind: str = "info") -> None:
    from .. import repo
    await repo.notify(user_id, title, body, kind=kind)


async def handle_event(event: dict) -> dict:
    etype = str(event.get("type") or "")
    obj = (event.get("data") or {}).get("object") or {}
    if not isinstance(obj, dict) or etype not in CONNECT_EVENTS:
        return {"received": True}
    account_id = str(event.get("account") or (obj.get("id") if etype == "account.updated" else "") or "")

    if etype == "transfer.reversed":
        from ..providers import outbox
        transfer_id = str(obj.get("id") or "")
        op = await outbox.apply_event("operation.returned", transfer_id,
                                      {"reason": "Stripe transfer reversed"}, provider=RAIL_NAME)
        if op and op.get("user_id"):
            await _notify(op["user_id"], "Payout reversed",
                          "A payout to your Stripe account was reversed. Our team has been alerted.", "warning")
        return {"received": True, "status": (op or {}).get("status"), "matched": op is not None}

    row = await accounts.find_one({"account_id": account_id}) if account_id else None
    if row is None:
        return {"received": True}

    if etype == "account.updated":
        before = bool(row.get("payouts_enabled"))
        row = await _save(row, _fields_from(obj))
        if row.get("payouts_enabled") and not before:
            await _notify(row["user_id"], "Payouts are ready", "Your Stripe account is verified. Payouts can go to your bank.")
        elif before and not row.get("payouts_enabled"):
            await _notify(row["user_id"], "Payouts paused",
                          "Stripe needs more information before it can pay you. Open your payout settings to finish.",
                          "warning")
        return {"received": True, "status": "updated"}

    if etype == "account.application.deauthorized":
        await _save(row, {"deauthorized": True, "payouts_enabled": False, "charges_enabled": False})
        await _notify(row["user_id"], "Stripe account disconnected",
                      "Your Stripe account was disconnected from AutoGig. Connect it again to receive payouts.", "warning")
        return {"received": True, "status": "deauthorized"}

    # payout.paid / payout.failed: the connected account's own bank payout.
    amount = obj.get("amount") if isinstance(obj.get("amount"), int) else 0
    payout = {"id": str(obj.get("id") or "")[:64], "status": "paid" if etype == "payout.paid" else "failed",
              "amount_cents": amount, "arrival_date": obj.get("arrival_date") if isinstance(obj.get("arrival_date"), int) else None,
              "failure_message": str(obj.get("failure_message") or "")[:200] or None}
    await _save(row, {"last_payout": payout})
    if etype == "payout.paid":
        await _notify(row["user_id"], "Payout sent", f"${amount / 100:,.2f} is on its way to your bank.")
        return {"received": True, "status": "paid"}
    await _notify(row["user_id"], "Payout failed",
                  f"Stripe couldn't send ${amount / 100:,.2f} to your bank"
                  + (f": {payout['failure_message']}" if payout["failure_message"] else ".")
                  + " Check your bank details in the Stripe dashboard.", "warning")
    return {"received": True, "status": "failed"}


# --------------------------------------------------------------------------- #
# The payment rail
# --------------------------------------------------------------------------- #
class StripeConnectRails:
    """PaymentRails adapter: outbox payouts become Stripe transfers to the member's connected account."""
    name = RAIL_NAME
    live = True

    async def submit(self, operation: dict) -> RailResult:
        settings = get_settings()
        if operation.get("kind") != "payout":
            return RailResult("failed", error="Stripe Connect only sends payouts; collections need a bank partner.")
        if not stripe_api.configured(settings):
            return RailResult("failed", error="STRIPE_SECRET_KEY is not set.", retryable=True)
        row = await of_user(str(operation.get("user_id") or "")) if operation.get("user_id") else None
        if not row or row.get("deauthorized"):
            return RailResult("failed", error="The member hasn't connected a Stripe payout account.")
        if not row.get("payouts_enabled"):
            return RailResult("failed", error="The member's Stripe account can't receive payouts yet "
                                              "(onboarding unfinished or restricted by Stripe).")
        subject = operation.get("subject") or {}
        try:
            transfer = await stripe_api.create_transfer(
                settings, amount_cents=int(operation["amount_cents"]), destination=row["account_id"],
                idem_key=str(operation["idem_key"]),
                metadata={"operation_id": operation.get("id", ""), "subject": f"{subject.get('type')}:{subject.get('id')}"},
                transfer_group=f"{subject.get('type')}_{subject.get('id')}")
        except stripe_api.StripeError as exc:
            retryable = exc.status is None or exc.status >= 500 or exc.status in (409, 429)
            return RailResult("failed", error=f"Stripe: {exc}"[:300], retryable=retryable)
        reference = str(transfer.get("id") or "")
        if not reference:
            return RailResult("failed", error="Stripe returned no transfer id.", retryable=True)
        return RailResult("settled", reference, data={"destination": row["account_id"]})
