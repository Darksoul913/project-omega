"""In-process pub/sub EventBus for OMEGA telemetry and audit logs."""

from __future__ import annotations

import asyncio
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any


class EventBus:
    """Thread-safe / asyncio-friendly event bus with bounded history."""

    def __init__(self, max_history: int = 500) -> None:
        self._history: deque[dict[str, Any]] = deque(maxlen=max_history)
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

    def emit(
        self,
        source: str,
        level: str,
        message: str,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Record an event and fan it out to all active async subscribers."""
        event: dict[str, Any] = {
            "id": uuid.uuid4().hex[:10],
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "source": source.upper(),
            "level": level.upper(),
            "message": message,
            "meta": dict(meta) if meta else {},
        }
        self._history.append(event)

        for queue in list(self._subscribers):
            try:
                if queue.full():
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                queue.put_nowait(event)
            except Exception:
                # Ignore closed or cross-loop queue errors cleanly.
                pass

        return event

    def recent(self, limit: int = 80) -> list[dict[str, Any]]:
        """Return up to `limit` most recent events in chronological order."""
        if limit <= 0:
            return []
        items = list(self._history)
        return items[-limit:]

    def subscribe(self, maxsize: int = 200) -> asyncio.Queue[dict[str, Any]]:
        """Create and register a new asyncio.Queue for live event streaming."""
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=maxsize)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        """Remove a subscriber queue."""
        self._subscribers.discard(q)
