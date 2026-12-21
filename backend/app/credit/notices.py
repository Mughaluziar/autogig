"""Decline reason codes and the notice an applicant receives when credit is declined (adverse-action style).

DRAFT WORDING, PENDING LEGAL REVIEW. The structure follows what an adverse-action notice usually carries (the
principal reasons, the date, whether a consumer report was used and from whom, the right to a free copy and to
dispute it, and how to ask for reconsideration), but the text has not been reviewed by counsel and the product is a
simulation. Every notice is marked `wordingStatus: "draft_pending_legal_review"` until that review is recorded.

The notice is stored on the application (`adverse_action_notice`) and in the append-only credit audit, and shown to
the applicant (GET /api/credit/applications/{id}/notice). An applicant may ask for reconsideration once, within
RECONSIDERATION_DAYS, which notifies the platform owners.
"""
from datetime import timedelta

from ..capital import store

WORDING_STATUS = "draft_pending_legal_review"
NOTICE_VERSION = "2026-12-draft-1"
RECONSIDERATION_DAYS = 60

REASON_CODES = {
    "verification_incomplete": "Required verification (identity, bank account or income) was incomplete or had expired.",
    "limit_exceeded": "The amount requested is more than your current credit limit.",
    "insufficient_history": "There isn't enough repayment or verified earnings history on AutoGig yet.",
    "prior_default": "A previous credit agreement went into default.",
    "credit_band": "Information in your credit report, obtained through a soft inquiry.",
    "income_unverified": "Your income couldn't be verified, or is too low for the amount requested.",
    "project_risk": "The project described carries too much risk (scope, client or timeline).",
    "incomplete_application": "The application was missing information needed to decide it.",
    "pool_capacity": "The credit pool doesn't have capacity for this request right now.",
    "other": "Another reason, described in the reviewer's note.",
}


class NoticeError(ValueError):
    pass


def clean_codes(codes: list[str] | None) -> list[str]:
    """Validated, de-duplicated codes in the order given (at most four principal reasons). None/empty means "other"."""
    out: list[str] = []
    for code in codes or []:
        code = str(code).strip().lower()
        if code not in REASON_CODES:
            raise NoticeError(f"Unknown decline reason {code!r}. Use one of: {', '.join(REASON_CODES)}.")
        if code not in out:
            out.append(code)
    return out[:4] or ["other"]


async def _credit_report_used(user_id: str, codes: list[str]) -> dict:
    from ..verification import service as verification
    check = await verification.latest(user_id, "credit")
    used = "credit_band" in codes or verification.is_current_pass(check)
    return {"used": bool(used),
            "agency": "SIMULATED credit bureau (no report was obtained in this demonstration)" if used else None,
            "inquiry": "soft" if used else None,
            "rights": ("You have the right to a free copy of your report from the agency within 60 days, and to dispute "
                       "anything in it that is inaccurate or incomplete with the agency. The agency didn't make this "
                       "decision and can't explain why it was made.") if used else None}


async def build(app: dict, codes: list[str], note: str, decided_by: str) -> dict:
    issued = store.now()
    return {
        "version": NOTICE_VERSION, "wordingStatus": WORDING_STATUS, "draft": True,
        "applicationId": app["id"], "issuedAt": issued, "product": app.get("product") or "project",
        "title": "Your credit application was not approved",
        "reasons": [{"code": c, "text": REASON_CODES[c]} for c in codes],
        "reviewerNote": (note or "").strip()[:500] or None,
        "creditReport": await _credit_report_used(app["user_id"], codes),
        "reconsideration": {
            "available": True, "deadline": issued + timedelta(days=RECONSIDERATION_DAYS),
            "how": ("Ask for reconsideration from this notice (or POST /api/credit/applications/{id}/reconsideration) "
                    "within 60 days. Tell us what changed or what we got wrong, such as newly verified income or a "
                    "corrected credit report. A platform owner who didn't make the first decision reviews it."),
        },
        "dispute": ("If you believe information we used is wrong, tell us in your reconsideration request. Disputes "
                    "about a credit report go to the agency named above."),
        "nonDiscrimination": ("Credit decisions never consider race, color, religion, national origin, sex, marital "
                              "status, age (if old enough to contract) or receipt of public assistance."),
        "decidedBy": decided_by, "settlement": "simulated",
        "notice": "DRAFT pending legal review. Simulated product: this is not a loan offer or a legal notice.",
    }


async def request_reconsideration(user: dict, app_id: str, note: str) -> dict:
    from . import service
    app = await store.get("credit_applications", app_id, user_id=user["id"])
    if not app or app["status"] != "declined" or not app.get("adverse_action_notice"):
        raise service.CreditError("Only a declined application with a notice can be reconsidered.", 404)
    if app.get("reconsideration"):
        raise service.CreditError("Reconsideration was already requested for this application.", 409)
    deadline = store.aware(app["adverse_action_notice"]["reconsideration"]["deadline"])
    if store.now() > deadline:
        raise service.CreditError("The 60-day window to ask for reconsideration has passed. You can apply again.", 409)
    note = " ".join((note or "").split())[:1000]
    if len(note) < 10:
        raise service.CreditError("Tell us briefly what changed or what we got wrong (at least 10 characters).", 422)
    out = await service._cas("credit_applications", app, {"reconsideration": {
        "requested_at": store.now(), "note": note, "status": "requested"}})
    await service.audit(user, "reconsideration_requested", "credit_application", app_id, {})
    await service._tell_operators("Credit reconsideration requested",
                                  f"An applicant asked to reconsider the decline of \"{app['title'][:60]}\".")
    return out
