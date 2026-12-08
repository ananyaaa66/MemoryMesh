"""Ingestion orchestrator tying extraction, entity/source resolution, conflict resolution, and events."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.events import EventType, append_event
from app.db.models import Decision, Memory
from app.engine.entities import infer_source_kind, resolve_or_create_entity, resolve_or_create_source
from app.engine.extractor import extract_claim
from app.engine.propagator import create_inferred_dependencies, propagate_staleness
from app.engine.resolver import resolve_claim
from app.llm.base import BaseLLMProvider
from app.schemas import DecisionSummary, IngestRequest, IngestResponse, MemorySummary, SourceKindLiteral


def serialize_memory(mem: Memory) -> MemorySummary:
    """Convert an ORM Memory (with loaded entity and source) into a MemorySummary schema."""
    return MemorySummary(
        id=mem.id,
        entity_id=mem.entity_id,
        entity_name=mem.entity.name,
        attribute=mem.attribute,
        value=mem.value,
        value_text=mem.value_text,
        status=mem.status,  # type: ignore[arg-type]
        confidence=round(float(mem.confidence), 4),
        confidence_breakdown=dict(mem.confidence_breakdown or {}),
        context=dict(mem.context or {}),
        valid_from=mem.valid_from,
        valid_to=mem.valid_to,
        recorded_at=mem.recorded_at,
        superseded_at=mem.superseded_at,
        source_id=mem.source_id,
        source_name=mem.source.name,
        source_kind=mem.source.kind,
        source_trust=round(float(mem.source.trust), 4),
        supersedes_id=mem.supersedes_id,
        decision_id=mem.decision_id,
        stale_reason=mem.stale_reason,
    )


def serialize_decision(dec: Decision) -> DecisionSummary:
    """Convert an ORM Decision into a DecisionSummary schema."""
    return DecisionSummary(
        id=dec.id,
        action=dec.action,  # type: ignore[arg-type]
        reason=dec.reason,
        rule_id=dec.rule_id,
        rule_path=dec.rule_path,  # type: ignore[arg-type]
        score_breakdown=dict(dec.score_breakdown or {}),
        target_memory_id=dec.target_memory_id,
        rule_trace=list(dec.rule_trace or []),
        created_at=dec.created_at,
    )


def ingest_fact(
    session: Session,
    request: IngestRequest,
    llm: BaseLLMProvider | None = None,
    publish_events: bool = True,
) -> IngestResponse:
    """Ingest a fact, extract its Claim, resolve conflicts, and persist graph mutations."""
    now = request.observed_at or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    source = resolve_or_create_source(
        session,
        source_name=request.source,
        source_kind=request.source_kind,
        source_trust=request.source_trust,
    )
    resolved_kind: SourceKindLiteral = infer_source_kind(source.name, source.kind)  # type: ignore[assignment]

    append_event(
        session,
        EventType.FACT_INGESTED,
        {
            "text": request.text,
            "claim": request.claim,
            "source": source.name,
            "source_kind": source.kind,
            "context": request.context,
        },
        at=now,
        publish=publish_events,
    )

    claim = extract_claim(
        text=request.text,
        claim_data=request.claim,
        source=source.name,
        source_kind=resolved_kind,
        context=request.context,
        valid_from=request.valid_from,
        llm=llm,
    )

    entity, entity_created = resolve_or_create_entity(session, claim.subject)
    claim.subject = entity.name

    append_event(
        session,
        EventType.CLAIM_EXTRACTED,
        {
            "entity_id": entity.id,
            "entity_created": entity_created,
            "claim": claim.model_dump(mode="json"),
        },
        at=now,
        publish=publish_events,
    )

    res = resolve_claim(
        session=session,
        entity=entity,
        source=source,
        claim=claim,
        now=now,
        llm=llm,
        publish_events=publish_events,
    )

    inferred_dep_ids: list[str] = []
    if res.primary_memory is not None and res.decision.action in ("CREATE", "COEXIST", "REPLACE", "MODIFY"):
        created_deps = create_inferred_dependencies(
            session=session,
            source_memory=res.primary_memory,
            claim=claim,
            now=now,
            publish_events=publish_events,
        )
        inferred_dep_ids = [d.id for d in created_deps]

    stale_memories = []
    if res.changed_source_memory is not None and res.change_summary is not None:
        stale_memories = propagate_staleness(
            session=session,
            old_memory_id=res.changed_source_memory.id,
            new_memory_id=res.primary_memory.id if res.primary_memory else None,
            reason_summary=f"{entity.name} {claim.attribute} {res.change_summary}",
            now=now,
            publish_events=publish_events,
        )

    session.commit()
    for mem in res.affected_memories:
        session.refresh(mem)
    for smem in stale_memories:
        session.refresh(smem)

    return IngestResponse(
        claim=claim,
        decision=serialize_decision(res.decision),
        primary_memory=serialize_memory(res.primary_memory) if res.primary_memory else None,
        affected_memories=[serialize_memory(m) for m in res.affected_memories],
        stale_memories=[serialize_memory(m) for m in stale_memories],
        inferred_dependencies_created=inferred_dep_ids,
    )
