# Client demo walkthrough (about 12 minutes)

Two places, used for different things. Say which one is on screen.

| | Local demo (`scripts/demo/local-demo.sh`) | autogig.com, after deployment |
|---|---|---|
| Data | Invented accounts, contracts, earnings, messages | Three empty demo accounts |
| Use it for | Contracts, money, billing history, messaging, Agent Fleet approvals | Sign-up, sign-in, navigation, page design, plan prices |
| Money | Simulated; nothing real moves | Real-money features are off |

**Never on autogig.com:** post a spec (every freelancer there can see it), add income or expense records, award a
contract or start a payment. Contracts and message threads start from a spec, so they are shown on the local demo only.

## Demo accounts

**Local:** created by the script. Password and full list are in [client-demo-recordings.md](client-demo-recordings.md).

**autogig.com:** not created yet. After deployment, the owner registers one each at `/signup/admin` (agency),
`/signup/freelancer` and `/signup/investor`, with addresses and a password the owner controls (never the demo password
above, and nothing stored in this repository). Name them "Demo ..." so they are easy to find and delete. They add
account records only and touch no existing customer data.

## 1. Agency: `hana.agency@demo.example.test`

1. **Mission Control** (`/dashboard/command`): next steps and what needs attention.
2. **Contracts**: one in progress, one paid, one awaiting review.
3. **Messages** tab (`/dashboard/conversations`), then the **Messages popup** bottom-left; AutoBot is bottom-right.
4. **Money**: the income and expense records and the plan.
5. **Agent Fleet** (`/dashboard/agents`): open the approvals queue. Say: *"Agents work while a dashboard tab is open.
   They prepare drafts for you to approve; nothing is sent by itself."* The job listing shown is a SAMPLE and the AI
   replies on the local demo are canned.
6. **Billing**: Plus $9.99 and Pro $19.99 a month, monthly only. No card is charged in the demo.

## 2. Freelancer: `leo.freelancer@demo.example.test`

1. Dashboard and verification steps.
2. **Specs and bids**: one open bid. Bid pack $9.90.
3. **Contracts**: bakery work in progress; show the Project Credit dialog (simulated).
4. **Earnings**: the paid job.
5. **Messages** tab and popup: the conversation with Harbor Digital. Send one line and show it arrive on the agency side.

## 3. Investor: `ava.investor@demo.example.test`

1. Investor overview and **Pools**: simulated USDC positions and payouts.
2. Say: *"Every figure here is simulated. No investment can be made, and nothing here is an offer."*

## Sign-in buttons

Google, Apple and Microsoft appear on login and registration, greyed out. Say: *"These are not available yet. They
need provider credentials and have not been tested against the providers."* Use email sign-in.

## Do not say

That Agent Fleet runs continuously or overnight, that social sign-in works, that email is delivered, or that any
payment, advance, insurance or investment is real. The Protection & Benefits Center is off and is not part of the demo.
