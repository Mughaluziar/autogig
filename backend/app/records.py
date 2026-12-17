"""Versioned record collections for the compliance, verification and provider modules.

MongoDB, with the same in-memory fallback and conventions as capital/store.py: string ids, `created_at`, timezone-aware
datetimes, and every update a compare-and-set on `version`. What's new here is that unique constraints are declared
once, on the collection, and enforced the same way by both backends, so a rule like "one in-flight check per type"
can't hold in production yet quietly fail in memory mode (or the reverse).

    checks = records.collection("verification_checks",
                                uniques=[Unique(("user_id", "slot"), "one_inflight_check", "A check is already running.",
                                                partial={"inflight": True})],
                                indexes=[[("user_id", 1), ("created_at", -1)]])

Queries support equality (a scalar also matches inside an array field, as in MongoDB), `$in`, `$nin`, `$ne`, `$lt`,
`$lte`, `$gt`, `$gte` and `$exists`, on dotted paths. Nothing else, so both backends answer identically.
"""
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4

from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

from . import db


class Conflict(Exception):
    """A declared unique constraint, or a lost compare-and-set race."""


@dataclass(frozen=True)
class Unique:
    fields: tuple[str, ...]
    name: str
    message: str
    # Equality-only partial filter, e.g. {"live": True}. Only documents matching it take part in the constraint.
    # A value of {"$type": "string"} keeps documents whose field is missing or null out of it.
    partial: dict | None = None


def now() -> datetime:
    return datetime.now(timezone.utc)


