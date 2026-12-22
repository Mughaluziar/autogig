# Insurance gaps: technical assessment (investigation only, nothing implemented)

Based on main at a247284 (backend 2fa861a). Insurance stays disabled in production (PROTECTION_CENTER off).

## A. Claims linking
**Current:** `provider_claims()` (backend/app/insurer/service.py) loads up to 500 rows of `insurance_claims` and keeps those with `provider_product_id` in the provider's product ids. Nothing ever sets that field. Claims are filed only through the older flow (`protection/insurance.py: file_claim`) against an `insurance_enrollments` row from the older partner registry, and `file_claim` requires an active policy on the incident date.
**Missing:** partner-product applications (`insurer_applications`) never become policies, so no claim can legitimately reference a provider product. A link would be invented data. The 500-row Python filter also truncates silently.
**Security:** a claim holds encrypted customer description and files; exposing them to a provider needs explicit customer consent, field minimisation and an audit record. Without these, linking would leak customer data.
**Recommendation (after real policies exist):** add `provider_id` + `provider_product_id` to enrollments at creation, copy them onto claims at `file_claim` from the enrollment (never from client input), add an index on `(provider_id, created_at)`, query by index instead of scanning, show providers only status, dates and amount plus a consent-gated summary, audit every provider read.
**Tests:** claim inherits provider ids from its enrollment; client cannot set them; provider A cannot see provider B's claims; unapproved or suspended provider gets nothing; no description or file content in provider responses; pagination beyond 500; consent withdrawn hides details.
**Files / collections:** insurer/service.py, protection/insurance.py, protection/store.py; `insurance_claims`, `insurance_enrollments`, `insurer_products`.

## B. One account per provider
**Current:** `insurer_providers` declares `Unique(("user_id",), "one_provider_per_account")` in insurer/store.py; records.py turns it into a real unique index (`create_index(..., unique)`) and converts `DuplicateKeyError` into the friendly message (records.py lines ~155-180). `save_profile` checks `my_provider` first, then inserts, so a concurrent double submit loses at the index instead of creating a duplicate.
**Missing:** the limit is per account, not per company. The same company can register through several accounts (different emails) with the same licence number; there is no multi-staff provider (team members, roles, invitations).
**Security:** duplicate company profiles could be approved separately and split reputation or licence checks; sharing one login across a team weakens audit.
**Recommendation:** keep one-account-per-provider as is. Add a partial unique index on normalised `(country, license_number)` for non-rejected providers, with a staff-only review path for genuine disputes. Multi-staff is a separate feature: `insurer_members` collection (provider_id, user_id, role), membership checks in `insurer_only`, invitations by approved owner, audit of member actions.
**Tests:** concurrent profile creation yields one row; same licence from a second account is refused or flagged; rejected provider does not block re-registration; members cannot see other providers; removed member loses access.
**Files:** insurer/store.py, insurer/service.py (`save_profile`, `approved_provider`), records.py.

## C. Decision emails
**Current:** `decide_provider`, `decide_product` and `decide_application` (insurer/service.py) write audit records and, for applications, an in-app message, but send no email. `email.py` offers `send_email()` (Resend, then SMTP fallback, returns False instead of raising) and HTML templates for other flows. It has no retries and no delivery log. Production has no verified sending domain, so Resend cannot deliver to arbitrary addresses (the known email-verification blocker).
**Missing:** templates for provider approved/rejected/suspended, product approved/rejected, application status change; a delivery log; retry; a customer notification preference.
**Security:** emails must carry no customer answers or documents, only a link to sign in; links must go to the public site; recipients only the provider contact on file or the applicant; no sending while the feature flag is off; rate-limit per recipient.
**Recommendation:** add templates in email.py, call them after the decision commits via a background task, record `insurer_notifications` (kind, recipient user id, status, attempts, last_error), retry up to 3 times with backoff, log failures without recipient addresses in logs, keep in-app message as the source of truth. Ship only after a verified sending domain exists.
**Tests:** each decision queues one email with the right template; failure does not fail the decision; retries are bounded; no personal answers in the body; disabled when the flag is off; no email to suspended or deleted users.
**Files:** email.py, insurer/service.py, new insurer notifications collection.

## Status of earlier review findings
| # | Finding | Status |
|---|---|---|
| 1 | Insurer signup, provider portal and staff review open in production while Insurance is off | Fixed (61211b6); verified live: signup 422, endpoints 404 |
| 2 | CI failure: data-lifecycle doc lacked insurer collections | Fixed (64b186f) |
| 3 | Marketplace detail did not record views | Fixed (d081937) |
| 4 | Public partner page linked to closed registration | Fixed (PR #23, a247284) |
| 5 | `_clean_product` wrong-typed JSON gives 500 not 422 | Still open |
| 6 | Age min/max not compared or enforced; currency accepts any 3 characters | Still open |
| 7 | `provider_claims` scans 500 rows in Python | Still open (see gap A) |
| 8 | Expressions of interest skip plan entitlement | No longer a finding: by design (consent required) |
| 9 | Insurer accounts can reach generic logged-in routes (fleet, pool, payments) | Still open (investors share it) |
| 10 | No application status transition table (approved can go back to under_review) | Still open |
| 11 | `PUT /api/fleet/workflow` has no body-size cap before validation | Still open (edge/layout counts are capped) |
| 12 | `inbox-only` template pauses scout and writer | No longer a finding: intentional, confirmed in UI copy |
| 13 | Default scout->writer edge only for ids `scout`/`writer` | Still open, low: default agents have id = kind; added agents chain only through drawn edges |
| 14 | Pre-existing ThemeToggle hydration warning in dark mode | Still open (not insurance code) |
| 15 | Fleet: no Orchestrator node; Inbox node is a link only | Still open (documented) |
| 16 | Signed-out pricing shows no entitlement table | By design (endpoint needs a session) |
