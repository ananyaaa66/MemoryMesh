"""Pydantic v2 domain and API schemas for MemoryMesh."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

SourceKindLiteral = Literal["monitoring", "config", "human", "chat", "document", "unknown"]
MemoryStatusLiteral = Literal["current", "historical", "disputed", "stale", "rejected"]
DecisionActionLiteral = Literal["CREATE", "REPLACE", "MODIFY", "COEXIST", "REJECT", "DISPUTED"]


class InferredDependencySpec(BaseModel):
    """Dependency hint extracted from incoming text."""

    target_subject: str
    target_attribute: str = "version"
    target_value: str | None = None
    kind: Literal["requires", "derived_from", "affects"] = "requires"


class Claim(BaseModel):
    """Structured claim extracted from incoming text or JSON."""

    subject: str
    attribute: str
    value: Any
    value_text: str | None = None
    valid_from: datetime | None = None
    valid_from_explicit: bool = False
    context: dict[str, Any] = Field(default_factory=dict)
    source: str = "unknown"
    source_kind: SourceKindLiteral = "unknown"
    raw_text: str = ""
    inferred_dependencies: list[InferredDependencySpec] = Field(default_factory=list)


class ClaimExtractionOutput(BaseModel):
    """LLM-extracted structured claim schema."""

    subject: str
    attribute: str
    value: Any
    context: dict[str, Any] = Field(default_factory=dict)
    valid_from: datetime | None = None
    inferred_dependencies: list[InferredDependencySpec] = Field(default_factory=list)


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
    known_at: datetime | None = None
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


class IngestRequest(BaseModel):
    """Request payload for POST /ingest."""

    text: str | None = None
    claim: dict[str, Any] | None = None
    source: str = "unknown"
    source_kind: SourceKindLiteral | None = None
    source_trust: float | None = Field(default=None, ge=0.0, le=1.0)
    context: dict[str, Any] = Field(default_factory=dict)
    observed_at: datetime | None = None
    valid_from: datetime | None = None


class MemorySummary(BaseModel):
    """Compact serialized memory representation."""

    id: str
    entity_id: str
    entity_name: str
    attribute: str
    value: Any
    value_text: str
    status: MemoryStatusLiteral
    confidence: float
    confidence_breakdown: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)
    valid_from: datetime
    valid_to: datetime | None = None
    recorded_at: datetime
    superseded_at: datetime | None = None
    source_id: str
    source_name: str
    source_kind: str
    source_trust: float
    supersedes_id: str | None = None
    decision_id: str | None = None
    stale_reason: str | None = None


class DecisionSummary(BaseModel):
    """Serialized explainable decision."""

    id: str
    action: DecisionActionLiteral
    reason: str
    rule_id: str
    rule_path: Literal["rule", "llm"]
    score_breakdown: dict[str, Any] = Field(default_factory=dict)
    rule_trace: list[dict[str, Any]] = Field(default_factory=list)
    target_memory_id: str | None = None
    created_at: datetime


class IngestResponse(BaseModel):
    """Response returned after ingesting a fact."""

    claim: Claim
    decision: DecisionSummary
    primary_memory: MemorySummary | None = None
    affected_memories: list[MemorySummary] = Field(default_factory=list)
    stale_memories: list[MemorySummary] = Field(default_factory=list)
    inferred_dependencies_created: list[str] = Field(default_factory=list)


class QueryRequest(BaseModel):
    """Request payload for POST /query."""

    question: str
    as_of: datetime | None = None
    known_at: datetime | None = None
    context: dict[str, Any] = Field(default_factory=dict)


class WhyChainItem(BaseModel):
    """Explanation step linking a memory to its provenance and creating decision."""

    memory_id: str
    entity_name: str
    attribute: str
    value_text: str
    source_name: str
    source_trust: float
    decision_id: str | None = None
    action: str | None = None
    rule_id: str | None = None
    rule_path: str | None = None
    reason: str | None = None


class QueryResponse(BaseModel):
    """Answer, supporting memories, warnings, and provenance chain returned by POST /query."""

    question: str
    intent: QueryIntent
    answer: str
    supporting_memory_ids: list[str] = Field(default_factory=list)
    supporting_memories: list[MemorySummary] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    why_chain: list[WhyChainItem] = Field(default_factory=list)
    retrieval_method: Literal["exact", "hybrid_semantic", "status_filter"] = "exact"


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
