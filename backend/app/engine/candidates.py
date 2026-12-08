"""Candidate finder locating exact (entity, attribute) matches and semantic neighbors."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.db.models import Memory, MemoryStatus
from app.engine.embeddings import cosine_similarity, embed_text
from app.schemas import Claim

DISCRIMINATING_CONTEXT_KEYS = ("env", "region", "tenant")


def classify_context_relation(
    incoming_ctx: dict[str, Any],
    existing_ctx: dict[str, Any],
) -> tuple[str, str | None]:
    """Compare incoming and existing context dicts.

    Returns `("compatible", None)` or `("split", discriminating_key)`.
    """
    for key in DISCRIMINATING_CONTEXT_KEYS:
        inc_has = key in incoming_ctx and incoming_ctx[key] is not None
        ext_has = key in existing_ctx and existing_ctx[key] is not None
        if inc_has and ext_has and str(incoming_ctx[key]).lower() != str(existing_ctx[key]).lower():
            return "split", key
        if inc_has and not ext_has:
            return "split", key
    return "compatible", None


@dataclass
class CandidateSearchResult:
    """Matched active/historical memories and semantic neighbor scores."""

    compatible_active: list[Memory] = field(default_factory=list)
    context_split_active: list[tuple[Memory, str]] = field(default_factory=list)
    historical: list[Memory] = field(default_factory=list)
    semantic_neighbors: list[tuple[Memory, float]] = field(default_factory=list)


def find_candidates(
    session: Session,
    entity_id: str,
    claim: Claim,
    semantic_top_k: int = 3,
    semantic_threshold: float = 0.45,
) -> CandidateSearchResult:
    """Find candidate memories for conflict resolution using exact + semantic lookup."""
    stmt = (
        select(Memory)
        .options(joinedload(Memory.entity), joinedload(Memory.source))
        .where(
            Memory.entity_id == entity_id,
            Memory.attribute == claim.attribute,
            Memory.status != MemoryStatus.REJECTED,
        )
        .order_by(Memory.recorded_at.desc())
    )
    exact_memories = list(session.scalars(stmt).all())

    result = CandidateSearchResult()
    for mem in exact_memories:
        if mem.status == MemoryStatus.HISTORICAL:
            result.historical.append(mem)
            continue

        relation, split_key = classify_context_relation(claim.context, mem.context or {})
        if relation == "compatible":
            result.compatible_active.append(mem)
        elif split_key is not None:
            result.context_split_active.append((mem, split_key))

    # Semantic neighbor fallback across non-rejected memories
    query_str = f"{claim.subject} {claim.attribute} {claim.value_text or claim.value}"
    q_vec = embed_text(query_str)

    all_active = list(
        session.scalars(
            select(Memory)
            .options(joinedload(Memory.entity), joinedload(Memory.source))
            .where(Memory.status.in_([MemoryStatus.CURRENT, MemoryStatus.STALE, MemoryStatus.DISPUTED]))
        ).all()
    )
    scored: list[tuple[Memory, float]] = []
    exact_ids = {m.id for m in exact_memories}
    for mem in all_active:
        if mem.id in exact_ids:
            continue
        m_str = f"{mem.entity.name} {mem.attribute} {mem.value_text}"
        sim = cosine_similarity(q_vec, embed_text(m_str))
        if sim >= semantic_threshold:
            scored.append((mem, round(sim, 4)))

    scored.sort(key=lambda pair: pair[1], reverse=True)
    result.semantic_neighbors = scored[:semantic_top_k]
    return result
