"""Tests for Milestone 5: Dependencies, BFS staleness propagation, confirm/dismiss, and re-verification."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.events import EventType, list_events
from app.db.models import Dependency, DependencyStatus, Memory, MemoryStatus
from app.engine.ingest import ingest_fact
from app.engine.propagator import add_dependency, update_dependency_status
from app.schemas import IngestRequest


def test_inferred_dependency_and_bfs_multihop_propagation(db_session: Session) -> None:
    t0 = datetime(2026, 5, 1, 9, 0, tzinfo=timezone.utc)

    # Root fact
    m_py = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A uses Python 3.10",
            source="Terraform Config",
            source_kind="config",
            valid_from=t0,
            observed_at=t0,
        ),
    )
    assert m_py.primary_memory is not None

    # Depth 1 via inferred dependency ("Deploy Script requires Python 3.10")
    m_dep1 = ingest_fact(
        db_session,
        IngestRequest(
            text="Deploy Script requires Python 3.10",
            source="Architecture Runbook",
            source_kind="document",
            valid_from=t0 + timedelta(minutes=1),
            observed_at=t0 + timedelta(minutes=1),
        ),
    )
    assert m_dep1.primary_memory is not None
    assert len(m_dep1.inferred_dependencies_created) == 1
    inferred_dep = db_session.get(Dependency, m_dep1.inferred_dependencies_created[0])
    assert inferred_dep is not None
    assert inferred_dep.inferred is True
    assert inferred_dep.status == DependencyStatus.INFERRED

    # Depth 2 & Depth 3 explicit dependencies
    m_dep2 = ingest_fact(
        db_session,
        IngestRequest(
            claim={"subject": "Release Job", "attribute": "status", "value": "green"},
            source="Fleet Monitor",
            source_kind="monitoring",
            valid_from=t0 + timedelta(minutes=2),
            observed_at=t0 + timedelta(minutes=2),
        ),
    )
    m_dep3 = ingest_fact(
        db_session,
        IngestRequest(
            claim={"subject": "Canary Check", "attribute": "status", "value": "passing"},
            source="Fleet Monitor",
            source_kind="monitoring",
            valid_from=t0 + timedelta(minutes=3),
            observed_at=t0 + timedelta(minutes=3),
        ),
    )
    assert m_dep2.primary_memory is not None
    assert m_dep3.primary_memory is not None

    add_dependency(db_session, m_dep1.primary_memory.id, m_dep2.primary_memory.id, now=t0)
    add_dependency(db_session, m_dep2.primary_memory.id, m_dep3.primary_memory.id, now=t0)
    db_session.commit()

    # Now Server A migrates to Python 3.12 -> BFS ripples through depth 1, 2, 3!
    m_replace = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A migrated to Python 3.12",
            source="Fleet Monitor",
            source_kind="monitoring",
            valid_from=t0 + timedelta(days=2),
            observed_at=t0 + timedelta(days=2),
        ),
    )
    stale_ids = {m.id for m in m_replace.stale_memories}
    assert stale_ids == {
        m_dep1.primary_memory.id,
        m_dep2.primary_memory.id,
        m_dep3.primary_memory.id,
    }
    assert "[hop 1]" in (db_session.get(Memory, m_dep1.primary_memory.id).stale_reason or "")
    assert "[hop 3]" in (db_session.get(Memory, m_dep3.primary_memory.id).stale_reason or "")

    # Confirm re-verification restores stale memory to current via R1 corroboration
    m_reverify = ingest_fact(
        db_session,
        IngestRequest(
            text="Deploy Script requires Python 3.10",
            source="Alice",
            source_kind="human",
            observed_at=t0 + timedelta(days=3),
        ),
    )
    assert m_reverify.primary_memory is not None
    assert m_reverify.primary_memory.id == m_dep1.primary_memory.id
    assert m_reverify.primary_memory.status == MemoryStatus.CURRENT
    assert m_reverify.primary_memory.stale_reason is None

    reverify_evts = list_events(db_session, event_type=EventType.MEMORY_REVERIFIED)
    assert len(reverify_evts) == 1


def test_dismissed_dependency_does_not_propagate_staleness(db_session: Session) -> None:
    t0 = datetime(2026, 5, 1, 9, 0, tzinfo=timezone.utc)
    m_base = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A uses Python 3.10",
            source="Terraform Config",
            source_kind="config",
            valid_from=t0,
            observed_at=t0,
        ),
    )
    m_dep = ingest_fact(
        db_session,
        IngestRequest(
            text="Deploy Script requires Python 3.10",
            source="Architecture Runbook",
            source_kind="document",
            valid_from=t0 + timedelta(minutes=1),
            observed_at=t0 + timedelta(minutes=1),
        ),
    )
    assert m_base.primary_memory is not None and m_dep.primary_memory is not None
    dep_id = m_dep.inferred_dependencies_created[0]

    # Dismiss the inferred dependency
    updated = update_dependency_status(db_session, dep_id, DependencyStatus.DISMISSED)
    assert updated is not None and updated.status == DependencyStatus.DISMISSED

    # Replacing Server A should NOT mark Deploy Script stale
    res = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A migrated to Python 3.12",
            source="Fleet Monitor",
            source_kind="monitoring",
            valid_from=t0 + timedelta(days=1),
            observed_at=t0 + timedelta(days=1),
        ),
    )
    assert res.stale_memories == []
    assert db_session.get(Memory, m_dep.primary_memory.id).status == MemoryStatus.CURRENT
