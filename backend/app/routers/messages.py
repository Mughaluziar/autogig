"""Everything the Messages tab and the floating popup need to list, in one call.

GET /api/messages/summary?limit=6&source=all -> {available, unread: {total, direct, marketplace}, conversations: [...]}

Two kinds of conversation, newest activity first:
  direct       freelancer <-> agency threads (pool_messages.py). Open, send and mark read through /pool/threads/{id}/...
  marketplace  agencies only: notification emails forwarded from Upwork, Fiverr... (inbox.py), grouped as in
               GET /conversations with the same ids. AutoGig can't send these: replies happen on the marketplace.

Safe to poll from every page: a fixed number of queries however many conversations there are, and no message bodies.
Reading it marks nothing as read. Roles without messaging (investors) get available=false rather than an error, so a
popup mounted for everyone can simply hide itself.
"""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query

from .. import repo
from ..auth import current_user
from ..pool import store
from . import inbox, pool_messages

router = APIRouter(tags=["messages"])


def _iso(*candidates: str | None) -> str:
    """The first readable timestamp, in one sortable format. Mail providers send either ISO 8601 or an email Date
    header ("Tue, 15 Dec 2026 ...")."""
    for value in candidates:
        for parse in (lambda v: datetime.fromisoformat(v.replace("Z", "+00:00")), parsedate_to_datetime):
            try:
                when = parse((value or "").strip())
                when = when.astimezone(timezone.utc) if when.tzinfo else when.replace(tzinfo=timezone.utc)
            except (ValueError, TypeError, IndexError, OverflowError):
                continue
            return when.strftime("%Y-%m-%dT%H:%M:%S.") + f"{when.microsecond // 1000:03d}Z"
    return ""


async def _direct(me: dict) -> list[dict]:
    threads = await store.find("threads", {f"{me['side']}_id": me["id"]})
    unread = await pool_messages.unread_by_thread(threads, me)
    rows = []
    for thread in threads:
        out = pool_messages.thread_out(thread, me, unread.get(thread["id"], 0))
        rows.append({
            "source": "direct", "id": out["id"], "title": out["title"], "counterpart": out["counterpart"],
            "channel": None, "lastPreview": out["lastPreview"], "lastFromMe": out["lastFromMe"],
            "lastActivityAt": _iso(thread.get("activity_at"), thread.get("created_at")),
            "unread": out["unread"], "deepLink": None,
        })
    return rows


async def _marketplace(user_id: str) -> list[dict]:
    grouped: dict[str, list[tuple[str, dict]]] = {}
    for message in await repo.message_heads(user_id):
        at = _iso(message.get("received_at"), message.get("created_at"))
        grouped.setdefault(inbox.conversation_id(message), []).append((at, message))
    rows = []
    for key, items in grouped.items():
        at, latest = max(items, key=lambda item: item[0])
        rows.append({
            "source": "marketplace", "id": key, "title": latest.get("subject") or "",
            "counterpart": {"name": latest.get("sender") or "Marketplace contact", "role": "marketplace"},
            "channel": latest.get("platform") or "Email", "lastPreview": (latest.get("preview") or "")[:pool_messages.PREVIEW],
            "lastFromMe": False, "lastActivityAt": at, "unread": sum(bool(m.get("unread")) for _, m in items),
            "deepLink": latest.get("deep_link") or None,
        })
    return rows


@router.get("/messages/summary")
async def summary(limit: int = Query(default=6, ge=1, le=100),
                  source: Literal["all", "direct", "marketplace"] = "all", user: dict = Depends(current_user)):
    """`source` filters the list only; the unread counts always cover everything, for the badge."""
    side = pool_messages.SIDES.get(user["role"])
    direct = await _direct({**user, "side": side}) if side else []
    marketplace = await _marketplace(user["id"]) if user["role"] == "admin" else []
    unread = {"direct": sum(r["unread"] for r in direct), "marketplace": sum(r["unread"] for r in marketplace)}
    rows = {"all": direct + marketplace, "direct": direct, "marketplace": marketplace}[source]
    rows.sort(key=lambda r: r["lastActivityAt"], reverse=True)
    return {"available": side is not None, "unread": {"total": sum(unread.values()), **unread},
            "conversations": rows[:limit]}
