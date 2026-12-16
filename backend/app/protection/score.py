"""Safety Score and income-interruption alerts.

The Safety Score (0-100) says how protected a member is against the things that most often derail freelancers: an
uninsured loss, no cash buffer, an income gap, an account takeover, no retirement plan. Every point comes with its reason
and the next step that would raise it. It is never used to rank, hide or gate jobs or members (acceptance test AT-16), and
it is a different thing from the Reliability Ranking, which only exists for repayable funding (funding.py).

Income-interruption alert (Plus and Pro): a member who usually earns, and has had no verified income this month or last,
is told once per month, with the plan that fits (career support, savings, assistance, an advance).
"""
from .. import records, repo
from . import catalog, earnings, entitlements, insurance, ledger, store
from .store import enrollments

USED_FOR = "Shown to you only. Never used to rank, hide or gate jobs, clients or members."


def _c(code, label, points, max_points, reason, next_step=None):
    return {"code": code, "label": label, "points": max(0, min(points, max_points)), "max": max_points, "reason": reason,
            "next": next_step}


async def score(user_id: str, *, save: bool = True) -> dict:
    profile = await insurance.get_profile(user_id)
    recommended = catalog.recommended_categories(profile) if profile.get("country") else []
    active = [e for e in await enrollments.find({"user_id": user_id, "open": True}, limit=100)
              if insurance.coverage_state(e)["covered"]]
    covered = {e["category"] for e in active}
    need = [c for c in recommended if c not in covered]
    history = await earnings.history(user_id, months=12)
    s = history["summary"]
    bal = await ledger.balances()
    emergency = ledger.balance(bal, f"savings:held:emergency:{user_id}")
    avg = s["avgMonthly12Cents"]
    months_buffer = emergency * 10 // avg / 10 if avg else 0
    from ..verification import service as verification
    level = await verification.level_for(user_id)
    monitoring = await store.monitoring.find_one({"user_id": user_id, "live": True})
    open_incidents = [i for i in await store.cyber_incidents.find({"user_id": user_id}, limit=50) if i["status"] == "open"]
    retirement = await store.retirement_links.find({"user_id": user_id, "live": True}, limit=5)
    cov_points = 30 * len([c for c in recommended if c in covered]) // len(recommended) if recommended else 0
    parts = [
        _c("coverage", "Insurance coverage", cov_points, 30,
           (f"Covered for {len(recommended) - len(need)} of {len(recommended)} recommended types." if recommended
            else "Add your country and work details to see recommended cover."),
           {"label": f"Compare {catalog.CATEGORIES[need[0]]['label'].lower()}", "href": "#insurance"} if need else None),
        _c("buffer", "Emergency savings", 20 if months_buffer >= 3 else 10 if months_buffer >= 1 else 5 if emergency else 0, 20,
           f"Emergency pocket covers about {months_buffer:g} month(s) of your average income." if avg else
           "No verified income yet to size a buffer against.",
           {"label": "Turn on automatic savings", "href": "#savings"} if months_buffer < 3 else None),
        _c("stability", "Income stability", s["monthsWithIncome12"] * 15 // 12 + (5 if s["volatilityPermille"] <= 800 else 0), 20,
           f"Verified income in {s['monthsWithIncome12']} of the last 12 months.",
           {"label": "See your income-gap plan", "href": "#career"} if s["monthsWithIncome12"] < 9 else None),
        _c("security", "Account security", (5 if level >= 1 else 0) + (5 if level >= 2 else 0) + (5 if monitoring else 0), 15,
           f"{verification.LEVELS[level]['label']}; identity monitoring {'on' if monitoring else 'off'}.",
           {"label": "Finish verification", "href": "#verification"} if level < 2 else
           ({"label": "Turn on identity monitoring", "href": "#cyber"} if not monitoring else None)),
        _c("retirement", "Retirement plan", 10 if retirement else 0, 10,
           "A retirement account is linked." if retirement else "No retirement account linked.",
           None if retirement else {"label": "Link a retirement account", "href": "#retirement"}),
        _c("incidents", "No open security incidents", 0 if open_incidents else 5, 5,
           f"{len(open_incidents)} open incident(s) to finish." if open_incidents else "Nothing open.",
           {"label": "Finish the recovery steps", "href": "#cyber"} if open_incidents else None),
    ]
    total = sum(p["points"] for p in parts)
    out = {"score": total, "components": parts, "usedFor": USED_FOR, "month": records.now().strftime("%Y-%m")}
    if save:
        existing = await store.scores.find_one({"user_id": user_id, "month": out["month"]})
        try:
            if existing:
                await store.scores.update(existing["id"], {"score": total, "components": parts}, expect_version=existing["version"])
            else:
                await store.scores.insert({"user_id": user_id, "month": out["month"], "score": total, "components": parts})
        except records.Conflict:
            pass
    return out


async def history(user_id: str) -> dict:
    if not await entitlements.has(user_id, "safety_score_history"):
        return {"available": False, "months": []}
    rows = await store.scores.find({"user_id": user_id}, limit=12)
    return {"available": True, "months": sorted(({"month": r["month"], "score": r["score"]} for r in rows),
                                                key=lambda r: r["month"])}


async def interruption_check(user_id: str) -> dict | None:
    """Alert once a month when a member who usually earns has had none this month or last."""
    if not await entitlements.has(user_id, "safety_score_history"):
        return None
    h = await earnings.history(user_id, months=7)
    months = [m["total"] for m in h["months"]]
    usual = sum(1 for t in months[:-2] if t > 0) >= 3
    if not usual or months[-1] or months[-2]:
        return None
    month = h["months"][-1]["month"]
    try:
        alert = await store.alerts.insert({"user_id": user_id, "dedupe": f"income_gap:{month}", "kind": "income_gap",
                                           "severity": "medium", "title": "No verified income for two months",
                                           "body": "Your plan for getting work back, your savings, emergency assistance and a "
                                                   "Safety Net advance are in Protection & Benefits.", "read": False})
    except records.Conflict:
        return None
    await repo.notify(user_id, "We noticed a gap in your income",
                      "Open Protection & Benefits for a plan to get work back and the support you can use.", "info")
    return alert


async def alerts(user_id: str) -> list[dict]:
    return await store.alerts.find({"user_id": user_id}, limit=50)


async def mark_read(user_id: str, alert_id: str) -> dict | None:
    row = await store.alerts.get(alert_id)
    if not row or row["user_id"] != user_id:
        return None
    return await store.alerts.update(row["id"], {"read": True}, expect_version=row["version"])
