"""Pydantic v2 domain and API schemas for MemoryMesh."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class Claim(BaseModel):
    """Structured claim extracted from incoming text or JSON."""

    subject: str
    attribute: str
    value: Any
    value_text: str | None = None
    valid_from: datetime | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    source: str = "unknown"
    source_kind: Literal["monitoring", "config", "human", "chat", "document", "unknown"] = "unknown"
    raw_text: str = ""
    inferred_dependencies: list[dict[str, str]] = Field(default_factory=list)


class AdjudicationOutput(BaseModel):
    """Schema required from LLM conflict adjudication (Rule R8)."""

    action: Literal["REPLACE", "MODIFY", "COEXIST", "REJECT", "DISPUTED"]
    reason: str
    confidence: float = Field(ge=0.0, le=1.0)
    target_memory_id: str | None = None


class QueryIntent(BaseModel):
    """Structured representation of a natural-language user question."""

    entity: str | None = None
    attribute: str | None = None
    as_of: datetime | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    query_kind: Literal[
        "current_value",
        "as_of_value",
        "history",
        "stale",
        "disputed",
        "why",
        "general",
    ] = "current_value"


class HealthCounts(BaseModel):
    """Summary counts returned by /health."""

    entities: int = 0
    memories: int = 0
    current: int = 0
    historical: int = 0
    stale: int = 0
    disputed: int = 0
    rejected: int = 0
    sources: int = 0
    dependencies: int = 0
    contradictions: int = 0
    decisions: int = 0
    events: int = 0


class HealthResponse(BaseModel):
    """Response schema for GET /health."""

    status: Literal["ok"] = "ok"
    version: str
    llm_provider: str
    llm_model: str
    database: str
    counts: HealthCounts
