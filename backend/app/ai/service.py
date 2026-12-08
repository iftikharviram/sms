"""Orchestrates one AI-assistant request: guardrails -> tools -> agent -> output.

The flow for a single question:

    client -> /api/v1/ai/chat
           -> rate limit + input guardrails (block injection / write intent / SQL)
           -> build the read-only tools this user may use (RBAC + tenant scoped)
           -> LangChain tool-calling agent on Google Gemini
           -> output guardrails (clamped structured answer)
           -> client
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.ai.agent import AgentRunResult, run_agent, transcribe_audio
from app.ai.guardrails import GuardrailResult, check_history, check_message, rate_limiter, sanitize_history
from app.ai.tools import TOOL_PERMISSIONS, ToolContext, build_tools
from app.core.config import settings
from app.models.user import User
from app.schemas.ai import AICapabilitiesResponse, AIChatResponse, AISuggestion

SUGGESTIONS: list[AISuggestion] = [
    AISuggestion(label="Absentees today", prompt="How many students are absent today?"),
    AISuggestion(label="Lowest attendance", prompt="Which classes have the lowest attendance?"),
    AISuggestion(label="Unpaid fees", prompt="Show unpaid fees for this month."),
    AISuggestion(label="Income & expenses", prompt="What was our total income and expense last month?"),
    AISuggestion(label="Fee collection", prompt="How much fee did we collect this month?"),
    AISuggestion(label="Student strength", prompt="How many active students do we have in each class?"),
]


class AIRateLimitError(Exception):
    """Too many assistant requests in the current window."""


class AIGuardrailError(Exception):
    """A guardrail refused the request."""

    def __init__(self, verdict: GuardrailResult) -> None:
        super().__init__(verdict.message)
        self.verdict = verdict


class AIDisabledError(Exception):
    """The assistant is switched off in configuration."""


def user_permissions(user: User) -> set[str]:
    if user.is_superuser:
        return set(TOOL_PERMISSIONS.values()) | {"use_ai_assistant"}
    return user.all_permissions


def capabilities(user: User) -> AICapabilitiesResponse:
    permissions = user_permissions(user)
    allowed = [name for name, perm in TOOL_PERMISSIONS.items() if perm in permissions]
    return AICapabilitiesResponse(
        enabled=settings.AI_ENABLED,
        model=settings.GOOGLE_GEMINI_MODEL,
        suggestions=SUGGESTIONS,
        allowed_tools=allowed,
        read_only=True,
        voice_input_supported=True,
    )


@dataclass
class AssistantService:
    db: Session
    user: User

    def _guard(self, message: str, history: list[tuple[str, str]]) -> None:
        if not settings.AI_ENABLED:
            raise AIDisabledError()
        if not rate_limiter.check(self.user.id):
            raise AIRateLimitError()
        verdict = check_history(history)
        if not verdict.ok:
            raise AIGuardrailError(verdict)
        verdict = check_message(message)
        if not verdict.ok:
            raise AIGuardrailError(verdict)

    def chat(
        self,
        message: str,
        history: list[tuple[str, str]] | None = None,
        conversation_id: str | None = None,
        transcript: str | None = None,
    ) -> AIChatResponse:
        history = sanitize_history(history or [])
        self._guard(message, history)

        if self.user.school_id is None:
            raise AIGuardrailError(
                GuardrailResult.blocked(
                    "no_school",
                    "Your account is not linked to a school, so I can't look up any data for you. "
                    "The assistant only answers questions about one school at a time.",
                )
            )

        permissions = user_permissions(self.user)
        tools = build_tools(ToolContext(db=self.db, school_id=self.user.school_id, permissions=permissions))
        if not tools:
            return AIChatResponse(
                conversation_id=conversation_id or uuid.uuid4().hex,
                answer=(
                    "You don't have permission to view school data yet, so I can't answer questions. "
                    "Please ask an administrator to grant you the relevant view permissions."
                ),
                transcript=transcript,
                blocked=True,
                model=settings.GOOGLE_GEMINI_MODEL,
            )

        result: AgentRunResult = run_agent(message=message, history=history, tools=tools, user=self.user)
        return AIChatResponse(
            conversation_id=conversation_id or uuid.uuid4().hex,
            answer=result.answer.answer,
            transcript=transcript,
            table=result.answer.table,
            chart=result.answer.chart,
            tools_used=result.tools_used,
            blocked=False,
            model=settings.GOOGLE_GEMINI_MODEL,
            duration_ms=result.duration_ms,
        )

    def transcribe(self, audio_bytes: bytes, mime_type: str) -> str:
        if not settings.AI_ENABLED:
            raise AIDisabledError()
        if not rate_limiter.check(self.user.id):
            raise AIRateLimitError()
        if not audio_bytes:
            raise AIGuardrailError(GuardrailResult.blocked("empty", "The audio file is empty."))
        text = transcribe_audio(audio_bytes, mime_type)
        if not text or text.upper() == "UNINTELLIGIBLE":
            raise AIGuardrailError(
                GuardrailResult.blocked(
                    "bad_audio",
                    "I couldn't understand that audio. Please try speaking again, or type your question.",
                )
            )
        return text
