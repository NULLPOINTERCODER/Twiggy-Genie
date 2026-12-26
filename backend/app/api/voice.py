from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from groq import AsyncGroq

from app.api.deps import get_current_user
from app.config import get_settings
from app.models.user import User

router = APIRouter(prefix="/api/voice", tags=["voice"])

MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB limit


@router.post("/transcribe")
async def transcribe_audio(
    file: Annotated[UploadFile, File(...)],
    _user: Annotated[User, Depends(get_current_user)],
) -> dict[str, str]:
    """Transcribe recorded user audio using Groq Whisper (whisper-large-v3-turbo)."""
    settings = get_settings()
    if not settings.groq_api_key:
        raise HTTPException(
            status_code=503,
            detail="GROQ_API_KEY is not configured for server-side voice transcription.",
        )

    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Audio file is empty.")
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Audio file exceeds 10 MB limit.")

    filename = file.filename or "voice.webm"
    client = AsyncGroq(api_key=settings.groq_api_key, timeout=settings.groq_timeout_seconds)
    try:
        resp = await client.audio.transcriptions.create(
            file=(filename, audio_bytes),
            model="whisper-large-v3-turbo",
            language="en",
            prompt="Indian food ordering query: paneer, biryani, pav bhaji, pani puri, dosa, jain, vegetarian, peanut, rupees.",
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Transcription failed: {exc}") from exc

    text = (getattr(resp, "text", None) or "").strip()
    return {"text": text}
