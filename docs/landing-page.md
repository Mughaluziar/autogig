# AutoGig landing page

The root route in `app/(marketing)/page.tsx` renders `NewHome`. It owns its navigation, theme switch, footer and help button. Other marketing pages keep the shared dark layout. Homepage styles live in `components/marketing/landing/home.css`.

## Visitor flow

- The hero opens signup or the interactive tour. Selecting a radar listing opens its sample proposal.
- The demo in `walkthrough.tsx` uses local examples. Visitors can choose or enter a skill, explore three matches, edit a draft, change its tone and copy it. Replacing an edited draft requires confirmation. The demo makes no search or submission requests.
- The workspace shows Job Radar, Gig Radar, proposals, contracts and earnings. The agent diagram explains each of the five roles. The member reviews the pitch before submission.
- The pricing section reads `LANDING_PLANS`, `PACK_PRICE` and `SUBSCRIPTIONS_LIVE`. When checkout is disabled, paid plan links open the pricing page.
- The card waitlist and credit questionnaire remain separate from the demo. Cards are planned and the financial examples are simulated. The final email field hands the address to signup using session storage.
- Existing links to `#radar`, `#workforce`, `#demo`, `#cards`, `#pricing` and `#faq` remain usable.

## Local browser checks

Build the site with `npm run build` and start it with `npm run start -- -H 127.0.0.1 -p 3187`. Run `node scripts/qa/landing.cjs` with Playwright, Chrome and the Playwright WebKit browser available. Optionally set `QA_OUT` to a screenshot directory.

The checks cover 320 to 1920 CSS pixels, mobile navigation, themes, offline draft editing, preview tabs, assistant access, the quiz entry and internal links. They leave the waitlist, billing and signup forms unsubmitted.
