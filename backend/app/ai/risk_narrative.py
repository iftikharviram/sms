"""Grounded English narratives for student risk alerts.

The score and factors always come from actual records (see
``app.services.risk_prediction``). This module only *explains* those factors
in staff- and parent-friendly language. It must never invent facts, and every
summary is framed as a warning for human review - not a decision.

Failure policy: if Gemini is disabled, rate-limited or errors, a deterministic
template summary is returned instead. A scan never fails because of the model.
"""

from __future__ import annotations

import json
import re

from loguru import logger

from app.ai.guardrails import sanitize_text
from app.core.config import settings

_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)

DISCLAIMER_EN = "This is an AI-assisted warning for human review, not a final decision."


def _short_reasons(factors: list[dict], limit: int = 4) -> list[str]:
    return [str(f.get("detail") or f.get("label") or "") for f in factors[:limit] if f.get("detail") or f.get("label")]


def build_risk_summaries(student_name: str, factors: list[dict], *, use_ai: bool = True) -> tuple[str, bool]:
    """Return ``(summary_en, used_ai)`` for one alert's factors."""
    reasons = _short_reasons(factors)
    reasons_text = " ".join(reasons) if reasons else "Attendance and grade signals need a closer look."
    template = (
        f"{student_name} may need support: {reasons_text} "
        f"Please review the records and get in touch with the class teacher. {DISCLAIMER_EN}"
    )

    if not use_ai or not settings.AI_ENABLED:
        return template, False

    try:
        from langchain_core.messages import HumanMessage

        from app.ai.agent import build_llm, message_text

        prompt = f"""You write short support notes for school staff about a student risk alert.

Student: {student_name}
Risk factors computed from ACTUAL attendance and exam records (JSON):
{json.dumps(factors, ensure_ascii=False, default=str)[:4000]}

Write ONE short paragraph (2-3 sentences) in plain, supportive English.

Rules:
- Use ONLY the facts in the JSON factors. Never invent dates, numbers or reasons.
- Explain what was observed and suggest staff review (e.g. contact family, check wellbeing).
- Never diagnose the student, never predict outcomes, never blame.
- End with the human-review warning: "{DISCLAIMER_EN}"
- Output ONLY a JSON object like:
  {{"summary": "..."}}
"""
        llm = build_llm()
        response = llm.invoke([HumanMessage(content=prompt)], config={"timeout": settings.AI_REQUEST_TIMEOUT_SECONDS})
        text = message_text(response)
        payload = _parse_json(text)
        summary = sanitize_text(str(payload.get("summary") or "")).strip()
        if not summary:
            return template, False
        return summary, True
    except Exception:  # noqa: BLE001 - never break a scan on narrative failure
        logger.exception("risk narrative model call failed; using template")
        return template, False


def _parse_json(text: str) -> dict:
    """Best-effort JSON object extraction (```json fences, leading prose)."""
    candidates = [m.group(1) for m in _FENCE.finditer(text)]
    start = text.find("{")
    if start != -1:
        candidates.append(text[start : text.rfind("}") + 1])
    for candidate in candidates:
        try:
            data = json.loads(candidate)
            if isinstance(data, dict):
                return data
        except Exception:  # noqa: BLE001
            continue
    return {}
