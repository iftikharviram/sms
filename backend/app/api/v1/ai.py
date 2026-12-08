"""AI chat assistant API (read-only).

Endpoints:
    GET  /api/v1/ai/capabilities - model info + starter prompts + allowed tools
    POST /api/v1/ai/chat         - ask a question (text)
    POST /api/v1/ai/voice        - upload audio, transcribe + answer

Access requires the ``use_ai_assistant`` permission (granted to the Admin /
school-admin role).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from loguru import logger
from sqlalchemy.orm import Session

from app.ai.guardrails import rate_limiter
from app.ai.service import AIDisabledError, AIGuardrailError, AIRateLimitError, AssistantService, capabilities
from app.core.config import settings
from app.core.database import get_db
from app.core.deps import require_permission
from app.models.user import User
from app.schemas.ai import AICapabilitiesResponse, AIChatRequest, AIChatResponse

router = APIRouter(prefix="/ai", tags=["AI Assistant"])

ALLOWED_AUDIO_TYPES = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mp4": ".m4a",
    "audio/aac": ".aac",
}
MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB


def _service(db: Session, user: User) -> AssistantService:
    return AssistantService(db=db, user=user)


@router.get("/capabilities", response_model=AICapabilitiesResponse)
def ai_capabilities(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("use_ai_assistant")),
):
    """What the assistant can do for this user (starter prompts, allowed tools)."""
    return capabilities(current_user)


@router.post("/chat", response_model=AIChatResponse)
def ai_chat(
    payload: AIChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("use_ai_assistant")),
):
    """Ask the assistant a school-data question (read-only)."""
    service = _service(db, current_user)
    try:
        return service.chat(
            message=payload.message,
            history=[(m.role, m.content) for m in payload.history],
            conversation_id=payload.conversation_id,
        )
    except AIDisabledError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="The AI assistant is currently disabled."
        ) from exc
    except AIRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many questions right now. Please wait a moment and try again.",
        ) from exc
    except AIGuardrailError as exc:
        return AIChatResponse(
            conversation_id=payload.conversation_id or "blocked",
            answer=exc.verdict.message,
            blocked=True,
            model=settings.GOOGLE_GEMINI_MODEL,
        )


@router.post("/voice", response_model=AIChatResponse)
async def ai_voice(
    file: UploadFile = File(..., description="Recorded question as audio (webm/ogg/wav/mp3/m4a)"),
    conversation_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("use_ai_assistant")),
):
    """Upload a voice question: Gemini transcribes it, then the same assistant flow runs."""
    mime = (file.content_type or "").split(";")[0].strip().lower()
    if mime not in ALLOWED_AUDIO_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported audio type '{mime}'. Use one of: {', '.join(sorted(ALLOWED_AUDIO_TYPES))}.",
        )
    audio = await file.read()
    if not audio:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The uploaded audio file is empty.")
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Audio file is too large (max 10 MB)."
        )

    service = _service(db, current_user)
    try:
        transcript = service.transcribe(audio, mime)
        return service.chat(
            message=transcript,
            conversation_id=conversation_id,
            transcript=transcript,
        )
    except AIDisabledError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="The AI assistant is currently disabled."
        ) from exc
    except AIRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests right now. Please wait a moment and try again.",
        ) from exc
    except AIGuardrailError as exc:
        return AIChatResponse(
            conversation_id=conversation_id or "blocked",
            answer=exc.verdict.message,
            blocked=True,
            model=settings.GOOGLE_GEMINI_MODEL,
        )
    except Exception as exc:  # transcription/network failure
        logger.exception("AI voice transcription failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="I couldn't process that audio. Please try again, or type your question instead.",
        ) from exc


@router.get("/rate-limit")
def ai_rate_limit(current_user: User = Depends(require_permission("use_ai_assistant"))):
    """Remaining questions in the current minute window (used by the UI)."""
    return {
        "limit_per_minute": settings.AI_RATE_LIMIT_PER_MINUTE,
        "remaining": rate_limiter.remaining(current_user.id),
    }
