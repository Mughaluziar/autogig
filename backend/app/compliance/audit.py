"""Compliance audit log: append-only and hash-chained.

Every decision and state change in the verification, approval, protection, advance and provider modules is recorded
here: who did it (a person, or the system), what, to which record and whose case it was. Each entry carries the
SHA-256 of its own canonical content plus the previous entry's hash, so editing, deleting or reordering any stored
entry breaks the chain from that point on, and `verify_chain()` reports where.

Writers serialise the same way as the capital ledger: an entry is inserted with _id = last seq + 1, the unique _id
lets exactly one writer claim each seq, and a loser re-reads the head and tries again. There is no update or delete
path in this module. `at` is stored as a fixed-width UTC string (microseconds), not a datetime, because MongoDB
truncates datetimes to milliseconds and the hash must survive a round trip.

Details are redacted defensively: keys that look like identifiers or secrets are replaced, strings are truncated.
Callers should still pass only what a reviewer needs (statuses, amounts, reasons), never raw personal data.
"""
import csv
import hashlib
import io
import json
import re
from copy import deepcopy
from datetime import datetime, timezone

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError

from .. import db

COLL = "compliance_audit"
GENESIS = "0" * 64
_MAX_RETRIES = 20
_mem: list[dict] = []

_SENSITIVE = re.compile(r"(ssn|tax_?id|account_?number|routing|id_?number|document_?number|dob|date_?of_?birth|"
                        r"password|secret|token|api_?key|micro_?deposits)", re.I)
_MAX_STR = 300
_MAX_DEPTH = 4
_MAX_ITEMS = 40


def reset_memory() -> None:
    _mem.clear()


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def redact(value, depth: int = 0):
    if depth > _MAX_DEPTH:
        return "…"
    if isinstance(value, dict):
        out = {}
        for i, (k, v) in enumerate(value.items()):
            if i >= _MAX_ITEMS:
                out["…"] = f"{len(value) - _MAX_ITEMS} more"
                break
            out[str(k)[:60]] = "[redacted]" if _SENSITIVE.search(str(k)) else redact(v, depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        items = [redact(v, depth + 1) for v in list(value)[:_MAX_ITEMS]]
        return items + ([f"… {len(value) - _MAX_ITEMS} more"] if len(value) > _MAX_ITEMS else [])
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, str):
        return value[:_MAX_STR]
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return round(value, 6)
    return str(value)[:_MAX_STR]


def _canonical(entry: dict) -> bytes:
    body = {k: entry[k] for k in ("seq", "at", "actor", "action", "subject", "detail", "prev_hash")}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def entry_hash(entry: dict) -> str:
    return hashlib.sha256(_canonical(entry)).hexdigest()


async def ensure_indexes() -> None:
    if not db.enabled():
        return
    coll = db._get_db()[COLL]
    await coll.create_index([("subject.user_id", ASCENDING), ("_id", DESCENDING)])
    await coll.create_index([("subject.type", ASCENDING), ("subject.id", ASCENDING), ("_id", DESCENDING)])
    await coll.create_index([("action", ASCENDING), ("_id", DESCENDING)])
    await coll.create_index([("actor.id", ASCENDING), ("_id", DESCENDING)])


async def _last() -> dict | None:
    if not db.enabled():
        return _mem[-1] if _mem else None
    return await db._get_db()[COLL].find_one(sort=[("_id", DESCENDING)])


def _public(doc: dict | None) -> dict | None:
    if doc is None:
        return None
    return {k: v for k, v in deepcopy(doc).items() if k != "_id"}


async def record(actor: dict, action: str, subject_type: str, subject_id: str, *, user_id: str | None = None,
                 detail: dict | None = None) -> dict:
    """Append one entry. `actor` is {id, email, kind} (permissions.actor_of / permissions.SYSTEM); `user_id` is whose
    case the subject is, so a person's whole history can be pulled up."""
    actor_out = {"id": str(actor.get("id") or "system")[:64], "email": str(actor.get("email") or "")[:200],
                 "kind": actor.get("kind") if actor.get("kind") in ("user", "staff", "system") else "user"}
    subject = {"type": subject_type[:40], "id": str(subject_id)[:80], "user_id": user_id}
    safe_detail = redact(detail or {})
    for _ in range(_MAX_RETRIES):
        last = await _last()
        seq = (last["seq"] if last else 0) + 1
        entry = {"seq": seq, "at": _stamp(), "actor": actor_out, "action": action[:60], "subject": subject,
                 "detail": safe_detail, "prev_hash": last["hash"] if last else GENESIS}
        entry["hash"] = entry_hash(entry)
        if not db.enabled():
            # No await between reading the last entry and appending: atomic in memory mode.
            if (_mem[-1]["seq"] if _mem else 0) != seq - 1:
                continue
            _mem.append(deepcopy(entry))
            return deepcopy(entry)
        try:
            await db._get_db()[COLL].insert_one({"_id": seq, **entry})
        except DuplicateKeyError:
            continue
        return entry
    raise RuntimeError("The audit log is busy; try again.")


