"""Tests for Milestone 6: Context/time-aware hybrid retrieval, warnings, and why-chain."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.db.seed import load_seed_data
from app.engine.ingest import ingest_fact
from app.engine.retriever import answer_query
from app.schemas import IngestRequest, QueryRequest


def test_retrieval_query_types_and_warnings(db_session: Session) -> None:
    load_seed_data(db_session, reset=True)

    # 1. Current value + downstream staleness warning
    res_now = answer_query(
        db_session,
        QueryRequest(question="What is Server A running in prod and can I trust it?"),
    )
    assert "3.12" in res_now.answer
    assert res_now.supporting_memory_ids
    assert any("STALE" in w or "stale" in w.lower() for w in res_now.warnings)
    assert len(res_now.why_chain) >= 1

    # 2. Context-aware query (staging -> 3.11)
    res_staging = answer_query(
        db_session,
        QueryRequest(question="What Python version is Server A running in staging?"),
    )
    assert "3.11" in res_staging.answer

    # 3. Stale query
    res_stale = answer_query(db_session, QueryRequest(question="What is stale?"))
    assert "Deploy Script" in res_stale.answer
    assert len(res_stale.supporting_memories) == 1

    # 4. Disputed query
    res_disputed = answer_query(db_session, QueryRequest(question="What is disputed?"))
    assert "Primary DB" in res_disputed.answer
    assert len(res_disputed.supporting_memories) == 2

    # 5. Why query
    res_why = answer_query(
        db_session,
        QueryRequest(question="Why do we believe Server A runs Python 3.12?", context={"env": "prod"}),
    )
    assert "3.12" in res_why.answer
    assert res_why.why_chain[0].rule_id == "R3"

    # 6. History query
    res_hist = answer_query(
        db_session,
        QueryRequest(question="Show history of Server A python version", context={"env": "prod"}),
    )
    assert "3.10" in res_hist.answer and "3.12" in res_hist.answer


def test_retrieval_as_of_and_semantic_fallback(db_session: Session) -> None:
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    t1 = datetime(2026, 3, 1, tzinfo=timezone.utc)
    ingest_fact(
        db_session,
        IngestRequest(
            text="Gateway Service uses TLS 1.2",
            source="Terraform Config",
            source_kind="config",
            valid_from=t0,
            observed_at=t0,
        ),
    )
    ingest_fact(
        db_session,
        IngestRequest(
            text="Gateway Service migrated to TLS 1.3",
            source="Fleet Monitor",
            source_kind="monitoring",
            valid_from=t1,
            observed_at=t1,
        ),
    )

    as_of_jan = answer_query(
        db_session,
        QueryRequest(question="What was Gateway Service running as of 2026-01-15?"),
    )
    assert "TLS 1.2" in as_of_jan.answer

    # Semantic fallback when entity name and attribute aren't matched literally
    semantic = answer_query(
        db_session,
        QueryRequest(question="Which service transport mode is currently configured?"),
    )
    assert semantic.retrieval_method == "hybrid_semantic"
    assert len(semantic.supporting_memories) >= 1
    assert semantic.supporting_memories[0].value_text == "TLS 1.3"
