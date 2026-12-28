"""Cybersecurity and fraud protection for freelancers.

Free on every tier, never paywalled (entitlements: safety_tools, fraud_alerts):
  check_message   explains the scam patterns freelancers meet most (overpayment and fake checks, moving the chat off the
                  platform, upfront "equipment" or "training" fees, crypto or gift-card payment, requests for codes or
                  passwords, pressure to hurry). The text is analysed in memory and never stored
  check_link      warning signs in a link: lookalike domains of marketplaces and payment brands, raw IP addresses,
                  punycode, link shorteners, plain http, deep subdomain chains
  check_client    warning signs in what a prospective client asks for (free email for a "company", payment outside the
                  platform, a paid "test task" to the freelancer, a request to receive and forward money)
  incidents       a recovery checklist per incident kind, tracked to resolution; a fraud loss can lead to an assistance
                  request (fraud_recovery)
Plus and Pro: identity monitoring through a protection partner, whose signed alerts (identity.alert) become alerts here.

The checks are heuristics, labelled as such: a clean result never means a message or link is safe.
"""
import ipaddress
import re
from urllib.parse import urlsplit

from .. import records, repo
from ..compliance import audit, risk
from ..compliance.permissions import SYSTEM
from . import consents, entitlements, fieldcrypt, store
from .partners import registry
from .partners.base import PartnerRefused, PartnerUnavailable

IDENTITY_PARTNER = "sandbox_identity"
DISCLOSURE = "disclosure:identity_monitoring"
MAX_TEXT = 5_000
HEURISTIC = "These checks look for common warning signs. A clean result doesn't mean something is safe."

PATTERNS = (
    ("overpayment", "high", "Overpayment or check scam",
     r"\b(over ?paid|overpayment|send (back|the rest|the difference)|refund the (extra|difference)|cashier'?s check|"
     r"check (in|by) (the )?mail|deposit (the|this) check)\b",
     "Real clients don't overpay and ask for the difference back. The check bounces after you have sent real money."),
    ("off_platform", "medium", "Moving the conversation off the platform",
     r"\b(telegram|whats ?app|signal app|google hangouts?|text me at|contact me (on|at)|skype me|wechat)\b",
     "Moving off the platform removes payment protection and is the first step of most scams."),
    ("upfront_fee", "high", "You are asked to pay first",
     r"\b(registration fee|training fee|starter kit|pay for (the )?(equipment|software|training|kit)|buy (the )?(equipment|"
     r"laptop|software) (from|through) (our|my)|vendor will (send|ship)|reimburse(d)? (you )?later)\b",
     "A client pays you. Being asked to buy equipment, software or training first is a classic scam."),
    ("gift_cards_crypto", "high", "Gift cards or crypto as payment",
     r"\b(gift ?cards?|itunes card|steam card|google play card|bitcoin|usdt|crypto ?wallet|send (btc|eth|usdt))\b",
     "Gift cards and crypto can't be reversed, which is why scammers ask for them."),
    ("credentials", "high", "Asks for a code or password",
     r"\b(verification code|6.digit code|one.time (code|password)|otp|2fa code|your password|login details|"
     r"send (me )?(the )?code)\b",
     "Nobody legitimate needs your login codes or password. Sharing one hands over your account."),
    ("money_mule", "high", "Receive money and pass it on",
     r"\b(receive (the )?payments? (for|on behalf)|forward (the )?(money|funds|payment)|transfer (it|the funds) to|"
     r"use your (bank )?account)\b",
     "Receiving money and forwarding it can make you part of money laundering."),
    ("urgency", "low", "Pressure to act fast",
     r"\b(urgent(ly)?|immediately|right now|within (the )?(hour|30 minutes)|asap|act fast|final notice)\b",
     "Pressure to hurry is meant to stop you checking."),
    ("too_good", "medium", "Pay far above the work",
     r"\b(\$\s?\d{3,}\s?(per|an|/)\s?(hour|hr)|easy money|no experience (needed|required)|guaranteed income)\b",
     "Pay that is far above the work, for anyone, is a lure."),
    ("account_rental", "high", "Asks to use your account",
     r"\b(rent (your|an) account|use your (upwork|fiverr|freelancer) account|share your account|log ?in (as|for) you)\b",
     "Renting or sharing your marketplace account breaks its terms and gets it banned."),
)
_COMPILED = [(code, sev, label, re.compile(rx, re.I), why) for code, sev, label, rx, why in PATTERNS]

