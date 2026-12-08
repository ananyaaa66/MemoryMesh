"""Seed data loader for MemoryMesh demo and baseline verification."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.events import EventType, append_event
from app.db.models import (
    SOURCE_TRUST_DEFAULTS,
    Contradiction,
    Decision,
    DecisionAction,
    Dependency,
    DependencyKind,
    DependencyStatus,
    Entity,
    Event,
    Memory,
    MemoryStatus,
    RulePath,
    Source,
    SourceKind,
)


def _clear_tables(session: Session) -> None:
    """Clear all rows in foreign-key-safe order."""
    session.query(Event).delete()
    session.query(Contradiction).delete()
    session.query(Dependency).delete()
    session.query(Memory).delete()
    session.query(Decision).delete()
    session.query(Source).delete()
    session.query(Entity).delete()
    session.flush()


def load_seed_data(session: Session, reset: bool = True) -> dict[str, Any]:
    """Populate realistic initial entities, sources, bi-temporal memories, dependencies, and events."""
    if reset:
        _clear_tables(session)

    now = datetime.now(timezone.utc)
    t_60d = now - timedelta(days=60)
    t_30d = now - timedelta(days=30)
    t_14d = now - timedelta(days=14)
    t_7d = now - timedelta(days=7)
    t_2d = now - timedelta(days=2)
    t_1d = now - timedelta(days=1)

    sources = [
        Source(
            id="src_monitoring",
            name="Fleet Monitor",
            kind=SourceKind.MONITORING,
            trust=SOURCE_TRUST_DEFAULTS[SourceKind.MONITORING],
            notes="Automated Prometheus & host agent telemetry",
        ),
        Source(
            id="src_config",
            name="Terraform Config",
            kind=SourceKind.CONFIG,
            trust=SOURCE_TRUST_DEFAULTS[SourceKind.CONFIG],
            notes="Declarative infrastructure-as-code state",
        ),
        Source(
            id="src_docs",
            name="Architecture Runbook",
            kind=SourceKind.DOCUMENT,
            trust=SOURCE_TRUST_DEFAULTS[SourceKind.DOCUMENT],
            notes="Verified engineering documentation",
        ),
        Source(
            id="src_engineer_alice",
            name="Alice (Staff SRE)",
            kind=SourceKind.HUMAN,
            trust=SOURCE_TRUST_DEFAULTS[SourceKind.HUMAN],
            notes="On-call platform reliability engineer",
        ),
        Source(
            id="src_engineer_bob",
            name="Bob (Backend Lead)",
            kind=SourceKind.HUMAN,
            trust=SOURCE_TRUST_DEFAULTS[SourceKind.HUMAN],
            notes="Core services engineering lead",
        ),
        Source(
            id="src_chat",
            name="Slack #ops-random",
            kind=SourceKind.CHAT,
            trust=SOURCE_TRUST_DEFAULTS[SourceKind.CHAT],
            notes="Informal team chat channel",
        ),
        Source(
            id="src_unknown",
            name="Unverified Note",
            kind=SourceKind.UNKNOWN,
            trust=SOURCE_TRUST_DEFAULTS[SourceKind.UNKNOWN],
            notes="Legacy unattributed snippet",
        ),
    ]
    session.add_all(sources)

    entities = [
        Entity(
            id="ent_server_a",
            name="Server A",
            type="server",
            aliases=["server-a", "srv-a", "prod-app-01"],
            created_at=t_60d,
        ),
        Entity(
            id="ent_deploy_script",
            name="Deploy Script",
            type="script",
            aliases=["deploy.sh", "deployment pipeline", "ci-deploy"],
            created_at=t_60d,
        ),
        Entity(
            id="ent_primary_db",
            name="Primary DB",
            type="database",
            aliases=["postgres-main", "main-db", "primary-db"],
            created_at=t_60d,
        ),
        Entity(
            id="ent_auth_service",
            name="Auth Service",
            type="service",
            aliases=["auth-svc", "auth"],
            created_at=t_30d,
        ),
    ]
    session.add_all(entities)
    session.flush()

    dec_create_py310 = Decision(
        id="dec_seed_01",
        incoming_claim={"subject": "Server A", "attribute": "python_version", "value": "3.10"},
        action=DecisionAction.CREATE,
        reason="Initial baseline fact recorded from Terraform Config.",
        rule_id="R0",
        rule_path=RulePath.RULE,
        score_breakdown={"source_trust": 0.95, "confidence": 0.95},
        created_at=t_60d,
    )
    dec_replace_py312 = Decision(
        id="dec_seed_02",
        incoming_claim={"subject": "Server A", "attribute": "python_version", "value": "3.12"},
        action=DecisionAction.REPLACE,
        reason="Newer valid_from from trusted engineer replaced Python 3.10.",
        rule_id="R3",
        rule_path=RulePath.RULE,
        score_breakdown={"new_trust": 0.75, "old_trust": 0.95, "trust_delta": -0.20},
        target_memory_id="mem_srv_py_310",
        created_at=t_7d,
    )
    dec_create_deploy = Decision(
        id="dec_seed_03",
        incoming_claim={"subject": "Deploy Script", "attribute": "python_requirement", "value": "Python 3.10"},
        action=DecisionAction.CREATE,
        reason="Recorded requirement from Architecture Runbook.",
        rule_id="R0",
        rule_path=RulePath.RULE,
        score_breakdown={"source_trust": 0.85, "confidence": 0.85},
        created_at=t_30d,
    )
    dec_coexist_staging = Decision(
        id="dec_seed_04",
        incoming_claim={
            "subject": "Server A",
            "attribute": "python_version",
            "value": "3.11",
            "context": {"env": "staging"},
        },
        action=DecisionAction.COEXIST,
        reason="Context differs on discriminating key 'env' (staging vs prod).",
        rule_id="R2",
        rule_path=RulePath.RULE,
        score_breakdown={"discriminating_key": "env"},
        created_at=t_14d,
    )
    dec_reject_chat = Decision(
        id="dec_seed_05",
        incoming_claim={"subject": "Server A", "attribute": "python_version", "value": "3.9"},
        action=DecisionAction.REJECT,
        reason="Low-trust chat claim (0.55) contradicted active memory without newer timestamp.",
        rule_id="R5",
        rule_path=RulePath.RULE,
        score_breakdown={"incoming_trust": 0.55, "existing_trust": 0.75},
        target_memory_id="mem_srv_py_312",
        created_at=t_2d,
    )
    dec_dispute_db = Decision(
        id="dec_seed_06",
        incoming_claim={"subject": "Primary DB", "attribute": "engine_version", "value": "PostgreSQL 16"},
        action=DecisionAction.DISPUTED,
        reason="Equal-trust human sources reported PostgreSQL 15 vs PostgreSQL 16 concurrently.",
        rule_id="R7",
        rule_path=RulePath.RULE,
        score_breakdown={"alice_trust": 0.75, "bob_trust": 0.75},
        target_memory_id="mem_db_pg15",
        created_at=t_1d,
    )
    session.add_all(
        [
            dec_create_py310,
            dec_replace_py312,
            dec_create_deploy,
            dec_coexist_staging,
            dec_reject_chat,
            dec_dispute_db,
        ]
    )
    session.flush()

    memories = [
        Memory(
            id="mem_srv_py_310",
            entity_id="ent_server_a",
            attribute="python_version",
            value="3.10",
            value_text="3.10",
            valid_from=t_60d,
            valid_to=t_7d,
            recorded_at=t_60d,
            superseded_at=t_7d,
            status=MemoryStatus.HISTORICAL,
            confidence=0.95,
            confidence_breakdown={"base": 0.95, "source": "Terraform Config"},
            context={"env": "prod"},
            source_id="src_config",
            decision_id=dec_create_py310.id,
        ),
        Memory(
            id="mem_srv_py_312",
            entity_id="ent_server_a",
            attribute="python_version",
            value="3.12",
            value_text="3.12",
            valid_from=t_7d,
            valid_to=None,
            recorded_at=t_7d,
            superseded_at=None,
            status=MemoryStatus.CURRENT,
            confidence=0.84,
            confidence_breakdown={"base": 0.75, "corroboration": 0.09},
            context={"env": "prod"},
            source_id="src_engineer_alice",
            supersedes_id="mem_srv_py_310",
            decision_id=dec_replace_py312.id,
        ),
        Memory(
            id="mem_srv_py_staging",
            entity_id="ent_server_a",
            attribute="python_version",
            value="3.11",
            value_text="3.11",
            valid_from=t_14d,
            valid_to=None,
            recorded_at=t_14d,
            superseded_at=None,
            status=MemoryStatus.CURRENT,
            confidence=0.95,
            confidence_breakdown={"base": 0.95, "source": "Terraform Config"},
            context={"env": "staging"},
            source_id="src_config",
            decision_id=dec_coexist_staging.id,
        ),
        Memory(
            id="mem_srv_py_rejected",
            entity_id="ent_server_a",
            attribute="python_version",
            value="3.9",
            value_text="3.9",
            valid_from=t_30d,
            valid_to=None,
            recorded_at=t_2d,
            superseded_at=t_2d,
            status=MemoryStatus.REJECTED,
            confidence=0.55,
            confidence_breakdown={"base": 0.55, "rejected_by": "R5"},
            context={"env": "prod"},
            source_id="src_chat",
            decision_id=dec_reject_chat.id,
        ),
        Memory(
            id="mem_deploy_req",
            entity_id="ent_deploy_script",
            attribute="python_requirement",
            value="Python 3.10",
            value_text="Python 3.10",
            valid_from=t_30d,
            valid_to=None,
            recorded_at=t_30d,
            superseded_at=None,
            status=MemoryStatus.STALE,
            confidence=0.85,
            confidence_breakdown={"base": 0.85, "stale_penalty": 0.0},
            context={"env": "prod"},
            source_id="src_docs",
            decision_id=dec_create_deploy.id,
            stale_reason="Depends on Server A python_version, which changed from 3.10 to 3.12.",
        ),
        Memory(
            id="mem_db_pg15",
            entity_id="ent_primary_db",
            attribute="engine_version",
            value="PostgreSQL 15",
            value_text="PostgreSQL 15",
            valid_from=t_14d,
            valid_to=None,
            recorded_at=t_1d,
            superseded_at=None,
            status=MemoryStatus.DISPUTED,
            confidence=0.60,
            confidence_breakdown={"base": 0.75, "contradiction_penalty": -0.15},
            context={"env": "prod"},
            source_id="src_engineer_alice",
            decision_id=dec_dispute_db.id,
        ),
        Memory(
            id="mem_db_pg16",
            entity_id="ent_primary_db",
            attribute="engine_version",
            value="PostgreSQL 16",
            value_text="PostgreSQL 16",
            valid_from=t_14d,
            valid_to=None,
            recorded_at=t_1d,
            superseded_at=None,
            status=MemoryStatus.DISPUTED,
            confidence=0.60,
            confidence_breakdown={"base": 0.75, "contradiction_penalty": -0.15},
            context={"env": "prod"},
            source_id="src_engineer_bob",
            decision_id=dec_dispute_db.id,
        ),
        Memory(
            id="mem_auth_tls",
            entity_id="ent_auth_service",
            attribute="tls_mode",
            value="TLS 1.3",
            value_text="TLS 1.3",
            valid_from=t_30d,
            valid_to=None,
            recorded_at=t_30d,
            superseded_at=None,
            status=MemoryStatus.CURRENT,
            confidence=0.95,
            confidence_breakdown={"base": 0.95, "source": "Fleet Monitor"},
            context={"env": "prod", "region": "EU"},
            source_id="src_monitoring",
        ),
    ]
    session.add_all(memories)
    session.flush()

    dep = Dependency(
        id="dep_deploy_py",
        from_memory_id="mem_srv_py_312",
        to_memory_id="mem_deploy_req",
        kind=DependencyKind.REQUIRES,
        strength=1.0,
        inferred=False,
        status=DependencyStatus.CONFIRMED,
        created_at=t_30d,
    )
    contradiction = Contradiction(
        id="ctr_db_pg",
        memory_a="mem_db_pg15",
        memory_b="mem_db_pg16",
        reason="Conflicting PostgreSQL engine version claims from Alice and Bob.",
        resolved=False,
        created_at=t_1d,
    )
    session.add_all([dep, contradiction])
    session.flush()

    append_event(
        session,
        EventType.MEMORY_CREATED,
        {"memory_id": "mem_srv_py_310", "entity": "Server A", "value": "3.10"},
        at=t_60d,
    )
    append_event(
        session,
        EventType.MEMORY_SUPERSEDED,
        {
            "old_memory_id": "mem_srv_py_310",
            "new_memory_id": "mem_srv_py_312",
            "decision_id": dec_replace_py312.id,
        },
        at=t_7d,
    )
    append_event(
        session,
        EventType.MEMORY_MARKED_STALE,
        {
            "memory_id": "mem_deploy_req",
            "reason": "Depends on Server A python_version, which changed from 3.10 to 3.12.",
        },
        at=t_7d,
    )
    append_event(
        session,
        EventType.CONTRADICTION_RECORDED,
        {
            "contradiction_id": contradiction.id,
            "memory_a": "mem_db_pg15",
            "memory_b": "mem_db_pg16",
        },
        at=t_1d,
    )
    append_event(
        session,
        EventType.DEMO_SEEDED,
        {"entities": len(entities), "memories": len(memories), "sources": len(sources)},
        at=now,
    )

    session.commit()
    return {
        "entities": len(entities),
        "sources": len(sources),
        "memories": len(memories),
        "dependencies": 1,
        "contradictions": 1,
        "decisions": 6,
    }
