"""HTTP API routes for MemoryMesh."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import __version__
from app.core.config import get_settings
from app.db.models import (
    Contradiction,
    Decision,
    Dependency,
    Entity,
    Event,
    Memory,
    MemoryStatus,
    Source,
)
from app.db.session import get_db
from app.llm import get_llm_provider
from app.schemas import HealthCounts, HealthResponse

router = APIRouter()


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