def aware(value):
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _aware_deep(value):
    if isinstance(value, dict):
        return {k: _aware_deep(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_aware_deep(v) for v in value]
    return aware(value)


def _clean(doc: dict | None) -> dict | None:
    if doc is None:
        return None
    return deepcopy({k: _aware_deep(v) for k, v in doc.items() if k != "_id"})


_MISSING = object()


def _get(row: dict, path: str):
    value = row
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            return _MISSING
        value = value[part]
    return value


def _cmp(value, bound) -> int | None:
    if value is _MISSING or value is None:
        return None
    value, bound = aware(value), aware(bound)
    try:
        return (value > bound) - (value < bound)
    except TypeError:
        return None


def _eq(value, cond) -> bool:
    if isinstance(value, list) and not isinstance(cond, list):
        return cond in value
    if value is _MISSING:
        return cond is None
    return aware(value) == aware(cond)


def matches(row: dict, query: dict) -> bool:
    for key, cond in query.items():
        value = _get(row, key)
        if isinstance(cond, dict) and cond and all(k.startswith("$") for k in cond):
            for op, arg in cond.items():
                if op == "$in" and not any(_eq(value, a) for a in arg):
                    return False
                if op == "$nin" and any(_eq(value, a) for a in arg):
                    return False
                if op == "$ne" and _eq(value, arg):
                    return False
                if op == "$exists" and (value is not _MISSING) != bool(arg):
                    return False
                if op in ("$lt", "$lte", "$gt", "$gte"):
                    c = _cmp(value, arg)
                    if c is None or not {"$lt": c < 0, "$lte": c <= 0, "$gt": c > 0, "$gte": c >= 0}[op]:
                        return False
                if op == "$type" and arg == "string" and not isinstance(value, str):
                    return False
                if op == "$type" and arg == "int" and (not isinstance(value, int) or isinstance(value, bool)):
                    return False
        elif not _eq(value, cond):
            return False
    return True


def _in_partial(doc: dict, partial: dict | None) -> bool:
    if not partial:
        return True
    return matches(doc, partial)


@dataclass
class Collection:
    name: str
    uniques: tuple[Unique, ...] = ()
    indexes: tuple = ()
    _mem: list[dict] = field(default_factory=list)

    # ------------------------------------------------------------------ memory-mode constraint check
    def _violates(self, doc: dict, *, ignore_id: str | None = None) -> Unique | None:
        for u in self.uniques:
            if not _in_partial(doc, u.partial):
                continue
            key = tuple(_get(doc, f) for f in u.fields)
            for other in self._mem:
                if other["id"] == ignore_id or not _in_partial(other, u.partial):
                    continue
                if tuple(_get(other, f) for f in u.fields) == key:
                    return u
        return None

    async def ensure_indexes(self) -> None:
        if not db.enabled():
            return
        coll = db._get_db()[self.name]
        for u in self.uniques:
            kwargs = {"unique": True, "name": u.name}
            if u.partial:
                kwargs["partialFilterExpression"] = u.partial
            await coll.create_index([(f, ASCENDING) for f in u.fields], **kwargs)
        for keys in self.indexes:
            await coll.create_index(list(keys))

    async def insert(self, fields: dict, *, record_id: str | None = None) -> dict:
        reserved = {"id", "version", "created_at", "updated_at", "_id"} & set(fields)
        if reserved:
            raise ValueError(f"{', '.join(sorted(reserved))} are set by the store; rename the field.")
        stamp = now()
        doc = {"id": record_id or uuid4().hex, **fields, "version": 1, "created_at": stamp, "updated_at": stamp}
        doc["_id"] = doc["id"]
        if not db.enabled():
            if any(r["id"] == doc["id"] for r in self._mem):
                raise Conflict("This record already exists.")
            hit = self._violates(doc)
            if hit:
                raise Conflict(hit.message)
            self._mem.insert(0, deepcopy(doc))
            return _clean(doc)
        try:
            await db._get_db()[self.name].insert_one(doc)
        except DuplicateKeyError as exc:
            raise Conflict(self._message_for(exc)) from exc
        return _clean(doc)

    def _message_for(self, exc: DuplicateKeyError) -> str:
        text = str(exc)
        return next((u.message for u in self.uniques if u.name in text), "A matching record already exists.")

    async def get(self, record_id: str, *, user_id: str | None = None) -> dict | None:
        """By id; scoped to `user_id` unless None (staff and scheduler reads)."""
        if not isinstance(record_id, str) or not record_id:
            return None
        if not db.enabled():
            return _clean(next((r for r in self._mem if r["id"] == record_id
                                and (user_id is None or r.get("user_id") == user_id)), None))
        query = {"_id": record_id}
        if user_id is not None:
            query["user_id"] = user_id
        return _clean(await db._get_db()[self.name].find_one(query))

    async def find(self, query: dict | None = None, *, limit: int = 500, sort: str = "created_at",
                   descending: bool = True, skip: int = 0) -> list[dict]:
        query = query or {}
        if not db.enabled():
            rows = [r for r in self._mem if matches(r, query)]
            rows.sort(key=lambda r: _sortable(_get(r, sort)), reverse=descending)
            return [_clean(r) for r in rows[skip:skip + limit]]
        cursor = (db._get_db()[self.name].find(query).sort(sort, DESCENDING if descending else ASCENDING)
                  .skip(skip).limit(limit))
        return [_clean(d) async for d in cursor]

    async def find_one(self, query: dict) -> dict | None:
        rows = await self.find(query, limit=1)
        return rows[0] if rows else None

    async def count(self, query: dict | None = None) -> int:
        query = query or {}
        if not db.enabled():
            return sum(1 for r in self._mem if matches(r, query))
        return await db._get_db()[self.name].count_documents(query)

    async def update(self, record_id: str, fields: dict, *, expect_version: int) -> dict | None:
        """Compare-and-set: None when the record is gone or its version moved on."""
        fields = {**fields, "updated_at": now()}
        if not db.enabled():
            for r in self._mem:
                if r["id"] != record_id:
                    continue
                if r.get("version") != expect_version:
                    return None
                candidate = {**deepcopy(r), **deepcopy(fields)}
                hit = self._violates(candidate, ignore_id=record_id)
                if hit:
                    raise Conflict(hit.message)
                r.update(deepcopy(fields))
                r["version"] = expect_version + 1
                return _clean(r)
            return None
        try:
            doc = await db._get_db()[self.name].find_one_and_update(
                {"_id": record_id, "version": expect_version},
                {"$set": fields, "$inc": {"version": 1}}, return_document=ReturnDocument.AFTER)
        except DuplicateKeyError as exc:
            raise Conflict(self._message_for(exc)) from exc
        return _clean(doc)

    async def delete(self, record_id: str, *, user_id: str | None = None) -> bool:
        """By id; scoped to `user_id` unless None. True when a record was removed."""
        if not isinstance(record_id, str) or not record_id:
            return False
        if not db.enabled():
            for r in self._mem:
                if r["id"] == record_id and (user_id is None or r.get("user_id") == user_id):
                    self._mem.remove(r)
                    return True
            return False
        query = {"_id": record_id}
        if user_id is not None:
            query["user_id"] = user_id
        return (await db._get_db()[self.name].delete_one(query)).deleted_count == 1

    def reset_memory(self) -> None:
        self._mem.clear()


def _sortable(value):
    if value is _MISSING or value is None:
        return (0, "")
    value = aware(value)
    if isinstance(value, datetime):
        return (1, value.timestamp())
    if isinstance(value, (int, float)):
        return (1, float(value))
    return (2, str(value))


_REGISTRY: dict[str, Collection] = {}


def collection(name: str, *, uniques=(), indexes=()) -> Collection:
    """Declare (once) and return a collection. Declaring the same name twice returns the first declaration."""
    if name not in _REGISTRY:
        _REGISTRY[name] = Collection(name, tuple(uniques), tuple(indexes))
    return _REGISTRY[name]


def reset_memory() -> None:
    for coll in _REGISTRY.values():
        coll.reset_memory()


async def ensure_indexes() -> None:
    for coll in _REGISTRY.values():
        await coll.ensure_indexes()
