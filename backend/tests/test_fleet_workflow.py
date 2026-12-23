"""Agent Fleet workflow: editable, validated, versioned handoffs that drive chaining."""
import pytest

from conftest import bearer, run, signup
from app import db
from app.fleet import model, service, store, workflow
from test_fleet_server import feed, inline, ready, start, fleet, alice, uid  # noqa: F401


def wf(client, who):
    res = client.get("/api/fleet/workflow", headers=who)
    assert res.status_code == 200, res.text
    return res.json()


def put(client, who, edges, layout=None, **kw):
    cur = wf(client, who)["version"]
    return client.put("/api/fleet/workflow", headers=who,
                      json={"expectVersion": kw.pop("expect", cur), "layout": layout or {}, "edges": edges, **kw})


E = {"id": "e1", "from": "scout", "to": "writer"}


def test_default_workflow_and_in_fleet_response(client, alice):
    w = wf(client, alice)
    assert w["version"] == 1 and w["edges"] == [{"id": "scout-writer", "from": "scout", "to": "writer"}]
    assert {t["id"] for t in w["templates"]} == {"scan-and-draft", "scan-only", "inbox-only"}
    assert fleet(client, alice)["fleet"]["workflow"]["edges"] == w["edges"]


def test_old_state_without_workflow_loads(client, alice):
    fleet(client, alice)
    state = run(client, store.load, uid(client))
    state.pop("workflow", None)
    assert workflow.out(state)["edges"][0]["to"] == "writer"


def test_save_restore_versions_and_conflict(client, alice):
    r = put(client, alice, [], layout={"scout": {"x": 1.5, "y": -2}}, note="empty")
    assert r.status_code == 200 and r.json()["version"] == 2 and r.json()["edges"] == []
    assert r.json()["versions"][-1]["edges"] == 1
    assert put(client, alice, [E], expect=1).status_code == 409
    back = client.post("/api/fleet/workflow/restore", headers=alice, json={"version": 1})
    assert back.status_code == 200 and back.json()["version"] == 3 and len(back.json()["edges"]) == 1
    assert client.post("/api/fleet/workflow/restore", headers=alice, json={"version": 99}).status_code == 404
    for _ in range(12):
        put(client, alice, [])
    assert len(wf(client, alice)["versions"]) == 10


@pytest.mark.parametrize("edges,layout", [
    ([{"id": "a", "from": "scout", "to": "nope"}], {}),
    ([{"id": "a", "from": "scout", "to": "scout"}], {}),
    ([{"id": "a", "from": "writer", "to": "scout"}], {}),
    ([{"id": "a", "from": "scout", "to": "writer"}, {"id": "b", "from": "scout", "to": "writer"}], {}),
    ([{"id": "bad id!", "from": "scout", "to": "writer"}], {}),
    ([E] * 1 + [{"id": f"x{i}", "from": "scout", "to": "writer"} for i in range(40)], {}),
    ([], {"scout": {"x": float(1e9), "y": 0}}),
    ([], {"scout": {"x": "a", "y": 0}}),
    ([], {"bad id": {"x": 0, "y": 0}}),
    ([], {f"n{i}": {"x": 0, "y": 0} for i in range(61)}),
])
def test_validation_failures(client, alice, edges, layout):
    res = put(client, alice, edges, layout=layout)
    assert res.status_code == 422, res.text
    assert wf(client, alice)["version"] == 1


def test_cycle_rejected_by_validate():
    state = {"agents": [{"id": "a", "kind": "scout"}, {"id": "b", "kind": "writer"}]}
    workflow.COMPATIBLE.add(("writer", "scout"))
    try:
        with pytest.raises(Exception) as e:
            workflow.validate(state, {}, [{"id": "1", "from": "a", "to": "b"}, {"id": "2", "from": "b", "to": "a"}])
        assert "loop" in str(e.value.detail)
    finally:
        workflow.COMPATIBLE.discard(("writer", "scout"))


