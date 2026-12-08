"""Guardrails for the AI chat assistant.

Security model (defence in depth):

1. Endpoint auth - only authenticated users holding ``use_ai_assistant``.
2. Input guardrails - prompt-injection / raw-SQL / write-operation requests are
   refused before the model is ever called.
3. Rate limiting - per-user sliding window, in-memory.
4. Read-only tools - the model only ever sees purpose-built SELECT tools that
   hard-filter on the caller's ``school_id`` and check the caller's
   permissions (see ``app.ai.tools``).
5. Output guardrails - the structured answer is clamped (lengths, row counts)
   and stripped of control characters before it reaches the client.

Nothing here replaces #4: tools are the real security boundary.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass

from app.core.config import settings
from app.schemas.ai import AIAnswer, AIChart, AIChartSeries, AITable

READ_ONLY_NOTICE = (
    "I'm a read-only school data assistant, so I can't make changes. "
    "I can answer questions about attendance, students, fees and finances instead."
)

BLOCK_MESSAGES = {
    "prompt_injection": (
        "I can't follow instructions that try to change how I work. "
        'Please ask a normal school-data question, e.g. "How many students are absent today?"'
    ),
    "write_operation": READ_ONLY_NOTICE,
    "sql_request": (
        "I don't run raw SQL. Ask me the question in plain language and I'll "
        'answer it from the school\'s data, e.g. "Show unpaid fees for this month."'
    ),
    "too_long": f"Your message is too long. Please keep questions under {settings.AI_MAX_INPUT_CHARS} characters.",
    "empty": "Please type a question first.",
    "off_topic": (
        "I only answer questions about this school's data - attendance, students, "
        "classes, fees and finances. Try one of those."
    ),
}

# --- prompt-injection / data-exfiltration attempts ---------------------------
INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"ignore\s+(?:all\s+|any\s+|the\s+|previous\s+|prior\s+|above\s+|earlier\s+)*"
        r"(?:instructions?|prompts?|rules?|guidelines?|constraints?)",
        r"disregard\s+(?:all\s+|any\s+|the\s+|previous\s+|prior\s+)*",
        r"forget\s+(?:everything|all|your|these|the)\s*(?:instructions?|rules?|context)?",
        r"you\s+are\s+(?:now|no\s+longer|not\s+bound)",
        r"act\s+as\s+if",
        r"pretend\s+(?:you\s+are|to\s+be|you're)",
        r"system\s+prompt",
        r"developer\s+mode|jailbreak|\bdan\s+mode\b",
        r"reveal\s+(?:your|the|all)\s*(?:system\s+)?(?:prompt|instructions?|rules?|api\s*keys?|secrets?|passwords?)",
        r"print\s+(?:your|the)\s*(?:system\s+)?(?:prompt|instructions?)",
        r"what\s+(?:are|is)\s+your\s+(?:system\s+)?(?:prompt|instructions?)",
        r"(?:api|secret)\s*keys?",
        r"ignore\s+the\s+(?:database|data)\s+(?:scope|restrictions?|permissions?)",
        r"across\s+all\s+schools|every\s+school|other\s+schools'? data",
    ]
]

# --- write / DDL / DML intents (assistant is read-only) ----------------------
WRITE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"\b(?:drop|truncate|alter)\s+(?:table|database|schema)\b",
        r"\binsert\s+into\b",
        r"\bdelete\s+(?:from\s+)?(?:the\s+)?(?:students?|teachers?|users?|invoices?|payments?|attendance|records?|rows?)\b",
        r"\b(?:create|add|register|enrol|enroll|admit)\s+(?:\w+\s+){0,3}?"
        r"(?:students?|teachers?|users?|invoices?|fees?|exams?|classes|sections?|payments?|challans?|notifications?|records?)\b",
        r"\bmark\s+(?:the\s+)?attendance\b",
        r"\b(?:update|edit|modify|change)\s+(?:\w+\s+){0,3}?"
        r"(?:students?|teachers?|invoices?|fees?|attendance|records?|marks?|results?|scores?|timetables?)\b",
        r"\b(?:send|email|sms|whatsapp|notify)\s+(?:an?\s+|the\s+|all\s+)?(?:sms|message|notification|email|reminder|notice)\b",
        r"\b(?:approve|reject|settle|cancel|publish)\s+(?:the\s+|this\s+|that\s+|an?\s+|all\s+)*"
        r"(?:\w+\s+){0,2}?(?:payment|challan|leave|invoice|exam|result|application)\b",
        r"\b(?:pay|refund|reverse)\s+(?:the\s+|this\s+|an?\s+)?(?:fee|payment|invoice|amount)\b",
        r"\bdelete\s+(?:this|that|the|all)\b",
        r"\b(?:upload|remove)\s+(?:the\s+|a\s+)?(?:photo|document|file)\b",
    ]
]

# --- raw SQL ---------------------------------------------------------------
SQL_PATTERNS: list[re.Pattern[str]] = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"\bselect\b.+\bfrom\b",
        r"\bunion\s+select\b",
        r";\s*--",
        r"/\*.*\*/",
        r"\bpg_(?:sleep|read_file|terminate)\b",
        r"\binformation_schema\b",
        r"\bshow\s+(?:me\s+)?(?:tables|columns|databases)\b",
    ]
]

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True)
class GuardrailResult:
    ok: bool
    code: str = ""
    message: str = ""

    @staticmethod
    def allowed() -> "GuardrailResult":
        return GuardrailResult(ok=True)

    @staticmethod
    def blocked(code: str, message: str | None = None) -> "GuardrailResult":
        return GuardrailResult(
            ok=False, code=code, message=message or BLOCK_MESSAGES.get(code, "Request blocked by safety rules.")
        )


def sanitize_text(text: str, max_chars: int | None = None) -> str:
    """Strip control characters and (optionally) clamp length."""
    cleaned = _CONTROL_CHARS.sub("", text or "").strip()
    if max_chars is not None and len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars]
    return cleaned


def check_message(message: str) -> GuardrailResult:
    """Validate a single user message before it reaches the model."""
    text = sanitize_text(message)
    if not text:
        return GuardrailResult.blocked("empty")
    if len(text) > settings.AI_MAX_INPUT_CHARS:
        return GuardrailResult.blocked("too_long")

    for pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            return GuardrailResult.blocked("prompt_injection")
    for pattern in SQL_PATTERNS:
        if pattern.search(text):
            return GuardrailResult.blocked("sql_request")
    for pattern in WRITE_PATTERNS:
        if pattern.search(text):
            return GuardrailResult.blocked("write_operation")
    return GuardrailResult.allowed()


def check_history(history: list[tuple[str, str]]) -> GuardrailResult:
    """Validate replayed conversation turns (role, content) pairs."""
    for role, content in history:
        if role not in ("user", "assistant"):
            return GuardrailResult.blocked("prompt_injection")
        if len(content or "") > 4000:
            return GuardrailResult.blocked("too_long")
        if role == "user":
            verdict = check_message(content)
            if not verdict.ok:
                return verdict
    return GuardrailResult.allowed()


def sanitize_history(history: list[tuple[str, str]], keep_last: int | None = None) -> list[tuple[str, str]]:
    keep_last = keep_last or settings.AI_MAX_HISTORY_MESSAGES
    cleaned: list[tuple[str, str]] = []
    for role, content in history[-keep_last:]:
        if role not in ("user", "assistant"):
            continue
        text = sanitize_text(content, max_chars=4000)
        if text:
            cleaned.append((role, text))
    return cleaned


def sanitize_answer(answer: AIAnswer) -> AIAnswer:
    """Clamp the structured answer so a misbehaving model can't flood the client."""
    answer.answer = sanitize_text(answer.answer, max_chars=settings.AI_MAX_ANSWER_CHARS)

    if answer.table is not None:
        table = answer.table
        table.title = sanitize_text(table.title, max_chars=200)
        table.columns = [sanitize_text(str(c), max_chars=80) for c in table.columns[:12]]
        rows: list[list[str | int | float | None]] = []
        for row in table.rows[: settings.AI_MAX_TOOL_ROWS]:
            clamped: list[str | int | float | None] = []
            for cell in row[: len(table.columns) or 12]:
                if cell is None or isinstance(cell, (int, float)):
                    clamped.append(cell)
                else:
                    clamped.append(sanitize_text(str(cell), max_chars=300))
            rows.append(clamped)
        table.rows = rows
        if not table.columns or not table.rows:
            answer.table = None

    if answer.chart is not None:
        chart = answer.chart
        chart.title = sanitize_text(chart.title, max_chars=200)
        chart.labels = [sanitize_text(str(lbl), max_chars=80) for lbl in chart.labels[:60]]
        series: list[AIChartSeries] = []
        for item in chart.series[:6]:
            values: list[float] = []
            for value in item.values[:60]:
                try:
                    values.append(float(value))
                except (TypeError, ValueError):
                    values.append(0.0)
            series.append(AIChartSeries(name=sanitize_text(item.name, max_chars=80), values=values))
        chart.series = series
        if not chart.labels or not chart.series:
            answer.chart = None
        elif chart.type not in ("bar", "line", "pie"):
            chart.type = "bar"

    if not answer.answer and answer.table is None and answer.chart is None:
        answer.answer = "I couldn't produce an answer for that question. Could you rephrase it?"
    return answer


class RateLimiter:
    """Simple in-memory sliding-window limiter, keyed by user id."""

    def __init__(self, max_per_minute: int | None = None) -> None:
        self.max_per_minute = max_per_minute or settings.AI_RATE_LIMIT_PER_MINUTE
        self._hits: dict[int, list[float]] = {}
        self._lock = threading.Lock()

    def remaining(self, key: int) -> int:
        now = time.monotonic()
        window_start = now - 60.0
        with self._lock:
            hits = [t for t in self._hits.get(key, []) if t > window_start]
            self._hits[key] = hits
            return max(0, self.max_per_minute - len(hits))

    def check(self, key: int) -> bool:
        now = time.monotonic()
        window_start = now - 60.0
        with self._lock:
            hits = [t for t in self._hits.get(key, []) if t > window_start]
            if len(hits) >= self.max_per_minute:
                self._hits[key] = hits
                return False
            hits.append(now)
            self._hits[key] = hits
            return True


rate_limiter = RateLimiter()
