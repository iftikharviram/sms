"""Speech-to-text for the VoiceInput dictation boxes.

A teacher holds the mic next to any text field (homework instructions, a
leave reason, a notice/circular, a student remark), speaks, and presses Stop.
The browser uploads the clip here, Faster-Whisper turns it into text, and the
frontend APPENDS the result to whatever was already in the box - it never
overwrites what the teacher typed first.

Design notes
------------
- The Whisper model is a lazy, thread-safe singleton: it loads on the first
  request (or in the background warm-up thread started at boot, so the very
  first dictation does not pay the model-load cost).
- Transcription runs synchronously inside the handler; FastAPI executes it
  on the threadpool, so the event loop stays free for the rest of the API.
- Clips arrive as webm/opus from MediaRecorder; PyAV (a faster-whisper
  dependency) decodes webm, ogg, wav, mp3 and friends natively - no ffmpeg
  binary needs to be installed on the machine.
"""

import os
import tempfile
import threading
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.core.config import settings
from app.core.deps import get_current_user
from app.models.user import User

router = APIRouter(prefix="/stt", tags=["Speech-to-Text"])

# What MediaRecorder produces in the browsers we support, plus common desktop
# formats so a pre-recorded clip can be posted too.
ALLOWED_AUDIO_EXTENSIONS = {
    ".webm",
    ".ogg",
    ".oga",
    ".opus",
    ".wav",
    ".mp3",
    ".m4a",
    ".mp4",
    ".aac",
    ".flac",
    ".mpeg",
}
# Fallback when the browser sends no filename (content-type based).
CONTENT_TYPE_SUFFIXES = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/opus": ".opus",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/aac": ".aac",
    "audio/flac": ".flac",
}

MAX_AUDIO_BYTES = settings.STT_MAX_AUDIO_MB * 1024 * 1024

_model = None
_model_lock = threading.Lock()


def _get_model():
    """Lazy, thread-safe singleton - load once, then reuse for every clip."""
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from faster_whisper import WhisperModel

                _model = WhisperModel(
                    settings.STT_MODEL_SIZE,
                    device=settings.STT_DEVICE,
                    compute_type=settings.STT_COMPUTE_TYPE,
                    cpu_threads=os.cpu_count() or 4,
                )
    return _model


def warm_up() -> None:
    """Called from a daemon thread at startup so the first dictation is fast.

    A failure (no network to fetch the model, missing wheel) is logged and
    swallowed: the endpoint reports it cleanly on the first real request
    instead of taking the whole server down.
    """
    if not settings.STT_ENABLED:
        return
    try:
        _get_model()
        print(f"  [stt] whisper '{settings.STT_MODEL_SIZE}' ready")
    except Exception as exc:  # pragma: no cover - environment dependent
        print(f"  [stt] model warm-up failed (transcribe will retry later): {exc}")


def _suffix_for(file: UploadFile) -> str:
    name = file.filename or ""
    suffix = Path(name).suffix.lower()
    if suffix in ALLOWED_AUDIO_EXTENSIONS:
        return suffix
    content_type = (file.content_type or "").split(";")[0].strip().lower()
    return CONTENT_TYPE_SUFFIXES.get(content_type, ".webm")


def _clip_too_large(size: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Audio clip must be smaller than {settings.STT_MAX_AUDIO_MB}MB",
    )


@router.post("/transcribe")
def transcribe(
    file: UploadFile = File(...),
    language: str | None = Form(None),
    current_user: User = Depends(get_current_user),
):
    """Turn one recorded clip into text.

    Body: multipart form with ``file`` (the audio) and an optional
    ``language`` (BCP-47, e.g. ``en``; the server default applies otherwise).

    Returns ``{"text", "language", "duration", "model"}``. ``text`` may be an
    empty string when the clip contained no intelligible speech - the caller
    decides how to tell the user.
    """
    if not settings.STT_ENABLED:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Speech-to-text is disabled on this server")

    content = file.file.read()
    if len(content) > MAX_AUDIO_BYTES:
        raise _clip_too_large(len(content))
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The audio clip is empty")

    suffix = _suffix_for(file)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(content)
            tmp_path = tmp.name

        try:
            model = _get_model()
        except Exception as exc:
            # Model download/load failed - a clear, retryable answer rather
            # than a stack trace leaking to the browser.
            print(f"  [stt] model unavailable: {exc}")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Speech recognition is warming up on the server - please try again in a moment",
            )

        try:
            lang = (language or settings.STT_LANGUAGE or "").strip() or None
            segments, info = model.transcribe(
                tmp_path,
                language=lang,
                # VAD drops silence so a slow speaker is not padded with
                # hallucinated words while they think.
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500},
                beam_size=5,
                condition_on_previous_text=False,
            )
            text = " ".join(part for part in (seg.text.strip() for seg in segments) if part).strip()
        except Exception as exc:
            print(f"  [stt] decode/recognise failed: {exc}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Could not read that audio clip - please record again",
            )

        return {
            "text": text,
            "language": getattr(info, "language", None),
            "duration": round(float(getattr(info, "duration", 0.0) or 0.0), 2),
            "model": settings.STT_MODEL_SIZE,
        }
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
