# Official domain autogig.com (state on 2026-12-14)

**The website, sign-in and registration are live on `https://autogig.com`** (step 2 was deployed on 2026-12-14, see
`deployment-record-2026-12-14.md`). `https://autogig-pi.vercel.app` still works.

## Done
* Vercel project `mughaluziar/autogig`: `autogig.com` (primary) and `www.autogig.com` (308 to it). Let's Encrypt
  certificate for both names, valid to 2027-03-14, renewed by Vercel.
* GoDaddy (client account, delegate access; lease-to-own, nameserver change confirmed with GoDaddy): nameservers
  changed from `ns1/ns2.afternic.com` to `ns57/ns58.domaincontrol.com`. Lease, ownership and billing untouched.
* Canonical URLs, metadata, sitemap and robots name `autogig.com`.

| Type | Name | Value |
|---|---|---|
| A | `@` | `216.198.79.1` (was "Parked") |
| A | `@` | `64.29.17.1` (added) |
| CNAME | `www` | `ead3b2cea452ab2e.vercel-dns-017.com` (was `autogig.com`) |
| TXT | `@` | `v=spf1 -all` (added back; the parking nameservers served it) |
| TXT, CNAME | `_dmarc`, `_domainconnect` | GoDaddy defaults, left as they were |

The domain has no MX record: it sends and receives no mail. The parking nameservers served a null MX (`0 .`).
Resolvers that cached the old nameservers may show the parked page for up to 48 hours.

## 2. Render (backup first: a deploy applies the saved settings)
Saved on `autopilot-api` on 2026-12-14 with **Save only** (nothing deployed), and matched in `render.yaml`:

```
CORS_ORIGINS=https://autogig.com,https://autogig-pi.vercel.app
PUBLIC_SITE_URL=https://autogig.com
EMAIL_VERIFICATION_REQUIRED=false
```

Until a deploy applies them, the API refuses `autogig.com` and registration stays closed. After a verified backup less
than 24 hours old: **Manual Deploy → Deploy a specific commit → `d2274f3`**. Do not pick a newer commit and do not use
"Manual sync" on the Blueprint.

## 3. Verify after step 2
```
node scripts/ops/staging-check.mjs --web https://autogig.com
BASE=https://autogig.com node scripts/qa/live-review.mjs
```
Then sign in and register from `https://autogig.com` on a phone and a computer.

## Undo
Set the nameservers back to `ns1.afternic.com` / `ns2.afternic.com`. The Vercel address is unaffected.

## Automatic deploys (checked in Render on 2026-12-14)
* **Backend:** none. Blueprint `autogig` **Auto Sync = No** (it was Yes, which is how a push that changed `render.yaml`
  deployed on 2026-12-13); service Auto-Deploy **Off**; pull request previews **Off**; no repository webhook, secret or
  workflow calls a deploy hook. A backend deploy now needs a person: Manual Deploy, Manual sync, or a deploy hook URL.
* **Website:** every push to `main` still deploys production on Vercel; other branches get preview builds.

## Later release: signup limit (not part of the step 2 deploy)
Branch `fix/signup-rate-limit` adds a limit of 5 signups per minute per network address while email proof is off. It
changes `backend/app/security.py` and its test only: no data, dependency or setting. After the step 2 deploy is verified:
take a fresh verified backup, merge the branch into `main`, deploy that commit manually, then check that a sixth signup
within a minute from one address answers 429 and sign-in still works. Undo: redeploy `d2274f3`.
