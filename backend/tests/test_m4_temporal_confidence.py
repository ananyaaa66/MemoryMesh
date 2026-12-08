"""Tests for Milestone 4: Bi-temporal queries, provenance, and confidence math."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.db.models import MemoryStatus
from app.engine.confidence import (
    compute_contradiction_penalty,
    compute_corroboration,
    compute_effective_confidence,
    compute_time_decay,
)
from app.engine.ingest import ingest_fact
from app.engine.temporal import build_memory_inspector_payload, get_history_chain, query_memories_bitemporal
from app.schemas import IngestRequest


def test_bitemporal_as_of_vs_known_at(db_session: Session) -> None:
    t_jan1 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    t_feb1 = datetime(2026, 2, 1, tzinfo=timezone.utc)
    t_feb10 = datetime(2026, 2, 10, tzinfo=timezone.utc)

    # Learned on Jan 1 that Server A uses Python 3.10 starting Jan 1
    m1 = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A uses Python 3.10",
            source="Terraform Config",
            source_kind="config",
            valid_from=t_jan1,
            observed_at=t_jan1,
        ),
    )
    assert m1.primary_memory is not None

    # Learned on Feb 10 that Server A migrated to Python 3.12 effective Feb 1
    m2 = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A migrated to Python 3.12",
            source="Fleet Monitor",
            source_kind="monitoring",
            valid_from=t_feb1,
            observed_at=t_feb10,
        ),
    )
    assert m2.primary_memory is not None

    # True as of Jan 15 (with current knowledge): Python 3.10 was current
    jan15 = query_memories_bitemporal(db_session, as_of=datetime(2026, 1, 15, tzinfo=timezone.utc))
    active_jan15 = [(m.value_text, st) for m, st in jan15 if st == MemoryStatus.CURRENT]
    assert active_jan15 == [("3.10", MemoryStatus.CURRENT)]

    # True as of Feb 5, KNOWN AT Feb 5 (before Feb 10 ingestion!): system still believed 3.10 was current
    feb5 = datetime(2026, 2, 5, tzinfo=timezone.utc)
    known_feb5 = query_memories_bitemporal(db_session, as_of=feb5, known_at=feb5)
    assert [(m.value_text, st) for m, st in known_feb5] == [("3.10", MemoryStatus.CURRENT)]

    # True as of Feb 5, KNOWN AT Feb 12 (after Feb 10 ingestion): system knows 3.12 was true on Feb 5
    known_feb12 = query_memories_bitemporal(
        db_session,
        as_of=feb5,
        known_at=datetime(2026, 2, 12, tzinfo=timezone.utc),
    )
    current_feb12 = [(m.value_text, st) for m, st in known_feb12 if st == MemoryStatus.CURRENT]
    assert current_feb12 == [("3.12", MemoryStatus.CURRENT)]

    # History chain contains both in chronological order
    chain = get_history_chain(db_session, m2.primary_memory.id)
    assert [m.value_text for m in chain] == ["3.10", "3.12"]


def test_confidence_formulas_and_inspector_breakdown(db_session: Session) -> None:
    c_corr, corr_math = compute_corroboration(0.75, 0.95)
    assert c_corr == 0.8688
    assert corr_math["delta"] == 0.1188

    c_pen, pen_math = compute_contradiction_penalty(0.75, 0.75, 0.75)
    assert c_pen == 0.5625
    assert pen_math["factor"] == 0.75

    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    c_decayed, decay_info = compute_time_decay(0.80, "status", t0, as_of=t0 + timedelta(days=7))
    assert c_decayed == 0.4
    assert decay_info["decay_applied"] is True

    eff, math_detail = compute_effective_confidence(
        base_confidence=0.8688,
        breakdown={"base": 0.75, "corroborations": [{"source": "Fleet Monitor", **corr_math}]},
        attribute="status",
        recorded_at=t0,
        source_name="Alice",
        as_of=t0 + timedelta(days=7),
    )
    assert eff == 0.4344
    assert len(math_detail["steps"]) == 3

    res = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A uses Python 3.12",
            source="Alice",
            source_kind="human",
        ),
    )
    assert res.primary_memory is not None
    payload = build_memory_inspector_payload(db_session, res.primary_memory.id)
    assert payload is not None
    assert payload["source"]["trust"] == 0.75
    assert payload["memory"]["confidence_math"]["steps"][0]["value"] == 0.75
    assert payload["decision"]["rule_id"] == "R0"
