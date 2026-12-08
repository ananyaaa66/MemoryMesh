"""SQLAlchemy ORM models and domain constants for MemoryMesh."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def new_id(prefix: str = "") -> str:
    """Generate a compact unique identifier with an optional prefix."""
    token = uuid.uuid4().hex[:12]
    return f"{prefix}_{token}" if prefix else token


class MemoryStatus(StrEnum):
    """Lifecycle status of a stored memory."""

    CURRENT = "current"
    HISTORICAL = "historical"
    DISPUTED = "disputed"
    STALE = "stale"
    REJECTED = "rejected"


class SourceKind(StrEnum):
    """Allowed provenance source categories."""

    MONITORING = "monitoring"
    CONFIG = "config"
    HUMAN = "human"
    CHAT = "chat"
    DOCUMENT = "document"
    UNKNOWN = "unknown"


class DependencyKind(StrEnum):
    """Directed dependency relationship types between memories."""

    REQUIRES = "requires"
    DERIVED_FROM = "derived_from"
    AFFECTS = "affects"


class DependencyStatus(StrEnum):
    """Verification status for explicit vs inferred dependency edges."""

    CONFIRMED = "confirmed"
    INFERRED = "inferred"
    DISMISSED = "dismissed"


class DecisionAction(StrEnum):
    """Supported conflict resolution actions."""

    CREATE = "CREATE"
    REPLACE = "REPLACE"
    MODIFY = "MODIFY"
    COEXIST = "COEXIST"
    REJECT = "REJECT"
    DISPUTED = "DISPUTED"


class RulePath(StrEnum):
    """Indicates whether deterministic rules or the LLM decided an outcome."""

    RULE = "rule"
    LLM = "llm"


SOURCE_TRUST_DEFAULTS: dict[str, float] = {
    SourceKind.MONITORING: 0.95,
    SourceKind.CONFIG: 0.95,
    SourceKind.DOCUMENT: 0.85,
    SourceKind.HUMAN: 0.75,
    SourceKind.CHAT: 0.55,
    SourceKind.UNKNOWN: 0.40,
}


class Base(DeclarativeBase):
    """Declarative base for all MemoryMesh SQLite tables."""


class Entity(Base):
    """Canonical entity referenced by memories (e.g., server, service, database)."""

    __tablename__ = "entities"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("ent"))
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(64), nullable=False, default="concept")
    aliases: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    memories: Mapped[list[Memory]] = relationship("Memory", back_populates="entity", cascade="all, delete-orphan")


class Source(Base):
    """Origin of a claim with a baseline trust score."""

    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("src"))
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default=SourceKind.UNKNOWN)
    trust: Mapped[float] = mapped_column(Float, nullable=False, default=0.40)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    memories: Mapped[list[Memory]] = relationship("Memory", back_populates="source")


class Decision(Base):
    """Explainable decision record produced during fact ingestion."""

    __tablename__ = "decisions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("dec"))
    incoming_claim: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    rule_id: Mapped[str] = mapped_column(String(16), nullable=False, default="R0")
    rule_path: Mapped[str] = mapped_column(String(16), nullable=False, default=RulePath.RULE)
    score_breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    rule_trace: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    llm_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    llm_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_memory_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class Memory(Base):
    """Bi-temporal memory node tied to an entity, attribute, value, context, and source."""

    __tablename__ = "memories"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("mem"))
    entity_id: Mapped[str] = mapped_column(String(64), ForeignKey("entities.id"), nullable=False, index=True)
    attribute: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    value: Mapped[Any] = mapped_column(JSON, nullable=False)
    value_text: Mapped[str] = mapped_column(String(1024), nullable=False, index=True)

    # Real-world validity window
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)

    # System knowledge time window
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)

    status: Mapped[str] = mapped_column(String(32), nullable=False, default=MemoryStatus.CURRENT, index=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.75)
    confidence_breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    context: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    source_id: Mapped[str] = mapped_column(String(64), ForeignKey("sources.id"), nullable=False)
    supersedes_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("memories.id"), nullable=True)
    decision_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("decisions.id"), nullable=True)
    stale_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    entity: Mapped[Entity] = relationship("Entity", back_populates="memories")
    source: Mapped[Source] = relationship("Source", back_populates="memories")
    decision: Mapped[Decision | None] = relationship("Decision")
    supersedes: Mapped[Memory | None] = relationship("Memory", remote_side=[id])


class Dependency(Base):
    """Directed edge meaning `to_memory` depends on `from_memory`."""

    __tablename__ = "dependencies"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("dep"))
    from_memory_id: Mapped[str] = mapped_column(String(64), ForeignKey("memories.id"), nullable=False, index=True)
    to_memory_id: Mapped[str] = mapped_column(String(64), ForeignKey("memories.id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default=DependencyKind.REQUIRES)
    strength: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    inferred: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default=DependencyStatus.CONFIRMED)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class Contradiction(Base):
    """Tracks conflicting memories surfaced as DISPUTED or resolved later."""

    __tablename__ = "contradictions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("ctr"))
    memory_a: Mapped[str] = mapped_column(String(64), ForeignKey("memories.id"), nullable=False, index=True)
    memory_b: Mapped[str] = mapped_column(String(64), ForeignKey("memories.id"), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    resolved_by_decision: Mapped[str | None] = mapped_column(String(64), ForeignKey("decisions.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class Event(Base):
    """Append-only audit trail driving time travel, UI animations, and explanations."""

    __tablename__ = "events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("evt"))
    seq: Mapped[int] = mapped_column(Integer, nullable=False, unique=True, index=True)
    type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