async def _iterate(from_seq: int = 1):
    if not db.enabled():
        for entry in list(_mem):
            if entry["seq"] >= from_seq:
                yield deepcopy(entry)
        return
    async for doc in db._get_db()[COLL].find({"_id": {"$gte": from_seq}}).sort("_id", ASCENDING):
        yield _public(doc)


async def verify_chain() -> dict:
    """Recompute every hash and link. ok=False names the first entry that doesn't check out."""
    expected_seq, prev, checked = 1, GENESIS, 0
    async for entry in _iterate():
        problem = None
        if entry.get("seq") != expected_seq:
            problem = f"expected entry #{expected_seq}, found #{entry.get('seq')} (an entry is missing or out of order)"
        elif entry.get("prev_hash") != prev:
            problem = "its link to the previous entry doesn't match (an earlier entry was changed or removed)"
        elif entry_hash(entry) != entry.get("hash"):
            problem = "its content doesn't match its hash (the entry was edited)"
        if problem:
            return {"ok": False, "checked": checked, "lastSeq": expected_seq - 1, "firstBadSeq": entry.get("seq"),
                    "problem": f"Entry #{entry.get('seq')}: {problem}."}
        prev, expected_seq, checked = entry["hash"], expected_seq + 1, checked + 1
    return {"ok": True, "checked": checked, "lastSeq": expected_seq - 1, "firstBadSeq": None,
            "problem": None, "headHash": prev}


def _mongo_query(filters: dict) -> dict:
    query: dict = {}
    if filters.get("action"):
        query["action"] = {"$regex": "^" + re.escape(filters["action"])}
    if filters.get("subject_type"):
        query["subject.type"] = filters["subject_type"]
    if filters.get("subject_id"):
        query["subject.id"] = filters["subject_id"]
    if filters.get("user_id"):
        query["subject.user_id"] = filters["user_id"]
    if filters.get("actor_id"):
        query["actor.id"] = filters["actor_id"]
    if filters.get("since"):
        query.setdefault("at", {})["$gte"] = filters["since"]
    if filters.get("until"):
        query.setdefault("at", {})["$lt"] = filters["until"]
    if filters.get("before"):
        query["_id"] = {"$lt": int(filters["before"])}
    return query


def _mem_match(entry: dict, filters: dict) -> bool:
    if filters.get("action") and not entry["action"].startswith(filters["action"]):
        return False
    subject = entry.get("subject") or {}
    for key, field in (("subject_type", "type"), ("subject_id", "id"), ("user_id", "user_id")):
        if filters.get(key) and subject.get(field) != filters[key]:
            return False
    if filters.get("actor_id") and entry["actor"]["id"] != filters["actor_id"]:
        return False
    if filters.get("since") and entry["at"] < filters["since"]:
        return False
    if filters.get("until") and entry["at"] >= filters["until"]:
        return False
    if filters.get("before") and entry["seq"] >= int(filters["before"]):
        return False
    return True


async def query(*, limit: int = 100, **filters) -> list[dict]:
    """Newest first. Filters: action (prefix), subject_type, subject_id, user_id, actor_id, since/until (ISO
    strings), before (seq, for paging)."""
    filters = {k: v for k, v in filters.items() if v not in (None, "")}
    if not db.enabled():
        rows = [e for e in reversed(_mem) if _mem_match(e, filters)]
        return [deepcopy(e) for e in rows[:limit]]
    cursor = db._get_db()[COLL].find(_mongo_query(filters)).sort("_id", DESCENDING).limit(limit)
    return [_public(d) async for d in cursor]


async def count_since(since: str) -> int:
    if not db.enabled():
        return sum(1 for e in _mem if e["at"] >= since)
    return await db._get_db()[COLL].count_documents({"at": {"$gte": since}})


CSV_HEADER = ("seq", "at", "actor_kind", "actor_email", "action", "subject_type", "subject_id", "user_id", "detail",
              "hash", "prev_hash")
MAX_EXPORT = 50_000


async def export_csv(**filters) -> str:
    from ..capital.treasury import csv_cell  # neutralises spreadsheet formulas

    rows = await query(limit=MAX_EXPORT, **filters)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_HEADER)
    for e in reversed(rows):
        subject = e.get("subject") or {}
        writer.writerow([csv_cell(v) for v in (
            e["seq"], e["at"], e["actor"]["kind"], e["actor"]["email"], e["action"], subject.get("type"),
            subject.get("id"), subject.get("user_id") or "", json.dumps(e.get("detail") or {}, sort_keys=True),
            e["hash"], e["prev_hash"])])
    return out.getvalue()
