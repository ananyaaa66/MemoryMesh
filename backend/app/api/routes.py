"""HTTP API routes and SSE stream for MemoryMesh."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import __version__
from app.core.config import get_settings
from app.core.events import EventType, append_event, list_events, serialize_event
from app.core.sse import sse_broadcaster
from app.db.migrations import reset_db
from app.db.models import (
    Contradiction,
    Decision,
    Dependency,
    DependencyKind,
    DependencyStatus,
    Entity,
    Event,
    Memory,
    MemoryStatus,
    Source,
)
from app.db.seed import load_seed_data
from app.db.session import get_db
from app.engine.ingest import ingest_fact, serialize_decision, serialize_memory
from app.engine.propagator import add_dependency, reverify_memory, update_dependency_status
from app.engine.retriever import answer_query
from app.engine.temporal import build_memory_inspector_payload, query_memories_bitemporal
from app.llm import get_llm_provider
from app.schemas import (
    DecisionSummary,
    HealthCounts,
    HealthResponse,
    IngestRequest,
    IngestResponse,
    QueryRequest,
    QueryResponse,
)

router = APIRouter()


class CreateDependencyRequest(BaseModel):
    """Request payload for POST /dependencies."""

    from_memory_id: str
    to_memory_id: str
    kind: str = DependencyKind.REQUIRES
    strength: float = Field(default=1.0, ge=0.0, le=1.0)


@router.get("/health", response_model=HealthResponse, tags=["system"])
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Return service health, active LLM provider, and current memory store counts."""
    settings = get_settings()
    provider = get_llm_provider(settings)

    status_rows = db.execute(select(Memory.status, func.count(Memory.id)).group_by(Memory.status)).all()
    status_map = {str(status): int(count) for status, count in status_rows}

    counts = HealthCounts(
        entities=int(db.scalar(select(func.count(Entity.id))) or 0),
        memories=sum(status_map.values()),
        current=status_map.get(MemoryStatus.CURRENT, 0),
        historical=status_map.get(MemoryStatus.HISTORICAL, 0),
        stale=status_map.get(MemoryStatus.STALE, 0),
        disputed=status_map.get(MemoryStatus.DISPUTED, 0),
        rejected=status_map.get(MemoryStatus.REJECTED, 0),
        sources=int(db.scalar(select(func.count(Source.id))) or 0),
        dependencies=int(db.scalar(select(func.count(Dependency.id))) or 0),
        contradictions=int(db.scalar(select(func.count(Contradiction.id))) or 0),
        decisions=int(db.scalar(select(func.count(Decision.id))) or 0),
        events=int(db.scalar(select(func.count(Event.id))) or 0),
    )

    return HealthResponse(
        status="ok",
        version=__version__,
        llm_provider=provider.name,
        llm_model=provider.model,
        database="connected",
        counts=counts,
    )


@router.post("/ingest", response_model=IngestResponse, tags=["memory"])
def ingest_endpoint(payload: IngestRequest, db: Session = Depends(get_db)) -> IngestResponse:
    """Ingest a free-text or structured claim into MemoryMesh."""
    if not payload.text and payload.claim is None:
        raise HTTPException(status_code=422, detail="Either 'text' or 'claim' must be provided.")
    llm = get_llm_provider()
    return ingest_fact(db, payload, llm=llm)


