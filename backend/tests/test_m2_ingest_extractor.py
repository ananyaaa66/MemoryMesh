"""Tests for Milestone 2: Claim extraction, entity alias resolution, and ingestion storage."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.events import EventType, list_events
from app.db.models import Entity, Memory
from app.db.seed import load_seed_data
from app.engine.entities import resolve_or_create_entity
from app.engine.extractor import extract_claim
from app.engine.ingest import ingest_fact
from app.llm.mock import MockProvider
from app.schemas import IngestRequest


def test_extract_deterministic_patterns() -> None:
    c1 = extract_claim(
        text="Server A uses Python 3.10 [env=prod]",
        source="Terraform Config",
        source_kind="config",
    )
    assert c1.subject == "Server A"
    assert c1.attribute == "python_version"
    assert c1.value == "3.10"
    assert c1.context == {"env": "prod"}

    c2 = extract_claim(
        text="2026-03-01T10:00:00Z [INFO] Server A migrated to Python 3.12 since 2026-03-01",
        source="Alice",
        source_kind="human",
    )
    assert c2.subject == "Server A"
    assert c2.attribute == "python_version"
    assert c2.value == "3.12"
    assert c2.valid_from == datetime(2026, 3, 1, 0, 0, tzinfo=timezone.utc)

    c3 = extract_claim(
        text="Deploy Script requires Python 3.10",
        source="Runbook",
        source_kind="document",
    )
    assert c3.subject == "Deploy Script"
    assert c3.attribute == "python_requirement"
    assert len(c3.inferred_dependencies) == 1
    assert c3.inferred_dependencies[0].target_subject == "Server A"
    assert c3.inferred_dependencies[0].target_value == "3.10"

    c4 = extract_claim(
        text="Staging runs Python 3.11",
        source="Terraform Config",
        source_kind="config",
    )
    assert c4.subject == "Server A"
    assert c4.attribute == "python_version"
    assert c4.value == "3.11"
    assert c4.context["env"] == "staging"


def test_extract_llm_fallback_for_unstructured_text() -> None:
    mock = MockProvider()
    mock.queue_response(
        json.dumps(
            {
                "subject": "Cache Cluster",
                "attribute": "eviction_policy",
                "value": "allkeys-lru",
                "context": {"env": "prod"},
                "inferred_dependencies": [],
            }
        )
    )
    claim = extract_claim(
        text="Ops switched cache eviction behavior over to allkeys-lru earlier today.",
        source="Alice",
        source_kind="human",
        llm=mock,
    )
    assert claim.subject == "Cache Cluster"
    assert claim.attribute == "eviction_policy"
    assert claim.value == "allkeys-lru"
    assert mock.call_count == 1


def test_entity_alias_resolution(db_session: Session) -> None:
    load_seed_data(db_session, reset=True)

    ent1, created1 = resolve_or_create_entity(db_session, "server-a")
    ent2, created2 = resolve_or_create_entity(db_session, "SRV_A")
    ent3, created3 = resolve_or_create_entity(db_session, "Payment Gateway")

    assert created1 is False
    assert created2 is False
    assert ent1.id == "ent_server_a"
    assert ent2.id == "ent_server_a"
    assert created3 is True
    assert ent3.type == "service"


def test_ingest_fact_and_api_endpoint(client: TestClient, db_session: Session) -> None:
    res = ingest_fact(
        db_session,
        IngestRequest(
            text="Worker Node uses Python 3.12",
            source="Terraform Config",
            source_kind="config",
            context={"env": "prod"},
        ),
        llm=MockProvider(),
    )
    assert res.primary_memory is not None
    assert res.primary_memory.entity_name == "Worker Node"
    assert res.primary_memory.attribute == "python_version"
    assert res.primary_memory.value == "3.12"
    assert res.primary_memory.source_trust == 0.95

    events = list_events(db_session)
    types = [e.type for e in events]
    assert EventType.FACT_INGESTED in types
    assert EventType.CLAIM_EXTRACTED in types
    assert EventType.MEMORY_CREATED in types

    # Structured claim via HTTP POST /ingest resolving alias "worker-node"
    resp = client.post(
        "/ingest",
        json={
            "claim": {"subject": "worker-node", "attribute": "region", "value": "eu-west-1"},
            "source": "Alice",
            "source_kind": "human",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["primary_memory"]["entity_id"] == res.primary_memory.entity_id
    assert body["primary_memory"]["attribute"] == "region"
    assert db_session.query(Entity).count() == 1
    assert db_session.query(Memory).count() == 2
