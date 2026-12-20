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
after redaction of the user's own name, company and email handle; other names (capitalised pairs, or after "client",
"my name is", "Mr." and similar); street addresses, postcodes, links, handles, ID numbers, dates of birth, emails,
phone/account/card numbers, IBANs, wallet addresses, keys, passwords and money amounts. It is pattern-based: a lone
or lower-case third-party name, or a non-Latin one, can still pass, so the UI and Privacy Policy tell users not to type
private data. Chat also refuses anyone who has not accepted the current Privacy Policy.

## Gemini or OpenAI
Prices are USD per million tokens (input / output), read from the official pricing pages on 2026-12-13.

| | OpenAI `gpt-6-luna` | Gemini `gemini-2.5-flash-lite` | Gemini `gemini-3.5-flash-lite` |
|---|---|---|---|
| Price | $0.10 / $0.50 | $0.10 / $0.40 | $0.30 / $2.50 |
| Training on API data | No by default | Paid tier: no. **Free tier: yes, with human review** | same |
| Retention | Abuse logs up to 30 days | "Limited period" on paid tier | same |

Gemini rows for Flash-Lite come from a summary of a long page: re-check before relying on them.

**Recommendation: OpenAI `gpt-6-luna`.** One bill with the credits the client is buying, one data agreement, and
Gemini's free tier is not acceptable for platform data.

Verified on 2026-12-13 from OpenAI's documentation:
* Model ID and Chat Completions support: https://developers.openai.com/api/docs/models/gpt-6-luna
* Standard price per 1M tokens: $0.10 input, $0.01 cached input, $0.50 output (regional processing adds 10%):
  https://developers.openai.com/api/docs/pricing
* Reasoning defaults to `medium` and its tokens are billed as output, so we send `reasoning_effort: "none"`,
  `max_completion_tokens: 600`, `store: false`.
* API data is not used for training by default; abuse logs are kept up to 30 days:
  https://developers.openai.com/api/docs/guides/your-data
* New API accounts use prepaid billing: https://help.openai.com/en/articles/8264644-how-can-i-set-up-prepaid-billing

Estimate (assumes about 1,500 input tokens per question, an assumption and not a measurement): at most about $0.00045
per question, so about $0.45/day at the 1,000/day cap. Also set a monthly budget on the OpenAI project.

**Not verified:** no key was available, so no live call has been made; tests use a stub. Send one question after setup.

## Switching it on (after the backend deploy)
On Render set `ASSISTANT_PROVIDER=openai` and `OPENAI_API_KEY`. Nothing is needed on Vercel.

### Alternative: the Groq key that already powers drafting
Set `ASSISTANT_PROVIDER=groq`; `GROQ_API_KEY` is already on Render. Drafting is unchanged. Before doing it:
1. **Privacy Policy:** it names OpenAI or Google for AutoBot. Add Groq, with Groq's retention terms, and bump the policy
   version (every member is asked to accept it again).
2. **Shared limits:** Groq counts requests and tokens per organisation, so chat can use up drafting's allowance (drafting
   then falls back to templates). Check the console's Limits page and lower `ASSISTANT_GLOBAL_PER_DAY` to fit.
3. **No live call has been made** with this model from AutoBot; tests use a stub. Send one question after switching on.

Accounts whose email address is not verified get 10 questions a day and can use at most half of the daily platform cap.
