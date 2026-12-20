"""What leaves for the AI provider when drafting: the request's content, without identifiers."""
import json

import pytest

from app import assistant, llm, repo
from conftest import bearer, run, signup

PRIVATE = ("Jordan", "Rivera", "jordan@acme.test", "415 555 0134", "calendly", "4111", "Zara", "zara@example.com",
           "221 Baker Street", "FO61234567")
MESSAGE = ("Hi Zara, can you build the React Native checkout for $1,500 by 2026-12-28? Email jordan@acme.test or call "
           "+1 415 555 0134, book https://calendly.com/jrivera/30. Card 4111 1111 1111 1111, order #FO61234567, "
           "office 221 Baker Street. Thanks, Jordan Rivera")


@pytest.fixture
def sent(monkeypatch):
    calls: list[list[dict]] = []

    async def achat(messages, **kwargs):
        calls.append(messages)
        return "Happy to help. When would you like to start?"
    monkeypatch.setattr(llm, "achat", achat)
    monkeypatch.setattr(llm, "enabled", lambda: True)
    return calls


def _member(client):
    account = signup(client, email="zara@example.com", role="freelancer", name="Zara Qureshi")
    return bearer(account["token"]), account["user"]["id"]


def _clean(calls):
    wire = json.dumps(calls)
    assert [value for value in PRIVATE if value in wire] == []
    return wire


def test_reply_draft_sends_the_message_without_identifiers(client, sent):
    headers, uid = _member(client)
    mid = run(client, repo.add, "messages", uid, {
        "direction": "inbound", "platform": "Upwork", "sender": "Jordan Rivera", "subject": "Message from Jordan Rivera",
        "body": MESSAGE})["id"]
    res = client.post("/api/inbox/reply-draft", headers=headers, json={"messageId": mid})
    assert res.status_code == 200 and res.json()["aiGenerated"] is True
    wire = _clean(sent)
    assert all(kept in wire for kept in ("React Native checkout", "$1,500", "2026-12-28", "Upwork"))


def test_proposal_drafts_send_no_name_or_contact_details(client, sent):
    headers, _ = _member(client)
    job = {"jobTitle": "React Native checkout", "jobDescription": MESSAGE.replace("Hi Zara, ", ""), "platform": "Upwork",
           "skills": "React", "userName": "Zara Qureshi"}
    for url in ("/api/radar/proposal", "/api/fleet/draft"):
        assert client.post(url, headers=headers, json=job).status_code == 200
    assert len(sent) == 2
    assert "React Native checkout" in _clean(sent)


def test_copilot_redacts_the_typed_instruction(client, sent):
    headers, _ = _member(client)
    client.post("/api/fleet/copilot", headers=headers, json={"message": "tell jordan@acme.test on 415 555 0134 we paused"})
    assert "we paused" in _clean(sent)


def test_ordinary_drafting_text_is_left_alone():
    for text in ("Build a Landing Page with Google Analytics for $500 - $900", "Budget 1500 - 2000, due 2026-12-28",
                 "We use Node.js, Next.js and ASP.NET. Thanks for reading!"):
        assert assistant.redact_for_draft(text) == text


def test_a_new_account_has_no_agent_that_drafts_replies_on_its_own(client, sent):
    headers, _ = _member(client)
    agents = client.get("/api/fleet", headers=headers).json()["fleet"]["agents"]
    assert [a["state"] for a in agents if a["kind"] == "closer"] == ["paused"]
