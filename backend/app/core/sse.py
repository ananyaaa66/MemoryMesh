"""Server-Sent Events (SSE) broadcaster bridging synchronous EventBus publications to async clients."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from app.core.events import event_bus


class SSEBroadcaster:
    """Manages connected async SSE subscriber queues."""

    def __init__(self) -> None:
        self._subscribers: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = set()
        self._registered = False

    def ensure_registered(self) -> None:
        """Attach this broadcaster to the global EventBus once."""
        if not self._registered:
            event_bus.subscribe(self._on_event)
            self._registered = True

    def _on_event(self, payload: dict[str, Any]) -> None:
        """Deliver an event safely across threads to every connected SSE client queue."""
        for loop, queue in list(self._subscribers):
            if loop.is_closed():
                self._subscribers.discard((loop, queue))
                continue
            try:
                loop.call_soon_threadsafe(queue.put_nowait, payload)
            except RuntimeError:
                self._subscribers.discard((loop, queue))

    async def stream(self, initial_events: list[dict[str, Any]] | None = None) -> AsyncIterator[str]:
        """Yield SSE-formatted event frames starting with optional catch-up events."""
        self.ensure_registered()
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        entry = (loop, queue)
        self._subscribers.add(entry)
        try:
            for evt in initial_events or []:
                yield _format_sse(evt)
            while True:
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield _format_sse(evt)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            self._subscribers.discard(entry)


def _format_sse(evt: dict[str, Any]) -> str:
    """Format an event dict as a standard SSE frame."""
    event_name = evt.get("type", "message")
    event_id = evt.get("seq", "")
    data = json.dumps(evt)
    return f"id: {event_id}\nevent: {event_name}\ndata: {data}\n\n"


sse_broadcaster = SSEBroadcaster()
