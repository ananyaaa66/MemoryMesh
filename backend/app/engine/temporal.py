"""Bi-temporal projection, history chains, and provenance inspection."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.db.models import Contradiction, Dependency, DependencyStatus, Memory, MemoryStatus
from app.engine.confidence import compute_effective_confidence


def ensure_utc(dt: datetime) -> datetime:
    """Ensure datetime is timezone-aware in UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def project_memory_state(
    mem: Memory,
    as_of: datetime | None = None,
    known_at: datetime | None = None,
) -> tuple[bool, str]:
    """Determine whether `mem` existed and what status it held under (as_of, known_at).

    - `known_at` filters by system knowledge time (`recorded_at <= known_at`,
      and reverts `historical` back to `current` if `superseded_at > known_at`).
    - `as_of` filters by real-world validity (`valid_from <= as_of < valid_to`).
    """
    status = mem.status
    valid_from = ensure_utc(mem.valid_from)
    valid_to = ensure_utc(mem.valid_to) if mem.valid_to else None
    recorded_at = ensure_utc(mem.recorded_at)
    superseded_at = ensure_utc(mem.superseded_at) if mem.superseded_at else None

    if known_at is not None:
        kt = ensure_utc(known_at)
        if recorded_at > kt:
            return False, status
        if status == MemoryStatus.HISTORICAL and (superseded_at is None or superseded_at > kt):
            status = MemoryStatus.CURRENT

    if as_of is not None:
        at = ensure_utc(as_of)
        if valid_from > at:
            return False, status
        if status == MemoryStatus.REJECTED:
            return False, status
        if valid_to is not None and valid_to <= at:
            # If known_at wasn't specified or didn't revert it, mark as historical at `as_of`?
            # Actually if valid_to <= as_of, it was no longer valid at `as_of`!
            # Wait: if known_at is BEFORE superseded_at, the system STILL thought it was valid at `as_of`!
            if known_at is not None and (superseded_at is None or superseded_at > ensure_utc(known_at)):
                pass
            else:
                return True, MemoryStatus.HISTORICAL
        elif status == MemoryStatus.HISTORICAL and valid_from <= at and (valid_to is None or valid_to > at):
            status = MemoryStatus.CURRENT

    return True, status


def query_memories_bitemporal(
    session: Session,
    *,
    entity_id: str | None = None,
    attribute: str | None = None,
    as_of: datetime | None = None,
    known_at: datetime | None = None,
    status_filter: str | None = None,
    source_filter: str | None = None,
    context_filter: dict[str, Any] | None = None,
    include_rejected: bool = False,
) -> list[tuple[Memory, str]]:
    """Query memories projected at `(as_of, known_at)` with optional filters."""
    stmt = (
        select(Memory)
        .options(joinedload(Memory.entity), joinedload(Memory.source), joinedload(Memory.decision))
        .order_by(Memory.recorded_at.desc())
    )
    if entity_id:
        stmt = stmt.where(Memory.entity_id == entity_id)
    if attribute:
        stmt = stmt.where(Memory.attribute == attribute)

    rows = list(session.scalars(stmt).all())
    results: list[tuple[Memory, str]] = []

    for mem in rows:
        if not include_rejected and mem.status == MemoryStatus.REJECTED and status_filter != MemoryStatus.REJECTED:
            continue
        if source_filter and mem.source.kind != source_filter and mem.source.name != source_filter:
            continue
        if context_filter:
            m_ctx = mem.context or {}
            if any(str(m_ctx.get(k, "")).lower() != str(v).lower() for k, v in context_filter.items()):
                continue

        visible, proj_status = project_memory_state(mem, as_of=as_of, known_at=known_at)
        if not visible:
            continue
        if status_filter and proj_status != status_filter:
            continue

        results.append((mem, proj_status))

    return results


def get_history_chain(session: Session, memory_id: str) -> list[Memory]:
    """Return the chronological lineage chain containing `memory_id` via `supersedes_id`."""
    mem = session.scalar(
        select(Memory)
        .options(joinedload(Memory.entity), joinedload(Memory.source))
        .where(Memory.id == memory_id)
    )
    if mem is None:
        return []

    # Walk backwards to root
    visited: set[str] = {mem.id}
    ancestors: list[Memory] = []
    curr = mem
    while curr.supersedes_id and curr.supersedes_id not in visited:
        prev = session.scalar(
            select(Memory)
            .options(joinedload(Memory.entity), joinedload(Memory.source))
            .where(Memory.id == curr.supersedes_id)
        )
        if prev is None:
            break
        visited.add(prev.id)
        ancestors.append(prev)
        curr = prev

    chain = list(reversed(ancestors)) + [mem]

    # Walk forwards to descendants
    curr_id = mem.id
    while True:
        nxt = session.scalar(
            select(Memory)
            .options(joinedload(Memory.entity), joinedload(Memory.source))
            .where(Memory.supersedes_id == curr_id)
        )
        if nxt is None or nxt.id in visited:
            break
        visited.add(nxt.id)
        chain.append(nxt)
        curr_id = nxt.id

    return chain


