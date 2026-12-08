"""LangChain agent runner for the school AI assistant.

Uses ``langchain.agents.create_agent`` (tool-calling agent) on top of Google
Gemini, with a Pydantic ``response_format`` so the final answer is structured
(answer / table / chart). Falls back to parsing the raw model text when the
provider returns something unstructured.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool
from langchain_google_genai import ChatGoogleGenerativeAI
from loguru import logger

from app.ai.guardrails import sanitize_answer
from app.ai.prompts import build_system_prompt
from app.core.config import settings
from app.schemas.ai import AIAnswer

_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


@dataclass
class AgentRunResult:
    answer: AIAnswer
    tools_used: list[str] = field(default_factory=list)
    duration_ms: int = 0


def build_llm() -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model=settings.GOOGLE_GEMINI_MODEL,
        google_api_key=settings.GOOGLE_API_KEY,
        timeout=settings.AI_REQUEST_TIMEOUT_SECONDS,
        max_retries=1,
    )


def message_text(message: BaseMessage) -> str:
    """Extract plain text from a message whose content may be a list of blocks."""
    content = message.content
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") in (None, "text"):
                parts.append(str(block.get("text", "")))
            elif hasattr(block, "text"):
                parts.append(str(block.text))
        return "\n".join(p for p in parts if p).strip()
    return str(content or "").strip()


def _history_messages(history: list[tuple[str, str]]) -> list[BaseMessage]:
    messages: list[BaseMessage] = []
    for role, content in history:
        if role == "user":
            messages.append(HumanMessage(content=content))
        elif role == "assistant":
            messages.append(AIMessage(content=content))
    return messages


def _parse_structured_text(text: str) -> AIAnswer | None:
    """Best-effort JSON -> AIAnswer (handles ```json fences and leading prose)."""
    if not text:
        return None
    candidates = [m.group(1) for m in _FENCE.finditer(text)]
    start = text.find("{")
    if start != -1:
        candidates.append(text[start : text.rfind("}") + 1])
    for candidate in candidates:
        try:
            return AIAnswer.model_validate(json.loads(candidate))
        except Exception:
            continue
    return None


def run_agent(
    *,
    message: str,
    history: list[tuple[str, str]],
    tools: list[BaseTool],
    user,
) -> AgentRunResult:
    """Run one assistant turn and return a sanitized structured answer."""
    started = time.monotonic()
    system_prompt = build_system_prompt(user)
    llm = build_llm()
    agent = create_agent(
        llm,
        tools,
        system_prompt=system_prompt,
        response_format=AIAnswer,
        middleware=[
            ToolCallLimitMiddleware(
                run_limit=settings.AI_MAX_TOOL_CALLS_PER_RUN,
                exit_behavior="end",
            )
        ],
    )
    input_messages = _history_messages(history) + [HumanMessage(content=message)]

    tools_used: list[str] = []
    answer: AIAnswer | None = None

    try:
        result = agent.invoke({"messages": input_messages})
        tools_used = [m.name for m in result.get("messages", []) if isinstance(m, ToolMessage) and m.name]
        structured = result.get("structured_response")
        if isinstance(structured, AIAnswer):
            answer = structured
        else:
            last_ai = [m for m in result.get("messages", []) if isinstance(m, AIMessage)]
            text = message_text(last_ai[-1]) if last_ai else ""
            answer = _parse_structured_text(text) or AIAnswer(answer=text)
    except Exception:
        # Structured-output failures (or transient provider errors) should not
        # leak stack traces - fall back to a plain conversation answer.
        logger.exception("AI agent run failed")
        answer = AIAnswer(
            answer=(
                "I couldn't complete that request right now. Please try again in a moment, "
                "or ask the question in a slightly different way."
            )
        )

    duration_ms = int((time.monotonic() - started) * 1000)
    seen: list[str] = []
    for name in tools_used:
        if name and name not in seen:
            seen.append(name)
    return AgentRunResult(answer=sanitize_answer(answer), tools_used=seen, duration_ms=duration_ms)


def transcribe_audio(audio_bytes: bytes, mime_type: str, timeout_seconds: int | None = None) -> str:
    """Speech -> text using Gemini's native audio understanding."""
    import base64

    from langchain_core.messages import HumanMessage

    llm = build_llm()
    message = HumanMessage(
        content=[
            {
                "type": "text",
                "text": (
                    "Transcribe this audio exactly as spoken. Output only the transcript text, "
                    "no commentary, no quotation marks, no timestamps. If the audio is silent or "
                    "unintelligible, output exactly: UNINTELLIGIBLE"
                ),
            },
            {
                "type": "media",
                "mime_type": mime_type,
                "data": base64.b64encode(audio_bytes).decode("ascii"),
            },
        ]
    )
    response = llm.invoke([message], config={"timeout": timeout_seconds or settings.AI_REQUEST_TIMEOUT_SECONDS})
    return message_text(response).strip()
