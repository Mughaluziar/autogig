"""Agent Fleet workflow: which agent hands its results to which, as a validated, versioned document kept in the
user's fleet state. Handoffs only ever start agents that create approvals; nothing here sends anything."""
import math
import re
from copy import deepcopy

from fastapi import HTTPException

from . import model

# (from kind, to kind): the data handoffs that exist today. Add pairs here to allow more.
COMPATIBLE = {("scout", "writer")}
PSEUDO_NODES = ("sources", "approvals", "inbox")
MAX_EDGES, MAX_LAYOUT, MAX_COORD, MAX_VERSIONS, MAX_CHAIN_RUNS = 40, 60, 100000, 10, 4
_ID = re.compile(r"^[A-Za-z0-9_-]{1,60}$")
TEMPLATES = [
    {"id": "scan-and-draft", "name": "Scan and draft", "description": "Scout hands matches to Writer, which drafts proposals for your approval."},
    {"id": "scan-only", "name": "Scan only", "description": "Scout finds matches; nothing is handed on."},
    {"id": "inbox-only", "name": "Inbox only", "description": "Scout and Writer paused; Closer keeps drafting replies."},
]


def default_workflow() -> dict:
    return {"version": 1, "layout": {}, "edges": [{"id": "scout-writer", "from": "scout", "to": "writer"}], "versions": []}


def current(state: dict) -> dict:
    wf = state.get("workflow")
    if not isinstance(wf, dict) or "edges" not in wf:
        return default_workflow()
    return {"version": int(wf.get("version") or 1), "layout": wf.get("layout") or {}, "edges": wf.get("edges") or [],
            "versions": wf.get("versions") or []}


def out(state: dict) -> dict:
    wf = current(state)
    return {"version": wf["version"], "layout": wf["layout"], "edges": wf["edges"],
            "versions": [{k: v[k] for k in ("version", "savedAt", "note", "edges")} for v in wf["versions"]]}


def _bad(msg: str):
    raise HTTPException(422, msg)


def validate(state: dict, layout, edges) -> tuple[dict, list]:
    kinds = {a["id"]: a["kind"] for a in state["agents"]}
    if not isinstance(edges, list) or not isinstance(layout, dict):
        _bad("Workflow needs a layout object and an edges list.")
    if len(edges) > MAX_EDGES:
        _bad(f"A workflow can have at most {MAX_EDGES} handoffs.")
    if len(layout) > MAX_LAYOUT:
        _bad(f"A workflow layout can have at most {MAX_LAYOUT} nodes.")
    clean_layout = {}
    for key, pos in layout.items():
        if not isinstance(key, str) or not _ID.match(key):
            _bad("Layout node ids may only use letters, numbers, - and _ (max 60).")
        x, y = (pos.get("x"), pos.get("y")) if isinstance(pos, dict) else (None, None)
        ok = all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and abs(v) <= MAX_COORD
                 for v in (x, y))
        if not ok:
            _bad(f"Layout position for '{key}' must be finite numbers within +-{MAX_COORD}.")
        clean_layout[key] = {"x": x, "y": y}
    clean, seen, adj = [], set(), {}
    for i, e in enumerate(edges):
        if not isinstance(e, dict):
            _bad("Each handoff must be an object with from and to.")
        a, b = e.get("from"), e.get("to")
        eid = e.get("id") or f"{a}-{b}"
        for v in (a, b, eid):
            if not isinstance(v, str) or not _ID.match(v):
                _bad("Handoff ids must use letters, numbers, - and _ (max 60).")
        if a not in kinds or b not in kinds:
            _bad(f"Handoff {a} to {b} points at an agent that doesn't exist.")
        if a == b:
            _bad("An agent can't hand off to itself.")
        if (a, b) in seen:
            _bad(f"Duplicate handoff {a} to {b}.")
        if (kinds[a], kinds[b]) not in COMPATIBLE:
            _bad(f"A {kinds[a]} can't hand work to a {kinds[b]}.")
        seen.add((a, b))
        adj.setdefault(a, []).append(b)
        clean.append({"id": eid, "from": a, "to": b})
    if len({e["id"] for e in clean}) != len(clean):
        _bad("Handoff ids must be unique.")
    state_, done = {}, set()

    def cyclic(n) -> bool:
        if n in done:
            return False
        if state_.get(n) == 1:
            return True
        state_[n] = 1
        if any(cyclic(m) for m in adj.get(n, [])):
            return True
        state_[n] = 2
        done.add(n)
        return False

    if any(cyclic(n) for n in list(adj)):
        _bad("Handoffs can't form a loop.")
    return clean_layout, clean


def _snapshot(wf: dict, note: str, at: str) -> dict:
    return {"version": wf["version"], "savedAt": at, "note": note[:120], "edges": len(wf["edges"]),
            "layout": deepcopy(wf["layout"]), "edgeList": deepcopy(wf["edges"])}


def _commit(state: dict, layout: dict, edges: list, note: str) -> dict:
    wf = current(state)
    versions = (wf["versions"] + [_snapshot(wf, note, model.iso())])[-MAX_VERSIONS:]
    return {"version": wf["version"] + 1, "layout": layout, "edges": edges, "versions": versions}


def save(state: dict, expect: int, layout, edges, note: str = "") -> dict:
    if expect != current(state)["version"]:
        raise HTTPException(409, "The workflow changed elsewhere. Reload and try again.")
    lay, ed = validate(state, layout, edges)
    return {"workflow": _commit(state, lay, ed, note or "Saved")}


def restore(state: dict, version: int) -> dict:
    snap = next((v for v in current(state)["versions"] if v["version"] == version), None)
    if snap is None:
        raise HTTPException(404, "That workflow version isn't available.")
    lay, ed = validate(state, snap["layout"], snap["edgeList"])   # agents may have changed since
    return {"workflow": _commit(state, lay, ed, f"Restored version {version}")}


def apply_template(state: dict, template_id: str) -> dict:
    if template_id not in {t["id"] for t in TEMPLATES}:
        raise HTTPException(404, "Unknown workflow template.")
    ids = {a["id"] for a in state["agents"]}
    edges = ([{"id": "scout-writer", "from": "scout", "to": "writer"}]
             if template_id == "scan-and-draft" and {"scout", "writer"} <= ids else [])
    agents = state["agents"]
    if template_id == "scan-and-draft":
        agents = [{**a, "schedule": "chain"} if a["id"] == "writer" else a for a in agents]
    elif template_id == "inbox-only":
        agents = [{**a, "state": "paused"} if a["id"] in ("scout", "writer") and a["state"] == "running" else a
                  for a in agents]
    lay, ed = validate(state, current(state)["layout"], edges)
    return {"agents": agents, "workflow": _commit(state, lay, ed, f"Template: {template_id}")}


def prune(state: dict, removed: str) -> dict | None:
    """Drop edges/layout of a deleted agent (no version bump)."""
    wf = current(state)
    if not any(removed in (e["from"], e["to"]) for e in wf["edges"]) and removed not in wf["layout"]:
        return None
    return {**wf, "edges": [e for e in wf["edges"] if removed not in (e["from"], e["to"])],
            "layout": {k: v for k, v in wf["layout"].items() if k != removed}}


def targets(state: dict, agent_id: str) -> list[str]:
    return [e["to"] for e in current(state)["edges"] if e["from"] == agent_id]
