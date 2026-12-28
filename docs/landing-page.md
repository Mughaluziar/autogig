# Landing page

_Rebuilt 2026-12-21 for the client presentation. Page: `app/(marketing)/page.tsx`. Components: `components/marketing/landing/` (`new-home.tsx`, `scan-demo.tsx`). Plans and prices: `lib/landing.ts` (`LANDING_PLANS`, from the same source as /pricing)._

## What it shows
Hero ("Stop hunting for work. Let the work find you.") with an email field that goes to signup, an interactive scan demo, Job Radar and Gig Radar previews, proposal drafting, the five agents, how it works, freelancer and agency benefits, the three plans, FAQ, final call to action and footer.

## Honesty rules
- The scan demo is labelled "Simulated demo". It uses made-up listings; nothing is searched or sent.
- Radar previews are labelled "Example listings".
- No claims about number of platforms, continuous scanning, insurance, payment protection or live integrations.
- Plans show the real prices; checkout is described as not open yet. Features listed are only those that exist (bids, profiles, Gig Builder).
- Agents draft; nothing reaches a client without the member's approval.

## Theme
Dark violet with cyan and emerald accents, shared by the public pages, sign-in pages and the dashboards (`app/globals.css` tokens, `components/ui/button.tsx` gradient variant). Public and sign-in pages are always dark.

## Checks
Browser suite covers the landing page (headline, CTA, no unsupported claims, no horizontal overflow). Screenshots were reviewed at 360, 390, 768, 1024, 1440 and 1920 px.
