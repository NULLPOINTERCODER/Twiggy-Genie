from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.genie import run_genie_stream
from app.api.deps import get_current_user, require_profile
from app.database import get_db
from app.models.user import User
from app.schemas.commerce import ChatRequest

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("")
async def chat_stream(
    payload: ChatRequest,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> StreamingResponse:
    """Stream Genie AI responses and tool-call activity over Server-Sent Events (SSE)."""
    profile = require_profile(user)

    async def event_generator():
        try:
            async for evt in run_genie_stream(
                session,
                user.id,
                profile,
                payload.message,
                conversation_id=payload.conversation_id,
            ):
                event_name = evt["event"]
                data_json = json.dumps(evt["data"], default=str)
                yield f"event: {event_name}\ndata: {data_json}\n\n"
        except LookupError as exc:
            err = json.dumps({"message": str(exc), "code": "not_found"})
            yield f"event: error\ndata: {err}\n\n"
        except ValueError as exc:
            err = json.dumps({"message": str(exc), "code": "invalid_request"})
            yield f"event: error\ndata: {err}\n\n"
        except Exception as exc:
            err = json.dumps({"message": f"Chat error: {exc}", "code": "internal_error"})
            yield f"event: error\ndata: {err}\n\n"

    # Quick pre-check for obvious malformed conversation IDs
    if payload.conversation_id:
        import uuid

        try:
            uuid.UUID(payload.conversation_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid conversation_id UUID.") from exc

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
