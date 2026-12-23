"""The values on the agency Settings page (`/dashboard/settings`) that the server acts on.

They live in the user's settings document (`PATCH /api/settings`):

    matchThreshold               Job Radar alerts only for new matches at or above this score (0-100).
    budgetFloor                  Job Radar alerts skip gigs whose budget, in US dollars, is below this amount.
    notifications.newJob         false: no Job Radar alerts.
    notifications.proposalReply  false: no in-app alert when a new inbox message arrives (the message is still kept).

The page's daily limit is the bid rules' `dailyBidCap` (app/bids.py), which every AutoGig send already checks.

A value nobody saved falls back to what the page shows (seed.SETTINGS). Freelancer accounts don't have the page, so
for them an unsaved budget floor is 0 and their alerts work as before.
"""
import math

from . import seed

MAX_BUDGET_FLOOR = 10_000_000
NOTIFICATION_SWITCHES = ("newJob", "proposalReply", "payment", "weeklyReport", "marketing")
DIGESTS = ("realtime", "daily", "weekly", "off")


def _number(value, low: float, high: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return value if low <= value <= high else None


def match_threshold(saved: dict) -> float:
    value = _number(saved.get("matchThreshold"), 0, 100)
    return seed.SETTINGS["matchThreshold"] if value is None else value


def budget_floor(saved: dict, role: str) -> float:
    value = _number(saved.get("budgetFloor"), 0, MAX_BUDGET_FLOOR)
    if value is not None:
        return value
    return 0 if role == "freelancer" else seed.SETTINGS["budgetFloor"]


def wants(saved: dict, switch: str) -> bool:
    """Whether the user wants this kind of notification. On unless they turned it off."""
    notifications = saved.get("notifications")
    return not (isinstance(notifications, dict) and notifications.get(switch) is False)


def below_floor(job: dict, floor: float) -> bool:
    """True for a gig whose known budget in US dollars is under `floor`. Hourly rates, salaries and other currencies
    can't be compared with it, so they are never below it."""
    if floor <= 0 or job.get("kind") != "gig" or job.get("rateType") == "hourly":
        return False
    if str(job.get("currency") or "").upper() != "USD":
        return False
    budget = _number(job.get("budget"), 0, math.inf)
    return budget is not None and budget < floor


def problem(body: dict) -> str | None:
    """Why a settings change can't be saved, or None. Checks only the values above."""
    if "matchThreshold" in body and _number(body["matchThreshold"], 0, 100) is None:
        return "The match threshold must be a number from 0 to 100."
    if "budgetFloor" in body and _number(body["budgetFloor"], 0, MAX_BUDGET_FLOOR) is None:
        return "The minimum client budget must be a number from 0 to 10,000,000."
    if "notifications" in body:
        notifications = body["notifications"]
        if not isinstance(notifications, dict) or len(notifications) > 20:
            return "Notifications must be a set of on and off switches."
        if any(k in notifications and not isinstance(notifications[k], bool) for k in NOTIFICATION_SWITCHES):
            return "Each notification switch must be on or off."
        if "digest" in notifications and notifications["digest"] not in DIGESTS:
            return "The digest must be realtime, daily, weekly or off."
    return None