def test_chaining_follows_edges(client, feed, alice):
    ready(client, alice)
    assert put(client, alice, []).status_code == 200
    start(client, alice, "scout")
    assert [r["kind"] for r in fleet(client, alice)["runs"]] == ["scout"]
    assert put(client, alice, [E]).status_code == 200
    run(client, store.mutate, uid(client), lambda st: {"seen": [], "queue": []})
    start(client, alice, "scout")
    assert any(r["trigger"] == "chain" for r in fleet(client, alice)["runs"])


def test_no_chain_for_non_chain_target(client, feed, alice):
    ready(client, alice)
    client.patch("/api/fleet/agents/writer", headers=alice, json={"schedule": "1h"})
    start(client, alice, "scout")
    assert all(r["trigger"] != "chain" for r in fleet(client, alice)["runs"])


def test_loop_guard_constant_and_budget():
    assert 1 <= workflow.MAX_CHAIN_RUNS <= 10


def test_templates_and_agent_removal(client, alice):
    assert client.post("/api/fleet/workflow/template", headers=alice, json={"templateId": "scan-only"}).json()["edges"] == []
    t = client.post("/api/fleet/workflow/template", headers=alice, json={"templateId": "scan-and-draft"}).json()
    assert len(t["edges"]) == 1
    client.patch("/api/fleet/agents/writer", headers=alice, json={"state": "running"})
    client.post("/api/fleet/workflow/template", headers=alice, json={"templateId": "inbox-only"})
    state = fleet(client, alice)["fleet"]
    assert next(a for a in state["agents"] if a["id"] == "writer")["state"] == "paused"
    assert client.post("/api/fleet/workflow/template", headers=alice, json={"templateId": "x"}).status_code == 404
    client.post("/api/fleet/workflow/template", headers=alice, json={"templateId": "scan-and-draft"})
    assert client.delete("/api/fleet/agents/writer", headers=alice).status_code == 200
    assert wf(client, alice)["edges"] == []


def test_ownership_isolation(client, alice):
    bob = bearer(signup(client, email="fleet-bob@example.com")["token"])
    assert put(client, alice, []).status_code == 200
    assert wf(client, bob)["version"] == 1 and len(wf(client, bob)["edges"]) == 1
    assert client.get("/api/fleet/workflow").status_code == 401


# --- request body cap: counted on the bytes actually received, before JSON parsing -------------------------------
import json as _json
from app.config import get_settings


def _raw_put(client, who, note_len, **kw):
    body = _json.dumps({"expectVersion": wf(client, who)["version"], "layout": {}, "edges": [], "note": "x" * note_len}).encode()
    return body, client.put("/api/fleet/workflow", headers={**who, "Content-Type": "application/json", **kw.pop("headers", {})},
                            content=kw.pop("content", body), **kw)


def _cap_for(client, who, note_len=50):
    return len(_json.dumps({"expectVersion": wf(client, who)["version"], "layout": {}, "edges": [], "note": "x" * note_len}).encode())


def test_body_exactly_at_the_limit_is_saved_and_one_byte_over_is_refused(client, alice, monkeypatch):
    cap = _cap_for(client, alice, 50)
    monkeypatch.setattr(get_settings(), "fleet_workflow_max_body_bytes", cap)
    v = wf(client, alice)["version"]
    body, ok = _raw_put(client, alice, 50)
    assert len(body) == cap and ok.status_code == 200, ok.text
    assert wf(client, alice)["version"] == v + 1
    body, over = _raw_put(client, alice, 51)
    assert len(body) == cap + 1 and over.status_code == 413
    assert "too large" in over.json()["detail"]
    assert wf(client, alice)["version"] == v + 1          # the refused save created no version


def test_huge_body_is_refused_without_a_new_version(client, alice, monkeypatch):
    monkeypatch.setattr(get_settings(), "fleet_workflow_max_body_bytes", 4096)
    v = wf(client, alice)["version"]
    big = _json.dumps({"expectVersion": v, "layout": {"scout": {"x": 1, "y": 1}}, "edges": [], "pad": "y" * 300_000}).encode()
    r = client.put("/api/fleet/workflow", headers={**alice, "Content-Type": "application/json"}, content=big)
    assert r.status_code == 413
    assert wf(client, alice)["version"] == v