@router.get("/graph", tags=["graph"])
def get_graph(
    as_of: datetime | None = Query(default=None),
    known_at: datetime | None = Query(default=None),
    status: str | None = Query(default=None),
    entity: str | None = Query(default=None),
    source: str | None = Query(default=None),
    context: str | None = Query(default=None, description="Optional JSON dict or key=value filter"),
    include_rejected: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return bi-temporally projected graph nodes, edges, and timeline bounds."""
    ctx_filter: dict[str, Any] | None = None
    if context:
        try:
            parsed = json.loads(context)
            if isinstance(parsed, dict):
                ctx_filter = parsed
        except json.JSONDecodeError:
            if "=" in context:
                k, v = context.split("=", 1)
                ctx_filter = {k.strip(): v.strip()}

    entity_id: str | None = None
    if entity:
        ent_obj = db.scalar(select(Entity).where((Entity.id == entity) | (Entity.name == entity)))
        if ent_obj is None:
            return {"nodes": [], "edges": [], "timeline_bounds": {"min_at": None, "max_at": None}}
        entity_id = ent_obj.id

    projected = query_memories_bitemporal(
        db,
        entity_id=entity_id,
        as_of=as_of,
        known_at=known_at,
        status_filter=status,
        source_filter=source,
        context_filter=ctx_filter,
        include_rejected=include_rejected,
    )

    visible_mem_ids = {m.id for m, _ in projected}
    visible_entity_ids = {m.entity_id for m, _ in projected}

    entities = list(db.scalars(select(Entity)).all())
    nodes: list[dict[str, Any]] = []
    for ent in entities:
        if (entity_id or status or source or ctx_filter or as_of or known_at) and ent.id not in visible_entity_ids:
            continue
        nodes.append(
            {
                "id": ent.id,
                "node_type": "entity",
                "label": ent.name,
                "entity_type": ent.type,
                "aliases": ent.aliases or [],
            }
        )

    for mem, proj_status in projected:
        nodes.append(
            {
                "id": mem.id,
                "node_type": "memory",
                "label": f"{mem.attribute}: {mem.value_text}",
                "entity_id": mem.entity_id,
                "entity_name": mem.entity.name,
                "attribute": mem.attribute,
                "value": mem.value,
                "value_text": mem.value_text,
                "status": proj_status,
                "confidence": round(float(mem.confidence), 4),
                "context": mem.context or {},
                "source_name": mem.source.name,
                "source_kind": mem.source.kind,
                "source_trust": round(float(mem.source.trust), 4),
                "valid_from": mem.valid_from.isoformat(),
                "valid_to": mem.valid_to.isoformat() if mem.valid_to else None,
                "recorded_at": mem.recorded_at.isoformat(),
                "superseded_at": mem.superseded_at.isoformat() if mem.superseded_at else None,
                "stale_reason": mem.stale_reason,
                "decision_id": mem.decision_id,
            }
        )

    edges: list[dict[str, Any]] = []
    for mem, _ in projected:
        edges.append(
            {
                "id": f"belong_{mem.id}",
                "source": mem.id,
                "target": mem.entity_id,
                "kind": "belongs_to",
            }
        )
        if mem.supersedes_id and mem.supersedes_id in visible_mem_ids:
            edges.append(
                {
                    "id": f"sup_{mem.id}",
                    "source": mem.id,
                    "target": mem.supersedes_id,
                    "kind": "supersedes",
                }
            )

    deps = list(
        db.scalars(
            select(Dependency).where(Dependency.status != DependencyStatus.DISMISSED)
        ).all()
    )
    for dep in deps:
        if dep.from_memory_id in visible_mem_ids and dep.to_memory_id in visible_mem_ids:
            edges.append(
                {
                    "id": dep.id,
                    "source": dep.from_memory_id,
                    "target": dep.to_memory_id,
                    "kind": "dependency",
                    "dep_kind": dep.kind,
                    "inferred": dep.inferred,
                    "status": dep.status,
                    "strength": dep.strength,
                }
            )

    ctrs = list(db.scalars(select(Contradiction)).all())
    for ctr in ctrs:
        if ctr.memory_a in visible_mem_ids and ctr.memory_b in visible_mem_ids:
            edges.append(
                {
                    "id": ctr.id,
                    "source": ctr.memory_a,
                    "target": ctr.memory_b,
                    "kind": "contradiction",
                    "reason": ctr.reason,
                    "resolved": ctr.resolved,
                }
            )

    all_dates = list(db.execute(select(Memory.valid_from, Memory.recorded_at)).all())
    flat_dates = [dt for pair in all_dates for dt in pair if dt is not None]
    min_at = min(flat_dates).isoformat() if flat_dates else None
    max_at = max(flat_dates).isoformat() if flat_dates else None

    return {
        "nodes": nodes,
        "edges": edges,
        "timeline_bounds": {"min_at": min_at, "max_at": max_at},
    }


@router.get("/memories/{memory_id}", tags=["memory"])
def get_memory_detail(memory_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return full inspector payload for a memory."""
    payload = build_memory_inspector_payload(db, memory_id)
    if payload is None:
        raise HTTPException(status_code=404, detail=f"Memory '{memory_id}' not found.")
    return payload


@router.post("/memories/{memory_id}/reverify", tags=["memory"])
def reverify_memory_endpoint(memory_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Mark a stale memory as current again."""
    mem = reverify_memory(db, memory_id)
    if mem is None:
        raise HTTPException(status_code=404, detail=f"Memory '{memory_id}' not found.")
    return serialize_memory(mem).model_dump(mode="json")


@router.post("/query", response_model=QueryResponse, tags=["retrieval"])
def query_endpoint(payload: QueryRequest, db: Session = Depends(get_db)) -> QueryResponse:
    """Answer a question over MemoryMesh with bi-temporal filters, warnings, and why-chain."""
    llm = get_llm_provider()
    return answer_query(db, payload, llm=llm)


@router.get("/decisions", response_model=list[DecisionSummary], tags=["decisions"])
def list_decisions(limit: int = Query(default=50, ge=1, le=200), db: Session = Depends(get_db)) -> list[DecisionSummary]:
    """List recent conflict decisions in reverse chronological order."""
    rows = list(db.scalars(select(Decision).order_by(Decision.created_at.desc()).limit(limit)).all())
    return [serialize_decision(d) for d in rows]


@router.get("/decisions/{decision_id}/trace", tags=["decisions"])
def get_decision_trace(decision_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return full rule/LLM trace and score breakdown for a decision."""
    dec = db.get(Decision, decision_id)
    if dec is None:
        raise HTTPException(status_code=404, detail=f"Decision '{decision_id}' not found.")
    return {
        "id": dec.id,
        "incoming_claim": dec.incoming_claim,
        "action": dec.action,
        "reason": dec.reason,
        "rule_id": dec.rule_id,
        "rule_path": dec.rule_path,
        "score_breakdown": dec.score_breakdown,
        "rule_trace": dec.rule_trace,
        "llm_prompt": dec.llm_prompt,
        "llm_response": dec.llm_response,
        "target_memory_id": dec.target_memory_id,
        "created_at": dec.created_at.isoformat(),
    }


@router.post("/dependencies", tags=["dependencies"])
def create_dependency_endpoint(payload: CreateDependencyRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Explicitly link two memories with a dependency edge."""
    if not db.get(Memory, payload.from_memory_id) or not db.get(Memory, payload.to_memory_id):
        raise HTTPException(status_code=404, detail="One or both referenced memory IDs were not found.")
    dep = add_dependency(
        db,
        from_memory_id=payload.from_memory_id,
        to_memory_id=payload.to_memory_id,
        kind=payload.kind,
        strength=payload.strength,
        inferred=False,
    )
    db.commit()
    db.refresh(dep)
    return {
        "id": dep.id,
        "from_memory_id": dep.from_memory_id,
        "to_memory_id": dep.to_memory_id,
        "kind": dep.kind,
        "strength": dep.strength,
        "inferred": dep.inferred,
        "status": dep.status,
    }


@router.post("/dependencies/{dependency_id}/confirm", tags=["dependencies"])
def confirm_dependency_endpoint(dependency_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Confirm an inferred dependency edge."""
    dep = update_dependency_status(db, dependency_id, DependencyStatus.CONFIRMED)
    if dep is None:
        raise HTTPException(status_code=404, detail=f"Dependency '{dependency_id}' not found.")
    return {"id": dep.id, "status": dep.status, "inferred": dep.inferred}


@router.post("/dependencies/{dependency_id}/dismiss", tags=["dependencies"])
def dismiss_dependency_endpoint(dependency_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Dismiss an inferred dependency edge."""
    dep = update_dependency_status(db, dependency_id, DependencyStatus.DISMISSED)
    if dep is None:
        raise HTTPException(status_code=404, detail=f"Dependency '{dependency_id}' not found.")
    return {"id": dep.id, "status": dep.status, "inferred": dep.inferred}


@router.get("/events", tags=["events"])
def get_events(
    since_seq: int | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """Return append-only audit events."""
    return [serialize_event(e) for e in list_events(db, since_seq=since_seq, limit=limit)]


@router.get("/events/stream", tags=["events"])
async def stream_events(
    since_seq: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Server-Sent Events (SSE) live stream of MemoryMesh mutations."""
    initial = [serialize_event(e) for e in list_events(db, since_seq=since_seq, limit=50)] if since_seq is not None else []
    return StreamingResponse(
        sse_broadcaster.stream(initial_events=initial),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@router.post("/demo/load", tags=["demo"])
def demo_load(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Reset and load the curated MemoryMesh demo dataset."""
    summary = load_seed_data(db, reset=True)
    return {"status": "loaded", "summary": summary}


@router.post("/demo/reset", tags=["demo"])
def demo_reset(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Clear all graph data and emit a SYSTEM_RESET event."""
    reset_db(db.get_bind())
    append_event(db, EventType.SYSTEM_RESET, {"reason": "User reset workspace"}, at=datetime.now(timezone.utc), publish=True)
    db.commit()
    return {"status": "reset"}


@router.get("/benchmark/results", tags=["benchmark"])
def get_benchmark_results() -> dict[str, Any]:
    """Return latest benchmark results (running deterministic mock suite if not yet cached)."""
    from benchmark.run import RESULTS_PATH, run_benchmark

    if RESULTS_PATH.exists():
        return json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    return run_benchmark(use_mock=True, save=True)


@router.post("/benchmark/run", tags=["benchmark"])
def run_benchmark_endpoint(use_mock: bool = Query(default=True)) -> dict[str, Any]:
    """Execute the 60-case benchmark against B1 & B2 baselines and persist results.json."""
    from benchmark.run import run_benchmark

    return run_benchmark(use_mock=use_mock, save=True)
