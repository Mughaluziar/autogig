"""GET /messages/summary: what the Messages tab and the floating popup list and count."""
from app import repo
from app.pool import store
from conftest import run
from test_pool_messages import open_thread, people, send, spec, unread  # noqa: F401  (people is a fixture)


def summary(client, who, **params):
    res = client.get("/api/messages/summary", headers=who["h"], params=params)
    assert res.status_code == 200, res.text
    return res.json()


def mail(client, who, ref, received_at, *, platform="Upwork", sender="Client X", text="Are you free?", read=False):
    return run(client, repo.add_message, who["id"], {
        "platform": platform, "thread_ref": ref, "message_ref": f"{ref}-{received_at}", "sender": sender, "subject": f"About {ref}",
        "preview": text, "body": text * 50, "deep_link": "https://www.upwork.com/ab/messages/", "received_at": received_at,
        "unread": not read, "direction": "inbound"}, f"{ref}-{received_at}")


def test_needs_a_session_and_is_quietly_unavailable_to_investors(client, people):
    assert client.get("/api/messages/summary").status_code == 401
    assert summary(client, people["inv"]) == {
        "available": False, "unread": {"total": 0, "direct": 0, "marketplace": 0}, "conversations": []}


def test_both_sides_see_the_thread_with_their_own_unread_count(client, people):
    agency, ann = people["agency"], people["ann"]
    tid = open_thread(client, ann, spec(client, agency)["id"], message="hello").json()["thread"]["id"]
    send(client, ann, tid, "still there?")

    seen = summary(client, agency)
    assert seen["available"] is True and seen["unread"] == {"total": 2, "direct": 2, "marketplace": 0}
    [row] = seen["conversations"]
    assert row["source"] == "direct" and row["id"] == tid and row["unread"] == 2 and row["lastPreview"] == "still there?"
    assert row["counterpart"] == {"name": "Ann Dev", "role": "freelancer"} and row["lastFromMe"] is False

    mine = summary(client, ann)
    assert mine["unread"]["total"] == 0 and mine["conversations"][0]["lastFromMe"] is True
    assert mine["conversations"][0]["counterpart"] == {"name": "Pixel Forge", "role": "agency"}

    # Looking is not reading; the read marker is what clears it.
    assert summary(client, agency)["unread"]["total"] == 2
    client.post(f"/api/pool/threads/{tid}/read", headers=agency["h"], json={"seq": 2})
    assert summary(client, agency)["unread"]["total"] == 0


def test_nobody_sees_other_peoples_conversations(client, people):
    agency, ann = people["agency"], people["ann"]
    open_thread(client, ann, spec(client, agency)["id"], message="private")
    mail(client, agency, "t1", "2026-12-15T10:00:00Z")
    for other in (people["bob"], people["agency2"]):
        assert summary(client, other)["conversations"] == [] and summary(client, other)["unread"]["total"] == 0


def test_agency_gets_marketplace_mail_merged_in_time_order_whatever_the_date_format(client, people):
    agency = people["agency"]
    mail(client, agency, "old", "2026-12-14T09:00:00Z")
    mail(client, agency, "header", "Wed, 16 Dec 2026 08:00:00 +0200", platform="Fiverr", sender="Buyer")   # an email Date header
    mail(client, agency, "iso", "2026-12-15T23:00:00Z", read=True)
    mail(client, agency, "old", "2026-12-14T10:00:00Z", text="Second message")
    mail(client, agency, "junk", "not a date")                                                             # falls back to arrival time

    seen = summary(client, agency, source="marketplace")
    assert [r["id"] for r in seen["conversations"] if r["id"] != "Upwork:junk"] == ["Fiverr:header", "Upwork:iso", "Upwork:old"]
    by_id = {r["id"]: r for r in seen["conversations"]}
    assert by_id["Fiverr:header"]["lastActivityAt"] == "2026-12-16T06:00:00.000Z"
    assert by_id["Upwork:junk"]["lastActivityAt"].endswith("Z")
    assert by_id["Upwork:old"]["unread"] == 2 and by_id["Upwork:old"]["lastPreview"] == "Second message"
    assert by_id["Fiverr:header"]["counterpart"] == {"name": "Buyer", "role": "marketplace"}
    assert by_id["Fiverr:header"]["deepLink"].startswith("https://") and "body" not in by_id["Fiverr:header"]
    # Same ids as the full conversation list, so the popup can open one there.
    assert set(by_id) == {c["id"] for c in client.get("/api/conversations", headers=agency["h"]).json()}


def test_filter_and_limit_shorten_the_list_but_not_the_badge(client, people):
    agency, ann = people["agency"], people["ann"]
    for n in range(3):
        open_thread(client, ann, spec(client, agency, f"Spec {n}")["id"], message="hi")
    mail(client, agency, "t1", "2026-12-15T10:00:00Z")
    full = {"total": 4, "direct": 3, "marketplace": 1}
    assert len(summary(client, agency)["conversations"]) == 4
    for params, count in (({"limit": 2}, 2), ({"source": "marketplace"}, 1), ({"source": "direct", "limit": 1}, 1)):
        seen = summary(client, agency, **params)
        assert len(seen["conversations"]) == count and seen["unread"] == full
    for bad in ({"limit": 0}, {"limit": 101}, {"source": "spam"}):
        assert client.get("/api/messages/summary", headers=agency["h"], params=bad).status_code == 422


def test_freelancers_only_get_direct_threads(client, people):
    ann = people["ann"]
    mail(client, ann, "t1", "2026-12-15T10:00:00Z")                          # no freelancer page shows the marketplace inbox
    assert summary(client, ann)["unread"]["marketplace"] == 0 and summary(client, ann)["conversations"] == []


def test_query_count_does_not_grow_with_the_number_of_conversations(client, people, monkeypatch):
    """The popup polls this from every page, so it must not run a query per thread."""
    agency, ann = people["agency"], people["ann"]
    for n in range(8):
        open_thread(client, ann, spec(client, agency, f"Spec {n}")["id"], message="hi")

    async def per_thread(*args, **kwargs):
        raise AssertionError("one query per thread")
    monkeypatch.setattr(store, "count_unread", per_thread)
    monkeypatch.setattr(store, "find_messages", per_thread)
    assert summary(client, agency)["unread"]["direct"] == 8
    assert unread(client, agency) == 8
