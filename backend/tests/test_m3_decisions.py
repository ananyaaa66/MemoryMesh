"""Tests for Milestone 3: Decision engine rules R1-R8, traces, and contradiction records."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.db.models import Contradiction, Decision, DecisionAction, Memory, MemoryStatus, RulePath
from app.engine.ingest import ingest_fact
from app.llm.mock import MockProvider
from app.schemas import IngestRequest


def test_r1_duplicate_corroborates(db_session: Session) -> None:
    t0 = datetime(2026, 5, 1, 10, 0, tzinfo=timezone.utc)
    r0 = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A uses Python 3.10",
            source="Alice",
            source_kind="human",
            context={"env": "prod"},
            observed_at=t0,
        ),
    )
    assert r0.decision.action == DecisionAction.CREATE
    assert r0.primary_memory is not None
    assert r0.primary_memory.confidence == 0.75

    r1 = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A runs Python 3.10",
            source="Terraform Config",
            source_kind="config",
            context={"env": "prod"},
            observed_at=t0 + timedelta(minutes=5),
        ),
    )
    assert r1.decision.action == DecisionAction.MODIFY
    assert r1.decision.rule_id == "R1"
    assert r1.decision.rule_path == RulePath.RULE
    assert r1.primary_memory is not None
    # 1 - (1 - 0.75) * (1 - 0.95 * 0.5) = 1 - 0.25 * 0.525 = 0.8688
    assert r1.primary_memory.confidence == 0.8688
    assert db_session.query(Memory).count() == 1


def test_r2_context_split_coexists(db_session: Session) -> None:
    ingest_fact(
        db_session,
        IngestRequest(
            text="Server A uses Python 3.12",
            source="Terraform Config",
            source_kind="config",
            context={"env": "prod"},
        ),
    )
    r2 = ingest_fact(
        db_session,
        IngestRequest(
            text="Staging runs Python 3.11",
            source="Terraform Config",
            source_kind="config",
        ),
    )
    assert r2.decision.action == DecisionAction.COEXIST
    assert r2.decision.rule_id == "R2"
    assert db_session.query(Memory).filter(Memory.status == MemoryStatus.CURRENT).count() == 2


def test_r3_newer_trusted_replaces_and_r4_older_backfills(db_session: Session) -> None:
    t0 = datetime(2026, 4, 1, 0, 0, tzinfo=timezone.utc)
    r_init = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A uses Python 3.10",
            source="Terraform Config",
            source_kind="config",
            context={"env": "prod"},
            valid_from=t0,
            observed_at=t0,
        ),
    )
    assert r_init.primary_memory is not None
    old_id = r_init.primary_memory.id

    # R3: Newer + trusted replaces old memory
    t1 = t0 + timedelta(days=10)
    r3 = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A migrated to Python 3.12",
            source="Fleet Monitor",
            source_kind="monitoring",
            context={"env": "prod"},
            valid_from=t1,
            observed_at=t1,
        ),
    )
    assert r3.decision.action == DecisionAction.REPLACE
    assert r3.decision.rule_id == "R3"
    assert r3.primary_memory is not None
    assert r3.primary_memory.supersedes_id == old_id
    assert r3.primary_memory.status == MemoryStatus.CURRENT

    old_mem = db_session.get(Memory, old_id)
    assert old_mem is not None
    assert old_mem.status == MemoryStatus.HISTORICAL
    assert old_mem.valid_to is not None
    assert old_mem.superseded_at is not None

    # R4: Older historical evidence does NOT overwrite current
    t_past = t0 - timedelta(days=30)
    r4 = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A uses Python 3.8",
            source="Architecture Runbook",
            source_kind="document",
            context={"env": "prod"},
            valid_from=t_past,
            observed_at=t1 + timedelta(hours=1),
        ),
    )
    assert r4.decision.action == DecisionAction.COEXIST
    assert r4.decision.rule_id == "R4"
    assert r4.primary_memory is not None
    assert r4.primary_memory.status == MemoryStatus.HISTORICAL
    assert db_session.get(Memory, r3.primary_memory.id).status == MemoryStatus.CURRENT


def test_r5_weak_source_rejected(db_session: Session) -> None:
    t0 = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)
    ingest_fact(
        db_session,
        IngestRequest(
            text="Server A uses Python 3.12",
            source="Terraform Config",
            source_kind="config",
            observed_at=t0,
        ),
    )
    r5 = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A is on Python 3.9",
            source="Slack #ops-random",
            source_kind="chat",
            observed_at=t0 + timedelta(seconds=10),
        ),
    )
    assert r5.decision.action == DecisionAction.REJECT
    assert r5.decision.rule_id == "R5"
    assert r5.primary_memory is not None
    assert r5.primary_memory.status == MemoryStatus.REJECTED


def test_r6_refinement_modifies_and_keeps_history(db_session: Session) -> None:
    t0 = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)
    first = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A uses Python 3.12",
            source="Alice",
            source_kind="human",
            observed_at=t0,
        ),
    )
    assert first.primary_memory is not None

    r6 = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A uses Python 3.12.4",
            source="Fleet Monitor",
            source_kind="monitoring",
            observed_at=t0 + timedelta(seconds=30),
        ),
    )
    assert r6.decision.action == DecisionAction.MODIFY
    assert r6.decision.rule_id == "R6"
    assert r6.primary_memory is not None
    assert r6.primary_memory.value == "3.12.4"
    assert r6.primary_memory.status == MemoryStatus.CURRENT
    assert r6.primary_memory.supersedes_id == first.primary_memory.id
    assert db_session.get(Memory, first.primary_memory.id).status == MemoryStatus.HISTORICAL


def test_r7_tie_creates_dispute_and_contradiction(db_session: Session) -> None:
    t0 = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)
    ingest_fact(
        db_session,
        IngestRequest(
            text="Primary DB uses PostgreSQL 15",
            source="Alice",
            source_kind="human",
            observed_at=t0,
        ),
    )
    r7 = ingest_fact(
        db_session,
        IngestRequest(
            text="Primary DB uses PostgreSQL 16",
            source="Bob",
            source_kind="human",
            observed_at=t0 + timedelta(seconds=15),
        ),
    )
    assert r7.decision.action == DecisionAction.DISPUTED
    assert r7.decision.rule_id == "R7"
    disputed = db_session.query(Memory).filter(Memory.status == MemoryStatus.DISPUTED).all()
    assert len(disputed) == 2
    assert db_session.query(Contradiction).count() == 1


def test_r8_llm_adjudicator_and_malformed_fallback(db_session: Session) -> None:
    t0 = datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc)
    base = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A uses Python 3.10",
            source="Terraform Config",
            source_kind="config",
            valid_from=t0,
            observed_at=t0,
        ),
    )
    assert base.primary_memory is not None

    # Ambiguous: explicit later timestamp (+5 days), but lower trust (chat 0.55 vs config 0.95)
    # R3 fails trust check, R5 fails due to later explicit timestamp, R7 fails due to trust/time gap -> R8!
    mock = MockProvider()
    mock.queue_response(
        json.dumps(
            {
                "action": "REPLACE",
                "reason": "Chat links verified release ticket confirming rollout.",
                "confidence": 0.72,
                "target_memory_id": base.primary_memory.id,
            }
        )
    )
    r8 = ingest_fact(
        db_session,
        IngestRequest(
            text="Server A runs Python 3.12",
            source="Slack #ops",
            source_kind="chat",
            valid_from=t0 + timedelta(days=5),
            observed_at=t0 + timedelta(days=5),
        ),
        llm=mock,
    )
    assert r8.decision.rule_id == "R8"
    assert r8.decision.rule_path == RulePath.LLM
    assert r8.decision.action == DecisionAction.REPLACE
    assert mock.call_count == 1
    dec_row = db_session.get(Decision, r8.decision.id)
    assert dec_row is not None
    assert dec_row.llm_prompt is not None
    assert dec_row.llm_response is not None

    # Now verify malformed LLM output retries once and falls back to DISPUTED
    ingest_fact(
        db_session,
        IngestRequest(
            text="Edge Proxy uses Python 3.10",
            source="Terraform Config",
            source_kind="config",
            valid_from=t0,
            observed_at=t0,
        ),
    )
    mock.queue_response("not-json-1")
    mock.queue_response("not-json-2")
    r8_fail = ingest_fact(
        db_session,
        IngestRequest(
            text="Edge Proxy runs Python 3.13",
            source="Unknown Note",
            source_kind="unknown",
            valid_from=t0 + timedelta(days=10),
            observed_at=t0 + timedelta(days=10),
        ),
        llm=mock,
    )
    assert r8_fail.decision.rule_id == "R8"
    assert r8_fail.decision.rule_path == RulePath.LLM
    assert r8_fail.decision.action == DecisionAction.DISPUTED
    assert mock.call_count == 3
