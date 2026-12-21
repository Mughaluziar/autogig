"""Career support: a practical plan for getting income back after a gap, built from the member's own data.

Everything here points at things AutoGig already does (open specs in the freelancer pool, Job Radar, profiles, bids);
nothing is invented and nothing is promised. The plan changes with the member's situation: a fresh gap gets pipeline
steps, a long one gets a skills and profile reset, and an income gap also surfaces the other protection options in the
order they make sense (savings first, then assistance for an emergency, then a repayable advance).
"""
from ..pool import store as pool_store
from . import earnings


LINKS = {
    "freelancer": {"specs": "/freelancer/specs", "profile": "/freelancer/profile", "clients": "/freelancer/messages",
                   "radar": None},
    "agency": {"specs": "/dashboard/pool", "profile": "/dashboard/profile", "clients": "/dashboard/conversations",
               "radar": "/dashboard/job-radar"},
}


async def plan(user: dict) -> dict:
    user_id = user["id"]
    links = LINKS["freelancer" if user.get("role") == "freelancer" else "agency"]
    history = await earnings.history(user_id, months=12)
    s = history["summary"]
    gap = s["monthsSinceLastIncome"]
    open_specs = await pool_store.find("specs", {"status": "open"}, limit=500)
    my_bids = await pool_store.find("bids", {"freelancer_id": user_id}, limit=500)
    bid_on = {b["spec_id"] for b in my_bids if b.get("status") != "withdrawn"}
    unbid = [sp for sp in open_specs if sp["id"] not in bid_on]
    stage = "steady" if gap is not None and gap == 0 else "gap" if gap is not None and gap <= 2 else \
        "long_gap" if gap is not None else "starting"
    steps = []
    if unbid:
        steps.append({"id": "bid_specs", "label": f"Bid on {min(len(unbid), 5)} open specs in the freelancer pool",
                      "detail": f"{len(unbid)} open specs you haven't bid on.", "href": links["specs"]})
    if links["radar"]:
        steps.append({"id": "job_radar", "label": "Run Job Radar for fresh marketplace leads", "href": links["radar"],
                      "detail": "Scans the marketplaces you connected for jobs that match your profile."})
    if stage in ("gap", "long_gap", "starting"):
        steps.append({"id": "refresh_profile", "label": "Refresh your profile headline and portfolio",
                      "detail": "Lead with your two strongest recent results; add one new sample.", "href": links["profile"]})
        steps.append({"id": "past_clients", "label": "Message three past clients",
                      "detail": "Ask about upcoming work or a referral. Repeat clients are the fastest way back.",
                      "href": links["clients"]})
    if stage == "long_gap":
        steps.append({"id": "skills", "label": "Add one in-demand skill to your offer",
                      "detail": "Look at the open specs you skipped: the skills they ask for most are a good next one.",
                      "href": links["specs"]})
    support = []
    if stage in ("gap", "long_gap"):
        support = [
            {"id": "savings", "label": "Use your emergency savings pocket first", "href": "#savings"},
            {"id": "assistance", "label": "Emergency assistance for an urgent expense (a grant, not repaid)", "href": "#assistance"},
            {"id": "advance", "label": "A Safety Net advance if your record qualifies (repaid in installments)", "href": "#advances"},
        ]
    return {"stage": stage, "monthsSinceLastIncome": gap, "monthsWithIncome12": s["monthsWithIncome12"],
            "openSpecs": len(open_specs), "openSpecsNotBid": len(unbid), "steps": steps, "support": support}
