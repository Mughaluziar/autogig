# Official domain autogig.com (state on 2026-12-14)

**The website is live on `https://autogig.com`.** Sign-in and signup there wait for step 2. Keep using
`https://autogig-pi.vercel.app` for those.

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

## 2. Render (backup first: this deploys the service)
The API refuses sign-in and signup from `autogig.com` (`403 unexpected origin`, confirmed on 2026-12-14) until
`autopilot-api → Environment` has:

```
CORS_ORIGINS=https://autogig.com,https://autogig-pi.vercel.app
PUBLIC_SITE_URL=https://autogig.com
```

After a verified Atlas backup, set these together with `EMAIL_VERIFICATION_REQUIRED=false` and deploy `d2274f3` once.
`render.yaml` still names the Vercel address: a later Blueprint sync would put the old values back, so update it in the
same guarded release as the next backend deploy. No cookie, edge proof or API address change is needed: the website
proxies `/api` on whichever domain serves it. Social sign-in callbacks point at the API and are not configured.

## 3. Verify after step 2
```
node scripts/ops/staging-check.mjs --web https://autogig.com
BASE=https://autogig.com node scripts/qa/live-review.mjs
```
Then sign in and register from `https://autogig.com` on a phone and a computer.

## Undo
Set the nameservers back to `ns1.afternic.com` / `ns2.afternic.com`. The Vercel address is unaffected.

## Automatic deploys (check before pushing)
* **Website:** every push to `main` deploys production on Vercel; other branches get preview builds.
* **Backend:** `render.yaml` sets `autoDeploy: false`, yet the push that changed `render.yaml` on 2026-12-13 started a
  Render deploy two seconds later. Treat any push to `main` that touches `render.yaml` as a backend deploy.
* **Blueprint Auto Sync:** not checked, Render was not signed in. Render → Blueprints → turn **Auto Sync** off.
* **Signup limit:** `fix/signup-rate-limit` (`df29a88`) stays unmerged until a verified backup.