BRANDS = ("upwork", "fiverr", "freelancer", "paypal", "payoneer", "stripe", "wise", "autogig", "linkedin", "google",
          "microsoft", "apple", "coinbase", "binance", "toptal", "peopleperhour", "guru")
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly", "rebrand.ly", "cutt.ly", "shorturl.at"}
OFFICIAL = {f"{b}.com" for b in BRANDS} | {"wise.com", "freelancer.com", "autogig.com"}

INCIDENT_KINDS = {
    "account_takeover": ("Someone else got into one of my accounts", [
        "Change the password from a device you trust, and sign out of every other session.",
        "Turn on two-step verification with an authenticator app, not text messages, if you can.",
        "Check the account's email, phone and payout details for changes and undo them.",
        "Tell the platform's support team, and the clients you were working with, from the platform's own messages.",
        "If money moved, contact your bank and the payment provider today."]),
    "payment_fraud": ("A client paid with a payment that was reversed or fake", [
        "Stop work and don't send any money or goods back until the payment provider confirms the funds.",
        "Collect the messages, invoices and payment records.",
        "Report it to the platform and the payment provider; ask for a written case number.",
        "If you lost money, you can ask for emergency assistance (fraud recovery)."]),
    "phishing": ("I clicked a suspicious link or entered details", [
        "Change the password you entered, and anywhere else you used it.",
        "Turn on two-step verification.",
        "Run a malware scan on the device you used.",
        "Watch your accounts and bank statements for the next few weeks."]),
    "identity_theft": ("Someone is using my identity", [
        "Place a fraud alert or credit freeze with the credit bureaus where you live.",
        "Report it to the authority that handles identity theft where you live (in the US, IdentityTheft.gov).",
        "Change passwords on email and financial accounts first.",
        "Keep a record of every call and case number."]),
    "scam_client": ("A client scammed or tried to scam me", [
        "Stop replying and don't move to another app.",
        "Report the client to the platform with screenshots.",
        "If you shared bank or identity details, contact your bank and watch for misuse.",
        "Use the client check before you take the next unfamiliar job."]),
}


class CyberError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _level(found: list[dict]) -> str:
    sev = {f["severity"] for f in found}
    return "high" if "high" in sev or len(found) >= 3 else "medium" if "medium" in sev or found else "none"


def check_message(text: str) -> dict:
    text = (text or "")[:MAX_TEXT]
    found = [{"code": code, "severity": sev, "label": label, "why": why}
             for code, sev, label, rx, why in _COMPILED if rx.search(text)]
    links = re.findall(r"https?://[^\s<>\"')]+|\b(?:[a-z0-9-]+\.)+[a-z]{2,}/[^\s]*", text, re.I)[:10]
    link_results = [check_link(u) for u in links]
    for lr in link_results:
        if lr["risk"] != "none":
            found.append({"code": "link", "severity": lr["risk"], "label": f"Risky link: {lr['host']}",
                          "why": "; ".join(f["label"] for f in lr["findings"])})
    return {"risk": _level(found), "findings": found, "links": link_results, "stored": False, "notice": HEURISTIC}


def _distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


# Characters scam domains swap in for letters that look alike: upw0rk, paypa1, rnicrosoft.
_SWAPS = str.maketrans({"0": "o", "1": "l", "3": "e", "4": "a", "5": "s", "7": "t"})


def _mimics(word: str, brand: str) -> bool:
    """A word that only differs from a brand by lookalike characters, or by one letter for a longer brand (short words
    such as "wire" are left alone: one letter away from "wise" is too common to be a warning sign)."""
    if word == brand:
        return False
    plain = word.translate(_SWAPS).replace("rn", "m").replace("vv", "w")
    return plain == brand or (len(brand) >= 6 and len(word) >= 6 and _distance(plain, brand) == 1)


