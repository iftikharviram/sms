"""Schemas for the AI chat assistant API."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field


class AITable(BaseModel):
    """A small result table the frontend can render next to the answer."""

    title: str = ""
    columns: list[str] = Field(default_factory=list)
    rows: list[list[str | int | float | None]] = Field(default_factory=list)


class AIChartSeries(BaseModel):
    name: str
    values: list[float] = Field(default_factory=list)


class AIChart(BaseModel):
    """A minimal chart spec (bar / line / pie) rendered client-side with Recharts."""

    type: Literal["bar", "line", "pie"] = "bar"
    title: str = ""
    labels: list[str] = Field(default_factory=list)
    series: list[AIChartSeries] = Field(default_factory=list)


class AIAnswer(BaseModel):
    """Structured answer the model must produce for every question."""

    answer: str = Field(description="Clear, concise answer in plain language for the school admin.")
    table: AITable | None = Field(default=None, description="Fill when a table makes the answer clearer.")
    chart: AIChart | None = Field(default=None, description="Fill when a chart makes the answer clearer.")


class AIChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class AIChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = Field(default=None, max_length=64)
    history: list[AIChatMessage] = Field(default_factory=list, max_length=20)


class AIChatResponse(BaseModel):
    conversation_id: str
    answer: str
    transcript: str | None = None
    table: AITable | None = None
    chart: AIChart | None = None
    tools_used: list[str] = Field(default_factory=list)
    blocked: bool = False
    model: str = ""
    duration_ms: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AISuggestion(BaseModel):
    label: str
    prompt: str


class AICapabilitiesResponse(BaseModel):
    enabled: bool
    model: str
    suggestions: list[AISuggestion]
    allowed_tools: list[str]
    read_only: bool = True
    voice_input_supported: bool = True
