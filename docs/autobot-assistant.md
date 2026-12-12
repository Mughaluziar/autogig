# AutoBot: access, limits, data and provider choice (2026-12-13)

## Behaviour
| Who | What they get | Provider called |
|---|---|---|
| Guest | Scripted tour, three fixed answers, sign-up and sign-in links | Never |
| Signed in, assistant not configured or backend not yet deployed | "AutoBot chat isn't switched on yet" | Never |
| Signed in, configured | Chat through `POST /api/assistant/chat` | Yes, within limits |

The endpoint needs a valid session (and CSRF token for cookie sessions). Limits are atomic MongoDB counters shared by
all instances: 6/minute and 40/day per user, 1,000/day platform-wide (all configurable). If the counter store fails the
request is refused. Provider errors are never relayed. Chat text is not stored or logged by us.

Sent to the provider: fixed instructions, a section name from a fixed list, the last 6 turns (1,000 characters each)
after redaction of emails, phone/account/card numbers, IBANs, wallet addresses, keys, passwords and money amounts.
Redaction is pattern-based and cannot catch everything (names and street addresses pass), so the UI and Privacy Policy
tell users not to type private data.

## Gemini or OpenAI
Prices are USD per million tokens (input / output), read from the official pricing pages on 2026-12-13.

| | OpenAI `gpt-6-luna` | Gemini `gemini-2.5-flash-lite` | Gemini `gemini-3.5-flash-lite` |
|---|---|---|---|
| Price | $0.10 / $0.50 | $0.10 / $0.40 | $0.30 / $2.50 |
| Training on API data | No by default | Paid tier: no. **Free tier: yes, with human review** | same |
| Retention | Abuse logs up to 30 days | "Limited period" on paid tier | same |

Gemini rows for Flash-Lite come from a summary of a long page: re-check before relying on them.

**Recommendation: OpenAI `gpt-6-luna`.** The client is already buying OpenAI credits, so there is one bill and one
data agreement; the price difference to the cheapest Gemini model is negligible at this volume, and Gemini's free tier
is not acceptable for platform data. Estimate at about 1,500 input and 500 output tokens per question: roughly $0.0004
each, so the 1,000/day cap costs at most about $0.40/day. Hidden reasoning tokens can raise this; set a monthly budget
limit in the OpenAI project as well.

**Not verified:** no OpenAI key was available, so the live call (model name and `max_completion_tokens`) is tested only
against a stub. Send one test question after the key is set.

## Switching it on (after the backend deploy)
On Render set `ASSISTANT_PROVIDER=openai` and `OPENAI_API_KEY`. Nothing is needed on Vercel.