def test_missing_content_length_is_still_capped(client, alice, monkeypatch):
    monkeypatch.setattr(get_settings(), "fleet_workflow_max_body_bytes", 4096)
    v = wf(client, alice)["version"]

    def chunks():                                          # a generator body is sent chunked, with no Content-Length
        yield b'{"expectVersion": %d, "layout": {}, "edges": [], "note": "' % v
        for _ in range(10):
            yield b"z" * 1000
        yield b'"}'
    r = client.put("/api/fleet/workflow", headers={**alice, "Content-Type": "application/json"}, content=chunks())
    assert r.status_code == 413
    assert wf(client, alice)["version"] == v


def test_a_lying_content_length_changes_nothing(client, alice, monkeypatch):
    monkeypatch.setattr(get_settings(), "fleet_workflow_max_body_bytes", 4096)
    v = wf(client, alice)["version"]
    big = _json.dumps({"expectVersion": v, "layout": {}, "edges": [], "pad": "y" * 50_000}).encode()
    liar = client.put("/api/fleet/workflow", headers={**alice, "Content-Type": "application/json", "Content-Length": "10"}, content=big)
    assert liar.status_code == 413 and wf(client, alice)["version"] == v
    # A small honest body is not refused just because its header claims something huge.
    body = _json.dumps({"expectVersion": v, "layout": {}, "edges": [], "note": "ok"}).encode()
    ok = client.put("/api/fleet/workflow", headers={**alice, "Content-Type": "application/json", "Content-Length": "999999"}, content=body)
    assert ok.status_code == 200, ok.text


def test_bad_json_and_wrong_shapes_still_fail_validation_not_the_cap(client, alice):
    h = {**alice, "Content-Type": "application/json"}
    assert client.put("/api/fleet/workflow", headers=h, content=b"{nope").status_code == 422
    assert client.put("/api/fleet/workflow", headers=h, content=b"[1,2]").status_code == 422
    assert client.put("/api/fleet/workflow", headers=h, content=b"").status_code == 422
    r = client.put("/api/fleet/workflow", headers=h, content=b'{"expectVersion": 1, "layout": {}, "edges": [], "extra": 1}')
    assert r.status_code == 422


def test_restore_and_template_cannot_bypass_the_limits(client, alice):
    v = wf(client, alice)["version"]
    h = {**alice, "Content-Type": "application/json"}
    big = b'{"version": 1, "pad": "' + b"p" * 5000 + b'"}'
    assert client.post("/api/fleet/workflow/restore", headers=h, content=big).status_code == 413
    bigt = b'{"templateId": "scan-only", "pad": "' + b"p" * 5000 + b'"}'
    assert client.post("/api/fleet/workflow/template", headers=h, content=bigt).status_code == 413
    assert wf(client, alice)["version"] == v
    assert client.post("/api/fleet/workflow/template", headers=h, content=b'{"templateId": "scan-only"}').status_code == 200


def test_a_maximal_valid_workflow_fits_the_default_limit_with_room_to_spare():
    """The most a valid workflow can hold, measured in bytes: 60 layout nodes and 40 handoffs with 60-character ids (ids
    are ASCII only), the longest floats, and a 120-character note of 4-byte emoji written as \\uXXXX escapes (12 bytes each)."""
    def name(prefix, i):
        return (prefix + str(i)).ljust(60, "k")
    layout = {name("n", i): {"x": -99999.99999999999, "y": -99999.99999999999} for i in range(workflow.MAX_LAYOUT)}
    edges = [{"id": name("e", i), "from": name("a", i), "to": name("b", i)} for i in range(workflow.MAX_EDGES)]
    body = {"expectVersion": 999999, "layout": layout, "edges": edges, "note": "\U0001F600" * 120}
    escaped = len(_json.dumps(body, separators=(",", ":"), ensure_ascii=True).encode())
    raw = len(_json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode())
    cap = get_settings().fleet_workflow_max_body_bytes
    assert raw <= escaped < cap * 0.6, (raw, escaped, cap)      # about 16 KB against a 32 KB cap
