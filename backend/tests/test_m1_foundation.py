"""Tests for Milestone 1: Foundation (DB schema, events, LLM provider, /health, seed loader)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.events import EventType, append_event, event_bus, list_events
from app.db.models import SOURCE_TRUST_DEFAULTS, Memory, MemoryStatus, SourceKind
from app.db.seed import load_seed_data
from app.llm import (
    AnthropicProvider,
    LLMProviderError,
    LLMStructuredOutputError,
    MockProvider,
    OpenAIProvider,
    get_llm_provider,
)
from app.schemas import AdjudicationOutput


def test_schema_tables_and_foreign_keys(db_engine: Engine, db_session: Session) -> None:
    inspector = inspect(db_engine)
    tables = set(inspector.get_table_names())
    expected = {
        "entities",
        "sources",
        "decisions",
        "memories",
        "dependencies",
        "contradictions",
        "events",
    }
    assert expected.issubset(tables)

    fk_enabled = db_session.execute(text("PRAGMA foreign_keys")).scalar()
    assert fk_enabled == 1


def test_source_trust_defaults_match_spec() -> None:
    assert SOURCE_TRUST_DEFAULTS[SourceKind.MONITORING] == 0.95
    assert SOURCE_TRUST_DEFAULTS[SourceKind.CONFIG] == 0.95
    assert SOURCE_TRUST_DEFAULTS[SourceKind.DOCUMENT] == 0.85
    assert SOURCE_TRUST_DEFAULTS[SourceKind.HUMAN] == 0.75
    assert SOURCE_TRUST_DEFAULTS[SourceKind.CHAT] == 0.55
    assert SOURCE_TRUST_DEFAULTS[SourceKind.UNKNOWN] == 0.40


def test_append_only_event_log_and_bus(db_session: Session) -> None:
    received: list[dict] = []
    unsub = event_bus.subscribe(received.append)
    try:
        e1 = append_event(db_session, EventType.FACT_INGESTED, {"raw": "fact 1"}, publish=True)
        e2 = append_event(db_session, EventType.CLAIM_EXTRACTED, {"attr": "version"}, publish=True)
        db_session.commit()

        assert e1.seq == 1
        assert e2.seq == 2
        assert len(received) == 2
        assert received[1]["seq"] == 2

        all_events = list_events(db_session)
        assert [e.seq for e in all_events] == [1, 2]

        filtered = list_events(db_session, since_seq=1)
        assert [e.id for e in filtered] == [e2.id]
    finally:
        unsub()


def test_llm_provider_factory_and_missing_keys() -> None:
    mock_provider = get_llm_provider(Settings(llm_provider="mock"))
    assert isinstance(mock_provider, MockProvider)

    anthropic_provider = get_llm_provider(Settings(llm_provider="anthropic", anthropic_api_key=None))
    assert isinstance(anthropic_provider, AnthropicProvider)
    with pytest.raises(LLMProviderError):
        anthropic_provider.complete("hello")

    openai_provider = get_llm_provider(Settings(llm_provider="openai", openai_api_key=None))
    assert isinstance(openai_provider, OpenAIProvider)
    with pytest.raises(LLMProviderError):
        openai_provider.complete("hello")


def test_mock_provider_structured_output_and_retry() -> None:
    provider = MockProvider()

    # First attempt invalid JSON inside fence, second attempt valid fenced JSON
    provider.queue_response("not valid json at all")
    provider.queue_response(
        "```json\n"
        + json.dumps(
            {
                "action": "REPLACE",
                "reason": "Newer release confirmed.",
                "confidence": 0.9,
                "target_memory_id": "mem_123",
            }
        )
        + "\n```"
    )

    result, _prompt, _raw = provider.complete_structured(
        prompt="Adjudicate conflict",
        response_model=AdjudicationOutput,
        max_retries=1,
    )
    assert result.action == "REPLACE"
    assert result.confidence == 0.9
    assert result.target_memory_id == "mem_123"
    assert provider.call_count == 2

    # Exhaust retries -> raises LLMStructuredOutputError
    provider.queue_response("{bad")
    provider.queue_response("{still_bad")
    with pytest.raises(LLMStructuredOutputError):
        provider.complete_structured(
            prompt="Adjudicate conflict",
            response_model=AdjudicationOutput,
            max_retries=1,
        )


def test_seed_loader_and_health_endpoint(client: TestClient, db_session: Session) -> None:
    # Empty state /health
    empty_resp = client.get("/health")
    assert empty_resp.status_code == 200
    empty_data = empty_resp.json()
    assert empty_data["status"] == "ok"
    assert empty_data["llm_provider"] == "mock"
    assert empty_data["database"] == "connected"
    assert empty_data["counts"]["memories"] == 0

    # Load seed data twice with reset=True -> idempotent counts
    load_seed_data(db_session, reset=True)
    summary = load_seed_data(db_session, reset=True)
    assert summary["entities"] == 4
    assert summary["sources"] == 7
    assert summary["memories"] == 8

    # Verify bi-temporal fields and statuses exist
    historical = db_session.query(Memory).filter(Memory.status == MemoryStatus.HISTORICAL).one()
    assert historical.valid_to is not None
    assert historical.superseded_at is not None

    # /health reflects seeded database state
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["counts"]["entities"] == 4
    assert data["counts"]["memories"] == 8
    assert data["counts"]["current"] == 3
    assert data["counts"]["historical"] == 1
    assert data["counts"]["stale"] == 1
    assert data["counts"]["disputed"] == 2
    assert data["counts"]["rejected"] == 1
    assert data["counts"]["dependencies"] == 1
    assert data["counts"]["contradictions"] == 1
    assert data["counts"]["decisions"] == 6
    assert data["counts"]["events"] == 5
