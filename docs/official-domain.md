# Connecting autogig.com (state on 2026-12-14)

`https://autogig-pi.vercel.app` keeps working throughout and is the address to use until every check below passes.

## Done
* `autogig.com` and `www.autogig.com` are on the Vercel project `mughaluziar/autogig`; `www` redirects (308) to
  `autogig.com`. Vercel issues the certificates once DNS points at it.
* Branch `feat/official-domain` (`dcaa506`) makes `autogig.com` the canonical address. **Merge it after step 3.**

## DNS before the change
Nameservers `ns1.afternic.com`, `ns2.afternic.com` (GoDaddy's parking / resale service). Registrar GoDaddy.

| Name | Type | Value |
|---|---|---|
| `@`, `www` and any other name | A | `99.83.224.181`, `166.117.53.61` (parked page) |
| `@` and any other name | TXT | `v=spf1 -all` (sends no mail) |
| `@` | MX | `0 .` (receives no mail) |

No CAA record, so nothing blocks certificate issue.

## 1. GoDaddy, in the account that owns autogig.com
1. If the domain is listed for sale (Afternic / "List for sale"), remove the listing. Ask the client first.
2. **Domain → DNS → Nameservers → Change → GoDaddy nameservers (default).** Needed because records cannot be edited
   while the parking nameservers are in use. This is not a transfer and ownership does not change.
3. **DNS records.** Note down everything already in the zone first, and leave MX, TXT and unrelated records alone.

| Action | Type | Name | Value | TTL |
|---|---|---|---|---|
| Delete | A | `@` | any "Parked" / forwarding value | |
| Add | A | `@` | `216.198.79.1` | 600 |
| Add | A | `@` | `64.29.17.1` | 600 |
| Replace | CNAME | `www` | `ead3b2cea452ab2e.vercel-dns-017.com` | 600 |
| Add if missing | TXT | `@` | `v=spf1 -all` | 1 hour |

   Remove any **AAAA** record on `@` or `www`, and any GoDaddy domain forwarding. If GoDaddy refuses the `0 .` MX
   record, leave MX empty (the domain has no mail today). Change the SPF record later, when an email sender is set up.

Nameserver changes usually take minutes to a few hours, and can take up to 48 hours.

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

## 3. Verify
```
dig +short autogig.com; dig +short www.autogig.com
curl -sI https://autogig.com | head -1                 # 200, valid certificate
curl -sI https://www.autogig.com | grep -i location    # https://autogig.com/
node scripts/ops/staging-check.mjs --web https://autogig.com
BASE=https://autogig.com node scripts/qa/live-review.mjs
```
Then merge `feat/official-domain`, and after step 2 sign in and register from `https://autogig.com` on a phone and a
computer.

## Undo
Set the nameservers back to `ns1.afternic.com` / `ns2.afternic.com`. The Vercel address is unaffected.

## Automatic deploys (check before pushing)
* **Website:** every push to `main` deploys production on Vercel; other branches get preview builds.
* **Backend:** `render.yaml` sets `autoDeploy: false`, yet the push that changed `render.yaml` on 2026-12-13 started a
  Render deploy two seconds later. Treat any push to `main` that touches `render.yaml` as a backend deploy.
* **Blueprint Auto Sync:** not checked, Render was not signed in. Render → Blueprints → turn **Auto Sync** off.
* **Signup limit:** `fix/signup-rate-limit` (`df29a88`) stays unmerged until a verified backup.