def check_link(url: str) -> dict:
    raw = (url or "").strip()[:2_000]
    parts = urlsplit(raw if "://" in raw else f"http://{raw}")
    host = (parts.hostname or "").lower().rstrip(".")
    found = []

    def add(code, sev, label):
        found.append({"code": code, "severity": sev, "label": label})

    if not host:
        return {"host": "", "risk": "medium", "findings": [{"code": "unreadable", "severity": "medium",
                                                            "label": "This doesn't look like a web address."}], "notice": HEURISTIC}
    try:
        ipaddress.ip_address(host)
        add("ip_host", "high", "Uses a raw IP address instead of a name")
    except ValueError:
        pass
    if "xn--" in host:
        add("punycode", "high", "Uses lookalike international characters (punycode)")
    if host in SHORTENERS:
        add("shortener", "medium", "A link shortener hides where it really goes")
    if parts.scheme == "http":
        add("no_https", "low", "Not encrypted (http, not https)")
    labels = host.split(".")
    registered = ".".join(labels[-2:]) if len(labels) >= 2 else host
    if len(labels) > 4:
        add("deep_subdomains", "medium", "Unusually long chain of subdomains")
    if "@" in (parts.netloc or ""):
        add("userinfo", "high", "Contains '@', which can hide the real destination")
    if registered not in OFFICIAL:
        name = labels[-2] if len(labels) >= 2 else host
        # Every word of the name and its subdomains, so "upw0rk-login.com" and "upw0rk.evil.net" are read as "upw0rk".
        words = {w for w in re.split(r"[-.]", ".".join(labels[:-1])) if w}
        for brand in BRANDS:
            if brand in host and registered != f"{brand}.com":
                add("brand_in_host", "high", f"Mentions {brand} but isn't {brand}'s own site")
                break
            if (name != brand and len(name) >= 4 and _distance(name, brand) == 1) or any(_mimics(w, brand) for w in words):
                add("lookalike", "high", f"Looks like {brand}.com but isn't")
                break
    return {"host": host, "registeredDomain": registered, "risk": _level(found), "findings": found, "notice": HEURISTIC}


FREE_MAIL = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "proton.me", "protonmail.com", "aol.com",
             "mail.com", "gmx.com", "yandex.com"}


def check_client(*, email: str = "", company: str = "", website: str = "", message: str = "",
                 pays_outside_platform: bool = False, paid_test_task: bool = False) -> dict:
    found = []
    domain = email.rsplit("@", 1)[-1].lower() if "@" in email else ""
    if company and domain in FREE_MAIL:
        found.append({"code": "free_mail_company", "severity": "medium",
                      "label": f"Says they are {company[:60]} but writes from a free {domain} address"})
    if website:
        site = check_link(website)
        if site["risk"] != "none":
            found.append({"code": "website", "severity": site["risk"], "label": "Their website has warning signs: " +
                          "; ".join(f["label"] for f in site["findings"])})
        elif domain and domain not in FREE_MAIL and site["registeredDomain"] != ".".join(domain.split(".")[-2:]):
            found.append({"code": "domain_mismatch", "severity": "low", "label": "Email domain and website don't match"})
    if pays_outside_platform:
        found.append({"code": "outside_payment", "severity": "high", "label": "Wants to pay outside the platform"})
    if paid_test_task:
        found.append({"code": "pay_to_test", "severity": "high", "label": "Asks you to pay for a test or onboarding"})
    if message:
        found.extend(check_message(message)["findings"])
    return {"risk": _level(found), "findings": found, "notice": HEURISTIC, "stored": False}


# --------------------------------------------------------------------------------------------------------- incidents
async def report_incident(user: dict, kind: str, description: str, lost_cents: int = 0) -> dict:
    spec = INCIDENT_KINDS.get(kind)
    if spec is None:
        raise CyberError("Choose what happened.", 422)
    if not 0 <= lost_cents <= 10_000_000_00:
        raise CyberError("Enter the amount lost, or 0.", 422)
    steps = [{"n": i + 1, "text": t, "done": False} for i, t in enumerate(spec[1])]
    row = await store.cyber_incidents.insert({
        "user_id": user["id"], "kind": kind, "kind_label": spec[0],
        "description": fieldcrypt.seal_text(" ".join((description or "").split())[:1000]),
        "lost_cents": lost_cents, "status": "open", "steps": steps,
        "assistance_suggested": lost_cents > 0 and kind in ("payment_fraud", "account_takeover", "phishing", "scam_client")})
    await audit.record(user, "cyber.incident_reported", "cyber_incident", row["id"], user_id=user["id"], detail={"kind": kind})
    return fieldcrypt.open_fields(row, "description")


