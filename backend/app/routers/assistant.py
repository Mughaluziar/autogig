"""POST /api/assistant/chat: AI help for signed-in users only. Guests get scripted onboarding in the browser and never
reach a provider. See app/assistant.py for what is sent and how usage is capped."""
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import assistant
from ..auth import current_user, is_unproven

log = logging.getLogger("autopilot.assistant")
router = APIRouter(tags=["assistant"])


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatBody(BaseModel):
    section: str = Field("other", max_length=32)
    messages: list[Turn] = Field(min_length=1, max_length=20)


@router.get("/assistant/status")
async def status(user: dict = Depends(current_user)):
    return {"available": assistant.configuration() is not None}


@router.post("/assistant/chat")
async def chat(body: ChatBody, request: Request, user: dict = Depends(current_user)):
    # current_user already refuses anyone who has not accepted the current Terms and Privacy Policy.
    if body.messages[-1].role != "user":
        raise HTTPException(422, "The last message must be yours.")
    if assistant.configuration() is None:
        raise HTTPException(503, "AutoBot chat isn't switched on yet.")
    try:
        refusal = await assistant.reserve(user["id"], is_unproven(request.state.account))
    except Exception:
        log.exception("Assistant usage store unavailable")
        raise HTTPException(503, "AutoBot is unavailable right now.")
    if refusal:
        raise HTTPException(429, refusal)
    reply = await assistant.complete(body.section, [(t.role, t.content) for t in body.messages],
                                     assistant.private_terms(request.state.account))
    if not reply:
        raise HTTPException(502, "AutoBot couldn't answer. Please try again.")
    return {"reply": reply}