def build_memory_inspector_payload(session: Session, memory_id: str) -> dict[str, Any] | None:
    """Build full inspector details for a memory including confidence math, lineage, dependencies, and decision."""
    mem = session.scalar(
        select(Memory)
        .options(joinedload(Memory.entity), joinedload(Memory.source), joinedload(Memory.decision))
        .where(Memory.id == memory_id)
    )
    if mem is None:
        return None

    eff_conf, math_detail = compute_effective_confidence(
        base_confidence=mem.confidence,
        breakdown=mem.confidence_breakdown or {},
        attribute=mem.attribute,
        recorded_at=mem.recorded_at,
        source_name=mem.source.name,
    )

    deps_out = list(
        session.scalars(
            select(Dependency).where(
                Dependency.from_memory_id == mem.id,
                Dependency.status != DependencyStatus.DISMISSED,
            )
        ).all()
    )
    deps_in = list(
        session.scalars(
            select(Dependency).where(
                Dependency.to_memory_id == mem.id,
                Dependency.status != DependencyStatus.DISMISSED,
            )
        ).all()
    )
    contradictions = list(
        session.scalars(
            select(Contradiction).where(
                (Contradiction.memory_a == mem.id) | (Contradiction.memory_b == mem.id)
            )
        ).all()
    )
    history = get_history_chain(session, mem.id)

    return {
        "memory": {
            "id": mem.id,
            "entity_id": mem.entity_id,
            "entity_name": mem.entity.name,
            "entity_type": mem.entity.type,
            "attribute": mem.attribute,
            "value": mem.value,
            "value_text": mem.value_text,
            "status": mem.status,
            "confidence": round(float(mem.confidence), 4),
            "effective_confidence": eff_conf,
            "confidence_math": math_detail,
            "context": mem.context or {},
            "valid_from": mem.valid_from.isoformat(),
            "valid_to": mem.valid_to.isoformat() if mem.valid_to else None,
            "recorded_at": mem.recorded_at.isoformat(),
            "superseded_at": mem.superseded_at.isoformat() if mem.superseded_at else None,
            "stale_reason": mem.stale_reason,
            "supersedes_id": mem.supersedes_id,
        },
        "source": {
            "id": mem.source.id,
            "name": mem.source.name,
            "kind": mem.source.kind,
            "trust": round(float(mem.source.trust), 4),
            "notes": mem.source.notes,
        },
        "decision": (
            {
                "id": mem.decision.id,
                "action": mem.decision.action,
                "reason": mem.decision.reason,
                "rule_id": mem.decision.rule_id,
                "rule_path": mem.decision.rule_path,
                "score_breakdown": mem.decision.score_breakdown,
                "rule_trace": mem.decision.rule_trace,
                "created_at": mem.decision.created_at.isoformat(),
            }
            if mem.decision
            else None
        ),
        "dependencies_out": [
            {
                "id": d.id,
                "from_memory_id": d.from_memory_id,
                "to_memory_id": d.to_memory_id,
                "kind": d.kind,
                "strength": d.strength,
                "inferred": d.inferred,
                "status": d.status,
            }
            for d in deps_out
        ],
        "dependencies_in": [
            {
                "id": d.id,
                "from_memory_id": d.from_memory_id,
                "to_memory_id": d.to_memory_id,
                "kind": d.kind,
                "strength": d.strength,
                "inferred": d.inferred,
                "status": d.status,
            }
            for d in deps_in
        ],
        "contradictions": [
            {
                "id": c.id,
                "memory_a": c.memory_a,
                "memory_b": c.memory_b,
                "reason": c.reason,
                "resolved": c.resolved,
            }
            for c in contradictions
        ],
        "history_chain": [
            {
                "id": h.id,
                "value_text": h.value_text,
                "status": h.status,
                "valid_from": h.valid_from.isoformat(),
                "valid_to": h.valid_to.isoformat() if h.valid_to else None,
                "source_name": h.source.name,
                "confidence": round(float(h.confidence), 4),
            }
            for h in history
        ],
    }