async def update_incident(user: dict, incident_id: str, *, step: int | None = None, done: bool = True,
                          resolve: bool = False) -> dict:
    row = await store.cyber_incidents.get(incident_id)
    if not row or row["user_id"] != user["id"]:
        raise CyberError("Incident not found.", 404)
    fields: dict = {}
    if step is not None:
        if not 1 <= step <= len(row["steps"]):
            raise CyberError("No such step.", 422)
        fields["steps"] = [dict(s, done=done) if s["n"] == step else s for s in row["steps"]]
    if resolve:
        fields["status"] = "resolved"
        fields["resolved_at"] = records.now()
    out = await store.cyber_incidents.update(incident_id, fields, expect_version=row["version"]) if fields else row
    if out is None:
        raise CyberError("This incident changed meanwhile. Reload it.", 409)
    return fieldcrypt.open_fields(out, "description")


async def incidents(user_id: str) -> list[dict]:
    return fieldcrypt.open_rows(await store.cyber_incidents.find({"user_id": user_id}, limit=100), "description")


# -------------------------------------------------------------------------------------------------- identity monitoring
async def monitoring_status(user_id: str) -> dict:
    row = await store.monitoring.find_one({"user_id": user_id, "live": True})
    return {"enrolled": row is not None, "partner": (row or {}).get("partner"), "since": (row or {}).get("created_at"),
            "available": await entitlements.has(user_id, "identity_monitoring")}


async def enroll_monitoring(user: dict, idem: str) -> dict:
    if not await entitlements.has(user["id"], "identity_monitoring"):
        raise CyberError("Identity monitoring comes with Plus and Pro. The free safety tools stay available on every plan.", 402)
    existing = await store.monitoring.find_one({"user_id": user["id"], "live": True})
    if existing:
        return existing
    await consents.require(user["id"], DISCLOSURE, f"data_sharing:{IDENTITY_PARTNER}")
    partner, adapter = await registry.for_capability(IDENTITY_PARTNER, "identity")
    try:
        result = await registry.call(partner, "enroll", lambda: adapter.enroll({"user_id": user["id"]}, idem),
                                     idem=f"{user['id']}:{idem}", user_id=user["id"])
    except (PartnerRefused, PartnerUnavailable) as exc:
        raise CyberError(f"The protection partner couldn't start monitoring: {exc}", 503)
    try:
        row = await store.monitoring.insert({"user_id": user["id"], "partner": partner["slug"], "reference": result["reference"],
                                             "live": True, "status": result.get("status", "monitoring"), "settlement": "simulated"})
    except records.Conflict:
        return await store.monitoring.find_one({"user_id": user["id"], "live": True})
    await audit.record(user, "cyber.monitoring_enrolled", "identity_monitoring", row["id"], user_id=user["id"])
    return row


async def stop_monitoring(user: dict) -> dict | None:
    row = await store.monitoring.find_one({"user_id": user["id"], "live": True})
    if row is None:
        return None
    out = await store.monitoring.update(row["id"], {"live": False, "status": "stopped", "stopped_at": records.now()},
                                        expect_version=row["version"])
    await audit.record(user, "cyber.monitoring_stopped", "identity_monitoring", row["id"], user_id=user["id"])
    return out


async def partner_alert(row: dict, *, severity: str, summary: str, event_key: str) -> dict | None:
    """A signed identity.alert from the monitoring partner, for one of its own enrollments. One alert per event."""
    severity = severity if severity in ("low", "medium", "high") else "medium"
    try:
        alert = await store.alerts.insert({"user_id": row["user_id"], "dedupe": f"identity:{event_key}", "kind": "identity",
                                           "severity": severity, "title": "Identity monitoring alert",
                                           "body": summary or "Your monitoring partner reported activity to check.",
                                           "read": False, "source": row["partner"]})
    except records.Conflict:
        return None
    await repo.notify(row["user_id"], "Identity monitoring alert", (summary or "Activity to check.") + " (Simulated.)",
                      "warning" if severity != "low" else "info")
    if severity == "high":
        await risk.raise_flag("identity.alert", user_id=row["user_id"], subject_type="identity_monitoring",
                              subject_id=row["id"], detail={"summary": summary[:120]}, dedupe=f"identity.alert:{event_key}")
    await audit.record(SYSTEM, "cyber.identity_alert", "protection_alert", alert["id"], user_id=row["user_id"],
                       detail={"severity": severity})
    return alert
