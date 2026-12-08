"""Append-only event log and lightweight subscriber bus."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Event, utc_now


class EventType(StrEnum):
    """Canonical append-only event names emitted by MemoryMesh."""

    FACT_INGESTED = "FACT_INGESTED"
    CLAIM_EXTRACTED = "CLAIM_EXTRACTED"
    DECISION_MADE = "DECISION_MADE"
    MEMORY_CREATED = "MEMORY_CREATED"
    MEMORY_UPDATED = "MEMORY_UPDATED"
    MEMORY_SUPERSEDED = "MEMORY_SUPERSEDED"
    MEMORY_DISPUTED = "MEMORY_DISPUTED"
    MEMORY_REJECTED = "MEMORY_REJECTED"
    DEPENDENCY_ADDED = "DEPENDENCY_ADDED"
    DEPENDENCY_UPDATED = "DEPENDENCY_UPDATED"
    MEMORY_MARKED_STALE = "MEMORY_MARKED_STALE"
    MEMORY_REVERIFIED = "MEMORY_REVERIFIED"
    CONTRADICTION_RECORDED = "CONTRADICTION_RECORDED"
    DEMO_SEEDED = "DEMO_SEEDED"
    SYSTEM_RESET = "SYSTEM_RESET"


EventListener = Callable[[dict[str, Any]], None]


class EventBus:
    """In-process pub/sub registry for broadcasting committed events to listeners."""

    def __init__(self) -> None:
        self._listeners: list[EventListener] = []

    def subscribe(self, listener: EventListener) -> Callable[[], None]:
        """Register a listener and return an unsubscribe callback."""
        self._listeners.append(listener)

        def _unsubscribe() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return _unsubscribe

    def publish(self, event_dict: dict[str, Any]) -> None:
        """Notify all active listeners without letting one bad subscriber break others."""
        for listener in list(self._listeners):
            try:
                listener(event_dict)
            except Exception:
                continue


event_bus = EventBus()


def serialize_event(evt: Event) -> dict[str, Any]:
    """Convert an Event ORM row into a JSON-serializable dictionary."""
    return {
        "id": evt.id,
        "seq": evt.seq,
        "type": evt.type,
        "payload": evt.payload,
        "at": evt.at.isoformat() if evt.at else None,
    }


def append_event(
    session: Session,
    event_type: str | EventType,
    payload: dict[str, Any] | None = None,
    at: datetime | None = None,
    publish: bool = False,
) -> Event:
    """Append an immutable event row to the events table with monotonic seq."""
    max_seq = session.scalar(select(func.max(Event.seq)))
    next_seq = (max_seq or 0) + 1

    evt = Event(
        seq=next_seq,
        type=str(event_type),
        payload=payload or {},
        at=at or utc_now(),
    )
    session.add(evt)
    session.flush()

    if publish:
        event_bus.publish(serialize_event(evt))

    return evt


def list_events(
    session: Session,
    since_seq: int | None = None,
    event_type: str | None = None,
    limit: int = 100,
) -> list[Event]:
    """Read events in chronological sequence order."""
    stmt = select(Event).order_by(Event.seq.asc())
    if since_seq is not None:
        stmt = stmt.where(Event.seq > since_seq)
    if event_type is not None:
        stmt = stmt.where(Event.type == event_type)
    stmt = stmt.limit(limit)
    return list(session.scalars(stmt).all())
