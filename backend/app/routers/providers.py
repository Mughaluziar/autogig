"""Provider webhooks (public, signature-authenticated).

POST /api/providers/webhooks/{provider}    X-Provider-Signature: t=<unix>,v1=<hex hmac sha256 of "<t>.<body>">
                                           (or the provider's own header, e.g. Stripe-Signature for stripe_identity;
                                           see providers/webhooks.py PROVIDERS)

No session: the caller is a payment, card or verification partner, authenticated by the HMAC signature with that
provider's secret (PROVIDER_WEBHOOK_SECRETS), a five-minute timestamp window, and de-duplication by event id. The
staff-facing provider views live under /api/compliance/providers.
"""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ..providers import webhooks

public_router = APIRouter(prefix="/providers", tags=["providers"])


@public_router.post("/webhooks/{provider}")
async def receive(provider: str, request: Request):
    body = await request.body()
    try:
        return await webhooks.receive(provider, None, body, headers=request.headers)
    except webhooks.WebhookError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})
