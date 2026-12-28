# Insurance partner portal

AutoGig is not an insurer. This module lets licensed insurers apply to join, get reviewed, list products for review, and
receive applications and expressions of interest. It is **inert by design**: there is no purchase, premium collection,
policy issue, binding or payout code path (a test asserts no such route exists). Every response carries
`simulated: true`, `mode: "simulated"` and a notice; UIs must label it. The member side sits behind `PROTECTION_CENTER`
(off => 404). Production keeps it off and SIMULATED.

## Roles
- `insurer`: provider staff (signup role). One account = one provider profile. Can only reach `/api/insurer/*`; refused by
  the member Protection Center and by every agency/freelancer-only route. Sees only its own data.
- Agency (`admin`) and `freelancer`: customers (`/api/protection/partners/*`).
- Platform staff: `protection.view` reads and `protection.manage` decides (owner, `benefits_admin`).

## Flows
1. Provider signs up (role `insurer`), `PUT /insurer/profile` (legal name, country, licence number and authority, contact,
   website). Status `pending`.
2. Uploads licence/verification documents (PDF/PNG/JPEG, 2 MB, type sniffed from bytes, stored encrypted, max 10).
3. Staff accept/reject documents, then approve/reject the provider. Approval needs an accepted `license` document.
   Reject/suspend need a reason; every decision is in the hash-chained audit log. Changing legal name, country, licence
   number or authority after approval returns the provider to `pending`. Suspension unpublishes all its products.
4. Provider drafts products: coverage details, eligibility, exclusions, pricing (model, optional amount in cents, currency),
   required application fields. All figures are the provider's; nothing is defaulted. Wording that promises guarantees is
   refused. `draft -> in_review -> approved/rejected`; staff may suspend. Editing an approved/rejected/suspended product
   bumps `revision`, unpublishes it and returns it to `draft` (re-review). Only an approved product under an approved
   provider can be published; the customer listing re-checks both at read time.
5. Staff configure per-plan entitlements (free/plus/pro): enabled, eligible categories/product ids, add-on product ids,
   coverage-limit fields (cents or null, never defaulted), application requirements. Unconfigured plans are not entitled.
   Plan ids come from the pricing module; prices are untouched.
6. Customers browse listed products (plain provider profile, eligibility check against their plan), then either express
   interest (any listed product) or apply (needs plan entitlement; answers validated against the provider's fields; consent
   to share required). Statuses: submitted, under_review, info_requested, approved, declined, withdrawn. "approved" is the
   provider's preliminary decision, not active coverage. One open application per product per customer.
7. Provider reviews applications for its own products only (applicant name and role, answers; no email), changes status and
   messages the customer in the application thread. Customers can message only inside their own application thread.
8. Analytics: views (unique per customer per day), applications, interests, status breakdown, claims (own products only).

## What is inert and why
No money, policy or coverage state exists. Existing claims remain on the simulated Protection partners; a claim reaches a
provider only if it carries `provider_product_id` (nothing sets it yet), so provider claim lists and counts are zero.
Real purchase needs licensed provider contracts and live integrations (see docs/protection-benefits-center.md).
