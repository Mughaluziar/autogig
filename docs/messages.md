# Messages: API for the Messages tab and the floating popup

Code: `backend/app/routers/messages.py` (summary), `backend/app/routers/pool_messages.py` (threads),
`backend/app/routers/inbox.py` (marketplace mail). Existing client: `lib/messages.ts`, `components/messages/inbox.tsx`.

There are two kinds of conversation:

| `source` | Who | What | Can reply in AutoGig |
|---|---|---|---|
| `direct` | Agency and freelancer | One thread per posted spec and freelancer | Yes |
| `marketplace` | Agency only | Notification emails forwarded from Upwork, Fiverr and so on | No: draft here, send on the marketplace (`deepLink`) |

Investors have no messages. Every path below is under `/api` and needs a session.

## Popup and badge: `GET /messages/summary`

Query: `limit` (1 to 100, default 6) and `source` (`all`, `direct`, `marketplace`; default `all`).

```json
{
  "available": true,
  "unread": { "total": 3, "direct": 2, "marketplace": 1 },
  "conversations": [
    {
      "source": "direct",
      "id": "5f0c…",
      "title": "Build a dashboard",
      "counterpart": { "name": "Ann Dev", "role": "freelancer" },
      "channel": null,
      "lastPreview": "Is the API already built?",
      "lastFromMe": false,
      "lastActivityAt": "2026-12-16T08:30:12.120Z",
      "unread": 2,
      "deepLink": null
    },
    {
      "source": "marketplace",
      "id": "Upwork:3b1f…",
      "title": "New message about your proposal",
      "counterpart": { "name": "Client X", "role": "marketplace" },
      "channel": "Upwork",
      "lastPreview": "Are you free this week?",
      "lastFromMe": false,
      "lastActivityAt": "2026-12-16T07:02:00.000Z",
      "unread": 1,
      "deepLink": "https://www.upwork.com/ab/messages/"
    }
  ]
}
```

- Newest activity first. `limit` and `source` shorten the list only; `unread` always covers everything.
- `available: false` (investors): hide the popup. It is a 200, not an error, so the popup can be mounted for everyone.
- Calling it marks nothing as read.
- It is cheap enough to poll: suggested every 15 seconds while the popup is open and every 60 seconds while closed, only
  when the browser tab is visible. `usePolling` in `lib/messages.ts` already does that. There is no push channel.

## Opening and answering a direct conversation

| Need | Call |
|---|---|
| Latest messages | `GET /pool/threads/{id}/messages` (`limit` up to 100) |
| Older messages | `GET /pool/threads/{id}/messages?before=<oldest seq>` |
| New messages while open | `GET /pool/threads/{id}/messages?after=<newest seq>` |
| Send | `POST /pool/threads/{id}/messages` `{body, clientId}`; reuse `clientId` when retrying, so nothing is sent twice |
| Mark read | `POST /pool/threads/{id}/read` `{seq}`: the newest message actually shown |
| Who can I write to? | `GET /pool/threads/options` |
| Start a conversation | `POST /pool/threads` `{specId, freelancerId (agency only), message, clientId}` |

`useConversation(id)` and `startConversation()` in `lib/messages.ts` already wrap all of this, so the popup can use them
as they are. Errors to show: 404 not yours or gone, 409 the other person deleted their account, 422 empty or over 4,000
characters, 429 sending too fast (`Retry-After` in seconds).

## Opening a marketplace conversation

Its `id` is the same as in `GET /conversations`, which returns the full messages. Mark each message read with
`POST /inbox/messages/{messageId}/read`.
