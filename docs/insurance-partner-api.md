# Insurance partner API (for mobile and web)

Base `/api`. JSON, camelCase keys, `Authorization: Bearer <token>`. Every response includes `simulated: true`,
`mode: "simulated"`, `notice` (show it). Errors: `{"detail": "..."}` with 401 (no session), 403 (wrong role/state),
404 (not found, or PROTECTION_CENTER off for customer routes), 409 (state conflict/duplicate), 422 (validation or promise
wording), 428 (consent missing), 413 (file too large). No purchase, premium or payout endpoint exists.

## Customer (agency `admin` or `freelancer`; 404 when PROTECTION_CENTER off; `insurer` role gets 403)
| Method Path | Notes |
|---|---|
| GET `/protection/partners/products?category=` | `{products:[{id,name,category,description,coverage{summary,items[{label,detail,limit}]},eligibility{minAge,maxAge,countries,roles,text},exclusions[],pricing{model,amountCents|null,period,note},currency,requiredFields[{key,label,type,required,choices}],revision,provider{id,name,country,website,description,licenseAuthority,licenseNumber,verified},eligibilityCheck{plan,eligibleToApply,canExpressInterest,reasons[],requirements[]}}]}`. Only approved+published products of approved providers. |
| GET `/protection/partners/products/{id}` | Same object; counts one view. 404 if not listed. |
| GET `/protection/partners/entitlements` | `{plan,tier,entitlement{enabled,eligibleCategories,eligibleProductIds,addonProductIds,coverageLimits{name:cents|null},applicationRequirements,notes},plans[]}` |
| POST `/protection/partners/applications` | `{productId, kind:"application"\|"interest", answers:{key:value}, consentShare:true}` -> application. 428 no consent; 403 not entitled (applications only); 409 duplicate open; 422 bad answers. Answers ignored for interest. |
| GET `/protection/partners/applications` / `/{id}` | `{applications:[{id,providerId,productId,productName,productRevision,kind,status,answers,history[{status,at,by}],createdAt}]}` |
| POST `/protection/partners/applications/{id}/withdraw` | 409 if already withdrawn/declined |
| GET/POST `/protection/partners/applications/{id}/messages` | POST `{body}`; `{messages:[{id,sender:"customer"\|"provider",body,createdAt}]}`; 409 when closed |

Application status: submitted, under_review, info_requested, approved (provider's preliminary decision, NOT coverage),
declined, withdrawn. Claims stay on the existing `/protection/insurance/claims` endpoints.

## Provider (role `insurer` only; sign up with `role:"insurer"`)
| Method Path | Notes |
|---|---|
| GET `/insurer/me` | `{provider{id,legalName,country,licenseNumber,licenseAuthority,contactName,contactEmail,website,description,status,statusReason},documents[],canPublish}`; provider null before registration |
| PUT `/insurer/profile` | `{legalName,country(2),licenseNumber,licenseAuthority,contactName,contactEmail,website?,description?}`. Material change after approval => `pending` |
| POST `/insurer/documents?kind=license\|registration\|authority_letter\|other` | `{label, contentBase64}` (PDF/PNG/JPEG, <=2 MB, max 10); GET `/insurer/documents/{id}/file` own file |
| GET `/insurer/products` | own products with `status` (draft,in_review,approved,rejected,suspended), `published`, `revision`, `reviewNote` |
| POST `/insurer/products` | product fields as above (`name,category,description,coverage,eligibility,exclusions,pricing,currency,requiredFields`); starts `draft` |
| PATCH `/insurer/products/{id}` | partial edit; approved/rejected/suspended => draft+unpublished, revision+1; 409 while in_review |
| POST `/insurer/products/{id}/submit` `/publish` `/unpublish` | publish needs approved product AND approved provider (403/409) |
| GET `/insurer/applications?status=` | approved provider only (403 otherwise): own products' applications with `applicant{name,role}`, `answers` |
| POST `/insurer/applications/{id}/status` | `{status: under_review\|info_requested\|approved\|declined, note?}` (note posts to thread) |
| GET/POST `/insurer/applications/{id}/messages` | as customer thread |
| GET `/insurer/claims` | claims linked to own products (currently always empty) |
| GET `/insurer/analytics` | `{products:[{productId,name,views,applications,interests,byStatus,claims}],totals}` real counts |

## Staff (`protection.view` read, `protection.manage` write; owner has both)
| Method Path | Notes |
|---|---|
| GET `/insurer/admin/queues` | pending providers, pending documents, in-review products, application counts |
| GET `/insurer/admin/providers?status=` `/{id}` | detail with documents and products |
| POST `/insurer/admin/providers/{id}/decision` | `{decision: approve\|reject\|suspend, reason}` (reason required except approve; approve needs an accepted licence doc) |
| GET `/insurer/admin/documents/{id}/file`; POST `.../review` | `{accept, note}` |
| GET `/insurer/admin/products?status=`; POST `.../{id}/decision` | `{decision: approve\|reject\|suspend, reason}` |
| GET `/insurer/admin/applications` | overview only (no answers/identity) |
| GET `/insurer/admin/entitlements`; PUT `/{plan}` (free\|plus\|pro) | `{enabled,eligibleCategories[],eligibleProductIds[],addonProductIds[],coverageLimits{name:cents\|null},applicationRequirements[],notes}` |
