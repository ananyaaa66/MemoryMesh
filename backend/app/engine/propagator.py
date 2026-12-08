"""Dependency management, NetworkX graph view, BFS staleness propagation, and re-verification."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from typing import Any

import networkx as nx
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.events import EventType, append_event
from app.db.models import Dependency, DependencyKind, DependencyStatus, Memory, MemoryStatus
from app.engine.entities import normalize_token
from app.schemas import Claim


def build_dependency_graph(session: Session) -> nx.DiGraph:
    """Build a NetworkX DiGraph of all active (non-dismissed) dependency edges."""
    graph = nx.DiGraph()
    deps = list(
        session.scalars(
            select(Dependency).where(Dependency.status != DependencyStatus.DISMISSED)
        ).all()
    )
    for dep in deps:
        graph.add_edge(
            dep.from_memory_id,
            dep.to_memory_id,
            id=dep.id,
            kind=dep.kind,
            strength=dep.strength,
            inferred=dep.inferred,
            status=dep.status,
        )
    return graph


def add_dependency(
    session: Session,
    from_memory_id: str,
    to_memory_id: str,
    kind: str = DependencyKind.REQUIRES,
    strength: float = 1.0,
    inferred: bool = False,
    now: datetime | None = None,
    publish_events: bool = True,
) -> Dependency:
    """Create or return an existing dependency edge `from_memory_id -> to_memory_id`."""
    ts = now or datetime.now(timezone.utc)
    existing = session.scalar(
        select(Dependency).where(
            Dependency.from_memory_id == from_memory_id,
            Dependency.to_memory_id == to_memory_id,
            Dependency.kind == kind,
            Dependency.status != DependencyStatus.DISMISSED,
        )
    )
    if existing is not None:
        return existing

    dep = Dependency(
        from_memory_id=from_memory_id,
        to_memory_id=to_memory_id,
        kind=kind,
        strength=max(0.0, min(1.0, float(strength))),
        inferred=inferred,
        status=DependencyStatus.INFERRED if inferred else DependencyStatus.CONFIRMED,
        created_at=ts,
    )
    session.add(dep)
    session.flush()

    append_event(
        session,
        EventType.DEPENDENCY_ADDED,
        {
            "dependency_id": dep.id,
            "from_memory_id": from_memory_id,
            "to_memory_id": to_memory_id,
            "kind": kind,
            "inferred": inferred,
            "status": dep.status,
        },
        at=ts,
        publish=publish_events,
    )
    return dep


def create_inferred_dependencies(
    session: Session,
    source_memory: Memory,
    claim: Claim,
    now: datetime,
    publish_events: bool = True,
) -> list[Dependency]:
    """Resolve and persist inferred dependency edges extracted alongside a Claim."""
    created: list[Dependency] = []
    if not claim.inferred_dependencies:
        return created

    active_memories = list(
        session.scalars(
            select(Memory)
            .options(joinedload(Memory.entity))
            .where(Memory.status.in_([MemoryStatus.CURRENT, MemoryStatus.STALE, MemoryStatus.DISPUTED]))
        ).all()
    )

    for spec in claim.inferred_dependencies:
        target_subj = normalize_token(spec.target_subject)
        target_attr = spec.target_attribute.lower()
        match_mem: Memory | None = None

        for cand in active_memories:
            if cand.id == source_memory.id:
                continue
            names = [cand.entity.name] + list(cand.entity.aliases or [])
            if any(normalize_token(str(n)) == target_subj for n in names) and cand.attribute == target_attr:
                match_mem = cand
                break

        # Fallback: match by attribute + value hint if entity wasn't explicitly named
        if match_mem is None and spec.target_value:
            val_norm = normalize_token(spec.target_value)
            for cand in active_memories:
                if cand.id == source_memory.id:
                    continue
                if cand.attribute == target_attr and normalize_token(cand.value_text) == val_norm:
                    match_mem = cand
                    break

        if match_mem is not None:
            dep = add_dependency(
                session,
                from_memory_id=match_mem.id,
                to_memory_id=source_memory.id,
                kind=spec.kind,
                strength=0.9,
                inferred=True,
                now=now,
                publish_events=publish_events,
            )
            created.append(dep)

    return created


def propagate_staleness(
    session: Session,
    old_memory_id: str,
    new_memory_id: str | None,
    reason_summary: str,
    now: datetime,
    publish_events: bool = True,
) -> list[Memory]:
    """Run BFS along outgoing dependencies from `old_memory_id`, mark dependents STALE, and rewire edges."""
    graph = build_dependency_graph(session)

    # Rewire direct outgoing dependencies from old_memory_id to new_memory_id if replaced/refined
    if new_memory_id and new_memory_id != old_memory_id:
        direct_deps = list(
            session.scalars(
                select(Dependency).where(
                    Dependency.from_memory_id == old_memory_id,
                    Dependency.status != DependencyStatus.DISMISSED,
                )
            ).all()
        )
        for dep in direct_deps:
            dep.from_memory_id = new_memory_id

    if old_memory_id not in graph and (new_memory_id is None or new_memory_id not in graph):
        return []

    visited: set[str] = {old_memory_id}
    if new_memory_id:
        visited.add(new_memory_id)

    queue: deque[tuple[str, str, int]] = deque()
    for start_id in (old_memory_id, new_memory_id):
        if start_id and start_id in graph:
            for neighbor in graph.successors(start_id):
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, start_id, 1))

    stale_memories: list[Memory] = []
    while queue:
        mem_id, parent_id, depth = queue.popleft()
        mem = session.scalar(
            select(Memory)
            .options(joinedload(Memory.entity), joinedload(Memory.source))
            .where(Memory.id == mem_id)
        )
        if mem is not None and mem.status in (MemoryStatus.CURRENT, MemoryStatus.STALE):
            stale_msg = f"Depends on upstream memory ({reason_summary}) [hop {depth}]."
            if mem.status == MemoryStatus.CURRENT:
                mem.status = MemoryStatus.STALE
                mem.stale_reason = stale_msg
                stale_memories.append(mem)
                append_event(
                    session,
                    EventType.MEMORY_MARKED_STALE,
                    {
                        "memory_id": mem.id,
                        "from_memory_id": parent_id,
                        "root_memory_id": old_memory_id,
                        "depth": depth,
                        "reason": stale_msg,
                    },
                    at=now,
                    publish=publish_events,
                )

        if mem_id in graph:
            for nxt in graph.successors(mem_id):
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append((nxt, mem_id, depth + 1))

    session.flush()
    return stale_memories


def update_dependency_status(
    session: Session,
    dependency_id: str,
    new_status: str,
    publish_events: bool = True,
) -> Dependency | None:
    """Confirm or dismiss an inferred dependency edge."""
    dep = session.get(Dependency, dependency_id)
    if dep is None:
        return None
    dep.status = new_status
    if new_status == DependencyStatus.CONFIRMED:
        dep.inferred = False
    now = datetime.now(timezone.utc)
    append_event(
        session,
        EventType.DEPENDENCY_UPDATED,
        {"dependency_id": dep.id, "status": new_status},
        at=now,
        publish=publish_events,
    )
    session.commit()
    session.refresh(dep)
    return dep


def reverify_memory(
    session: Session,
    memory_id: str,
    note: str = "Manually re-verified",
    publish_events: bool = True,
) -> Memory | None:
    """Restore a stale memory back to current status."""
    mem = session.scalar(
        select(Memory)
        .options(joinedload(Memory.entity), joinedload(Memory.source))
        .where(Memory.id == memory_id)
    )
    if mem is None:
        return None
    mem.status = MemoryStatus.CURRENT
    mem.stale_reason = None
    now = datetime.now(timezone.utc)
    append_event(
        session,
        EventType.MEMORY_REVERIFIED,
        {"memory_id": mem.id, "note": note},
        at=now,
        publish=publish_events,
    )
    session.commit()
    session.refresh(mem)
    return mem
