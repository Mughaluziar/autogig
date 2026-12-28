"""Insurance partner portal API. SIMULATED/INERT: no purchase, premium collection or payout route exists.

Provider portal  /api/insurer          role `insurer` only (owners excluded: they use /admin)
Staff review     /api/insurer/admin    protection.view to read, protection.manage to decide
Customers        /api/protection/partners   agency/freelancer accounts, behind the PROTECTION_CENTER gate (404 when off)
Documented in docs/insurance-partner-api.md.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..config import get_settings

from ..auth import current_user, require_roles
from ..compliance.permissions import require
from ..insurer import service, store
from ..records import Conflict
from .protection import DocumentBody, _download, _read_file, gate, out
from ..protection.assistance import MAX_DOC_BYTES

def center_on() -> None:
    """The partner portal and its staff review do not exist while the Protection Center is off."""
    if get_settings().protection_center_mode == "off":
        raise HTTPException(404, "Not Found")


provider_router = APIRouter(prefix="/insurer", tags=["insurer"], dependencies=[Depends(center_on)])
admin_router = APIRouter(prefix="/insurer/admin", tags=["insurer-admin"], dependencies=[Depends(center_on)])
customer_router = APIRouter(prefix="/protection/partners", tags=["insurer-customer"], dependencies=[Depends(gate)])
VIEW, MANAGE = require("protection.view"), require("protection.manage")
CUSTOMER = require_roles("admin", "freelancer")


def insurer_only(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "insurer":
        raise HTTPException(403, "This area is for insurance partner accounts.")
    return user


async def call(coro):
    try:
        return out(await coro)
    except service.InsurerError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})
    except Conflict as exc:
        return JSONResponse(status_code=409, content={"detail": str(exc)})


class Free(BaseModel):
    model_config = {"extra": "allow"}


class ProfileBody(BaseModel):
    legal_name: str = Field(alias="legalName", max_length=200)
    country: str = Field(max_length=2)
    license_number: str = Field(alias="licenseNumber", max_length=80)
    license_authority: str = Field(alias="licenseAuthority", max_length=160)
    contact_name: str = Field(alias="contactName", max_length=120)
    contact_email: str = Field(alias="contactEmail", max_length=200)
    website: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=1500)


class DecisionBody(BaseModel):
    decision: str = Field(max_length=10)
    reason: str = Field(default="", max_length=500)


class DocReview(BaseModel):
    accept: bool
    note: str = Field(default="", max_length=500)


class StatusBody(BaseModel):
    status: str = Field(max_length=20)
    note: str = Field(default="", max_length=2000)


class MessageBody(BaseModel):
    body: str = Field(max_length=2000)


class ApplyBody(BaseModel):
    product_id: str = Field(alias="productId", max_length=64)
    kind: str = Field(default="application", max_length=12)
    answers: dict = Field(default_factory=dict)
    consent_share: bool = Field(default=False, alias="consentShare")


def _snake(d: dict) -> dict:
    """camelCase request keys to the snake_case the service stores."""
    import re
    return {re.sub(r"([A-Z])", lambda m: "_" + m.group(1).lower(), k): (_snake(v) if isinstance(v, dict) and k not in ("coverageLimits", "coverage_limits", "answers") else v)
            for k, v in d.items()}


# ---------------------------------------------------------------------------------------------- provider portal
@provider_router.get("/me")
async def me(user: dict = Depends(insurer_only)):
    async def run():
        p = await service.my_provider(user)
        return {"provider": service.provider_view(p), "documents": await service.list_documents(p["id"]) if p else [],
                "canPublish": bool(p and p["status"] == "approved"), **service.MODE}
    return await call(run())


@provider_router.put("/profile")
async def save_profile(body: ProfileBody, user: dict = Depends(insurer_only)):
    async def run():
        return {"provider": service.provider_view(await service.save_profile(user, body.model_dump())), **service.MODE}
    return await call(run())


@provider_router.post("/documents", openapi_extra={
    "requestBody": {"required": True, "content": {"application/json": {"schema": DocumentBody.model_json_schema()}}}})
async def upload_document(request: Request, kind: str = Query(max_length=30), user: dict = Depends(insurer_only)):
    label, data = await _read_file(request, MAX_DOC_BYTES)
    return await call(service.add_document(user, kind, label, data))


@provider_router.get("/documents/{doc_id}/file")
async def own_document(doc_id: str, user: dict = Depends(insurer_only)):
    try:
        data, mime, name = await service.get_document_file(doc_id[:64], user=user, staff=False)
    except service.InsurerError as exc:
        raise HTTPException(exc.status, str(exc))
    return _download(data, mime, name)


@provider_router.get("/products")
async def my_products(user: dict = Depends(insurer_only)):
    async def run():
        p = await service.my_provider(user)
        return {"products": await store.products.find({"provider_id": p["id"]}, limit=100) if p else [], **service.MODE}
    return await call(run())


@provider_router.post("/products")
async def create_product(body: Free, user: dict = Depends(insurer_only)):
    return await call(service.create_product(user, _snake(body.model_dump())))


@provider_router.patch("/products/{product_id}")
async def edit_product(product_id: str, body: Free, user: dict = Depends(insurer_only)):
    return await call(service.edit_product(user, product_id[:64], _snake(body.model_dump())))


@provider_router.post("/products/{product_id}/submit")
async def submit_product(product_id: str, user: dict = Depends(insurer_only)):
    return await call(service.submit_product(user, product_id[:64]))


@provider_router.post("/products/{product_id}/publish")
async def publish_product(product_id: str, user: dict = Depends(insurer_only)):
    return await call(service.set_published(user, product_id[:64], True))


@provider_router.post("/products/{product_id}/unpublish")
async def unpublish_product(product_id: str, user: dict = Depends(insurer_only)):
    return await call(service.set_published(user, product_id[:64], False))


@provider_router.get("/applications")
async def provider_applications(status: str | None = Query(default=None, max_length=20), user: dict = Depends(insurer_only)):
    return await call(_wrap("applications", service.provider_applications(user, status)))


@provider_router.post("/applications/{app_id}/status")
async def decide_application(app_id: str, body: StatusBody, user: dict = Depends(insurer_only)):
    return await call(service.decide_application(user, app_id[:64], body.status, body.note))


@provider_router.get("/applications/{app_id}/messages")
async def provider_thread(app_id: str, user: dict = Depends(insurer_only)):
    async def run():
        return {"messages": await service.list_messages(await service.provider_app(user, app_id[:64])), **service.MODE}
    return await call(run())


@provider_router.post("/applications/{app_id}/messages")
async def provider_post(app_id: str, body: MessageBody, user: dict = Depends(insurer_only)):
    async def run():
        return await service.post_message(await service.provider_app(user, app_id[:64]), "provider", body.body)
    return await call(run())


@provider_router.get("/claims")
async def provider_claims(user: dict = Depends(insurer_only)):
    return await call(_wrap("claims", service.provider_claims(user)))


@provider_router.get("/analytics")
async def analytics(user: dict = Depends(insurer_only)):
    return await call(service.analytics(user))


async def _wrap(key: str, coro):
    return {key: await coro, **service.MODE}


# ---------------------------------------------------------------------------------------------- staff review
@admin_router.get("/queues")
async def queues(staff: dict = Depends(VIEW)):
    return await call(service.queues())


@admin_router.get("/providers")
async def providers(status: str | None = Query(default=None, max_length=12), staff: dict = Depends(VIEW)):
    async def run():
        rows = await store.providers.find({"status": status} if status else {}, limit=500)
        return {"providers": [service.provider_view(p) for p in rows], **service.MODE}
    return await call(run())


@admin_router.get("/providers/{provider_id}")
async def provider_detail(provider_id: str, staff: dict = Depends(VIEW)):
    async def run():
        p = await store.providers.get(provider_id[:64])
        if not p:
            raise service.InsurerError("Provider not found.", 404)
        return {"provider": service.provider_view(p), "documents": await service.list_documents(p["id"]),
                "products": await store.products.find({"provider_id": p["id"]}, limit=100)}
    return await call(run())


@admin_router.post("/providers/{provider_id}/decision")
async def decide_provider(provider_id: str, body: DecisionBody, staff: dict = Depends(MANAGE)):
    return await call(service.decide_provider(staff, provider_id[:64], body.decision, body.reason))


@admin_router.get("/documents/{doc_id}/file")
async def staff_document(doc_id: str, staff: dict = Depends(VIEW)):
    try:
        data, mime, name = await service.get_document_file(doc_id[:64], user=None, staff=True)
    except service.InsurerError as exc:
        raise HTTPException(exc.status, str(exc))
    return _download(data, mime, name)


@admin_router.post("/documents/{doc_id}/review")
async def review_document(doc_id: str, body: DocReview, staff: dict = Depends(MANAGE)):
    return await call(service.review_document(staff, doc_id[:64], body.accept, body.note))


@admin_router.get("/products")
async def admin_products(status: str | None = Query(default=None, max_length=12), staff: dict = Depends(VIEW)):
    return await call(_wrap("products", store.products.find({"status": status} if status else {}, limit=500)))


@admin_router.post("/products/{product_id}/decision")
async def decide_product(product_id: str, body: DecisionBody, staff: dict = Depends(MANAGE)):
    return await call(service.decide_product(staff, product_id[:64], body.decision, body.reason))


@admin_router.get("/applications")
async def admin_applications(staff: dict = Depends(VIEW)):
    async def run():
        rows = await store.applications.find({}, limit=500)
        # Overview only: no answers or applicant identity (those belong to the customer and the provider).
        return {"applications": [{k: a[k] for k in ("id", "provider_id", "product_id", "product_name", "kind", "status",
                                                    "created_at")} for a in rows], **service.MODE}
    return await call(run())


@admin_router.get("/entitlements")
async def get_entitlements(staff: dict = Depends(VIEW)):
    return await call(_wrap("plans", service.all_entitlements()))


@admin_router.put("/entitlements/{plan}")
async def put_entitlement(plan: str, body: Free, staff: dict = Depends(MANAGE)):
    return await call(service.set_entitlement(staff, plan[:10], _snake(body.model_dump())))


# ---------------------------------------------------------------------------------------------- customers
@customer_router.get("/products")
async def list_products(category: str | None = Query(default=None, max_length=30), user: dict = Depends(CUSTOMER)):
    return await call(_wrap("products", service.list_products(user, category)))


@customer_router.get("/products/{product_id}")
async def product(product_id: str, user: dict = Depends(CUSTOMER)):
    return await call(service.get_product(user, product_id[:64]))


@customer_router.get("/entitlements")
async def my_entitlements(user: dict = Depends(CUSTOMER)):
    return await call(service.my_entitlements(user))


@customer_router.get("/applications")
async def my_applications(user: dict = Depends(CUSTOMER)):
    return await call(_wrap("applications", service.my_applications(user)))


@customer_router.post("/applications")
async def apply(body: ApplyBody, user: dict = Depends(CUSTOMER)):
    return await call(service.apply(user, body.product_id, body.kind, body.answers, body.consent_share))


@customer_router.get("/applications/{app_id}")
async def application(app_id: str, user: dict = Depends(CUSTOMER)):
    return await call(service.get_application(user, app_id[:64]))


@customer_router.post("/applications/{app_id}/withdraw")
async def withdraw(app_id: str, user: dict = Depends(CUSTOMER)):
    return await call(service.withdraw(user, app_id[:64]))


@customer_router.get("/applications/{app_id}/messages")
async def customer_thread(app_id: str, user: dict = Depends(CUSTOMER)):
    async def run():
        return {"messages": await service.list_messages(await service.customer_app(user, app_id[:64])), **service.MODE}
    return await call(run())


@customer_router.post("/applications/{app_id}/messages")
async def customer_post(app_id: str, body: MessageBody, user: dict = Depends(CUSTOMER)):
    async def run():
        return await service.post_message(await service.customer_app(user, app_id[:64]), "customer", body.body)
    return await call(run())
