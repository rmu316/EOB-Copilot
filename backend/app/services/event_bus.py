"""In-process pub/sub for pipeline events.

Each job gets an asyncio queue; the SSE endpoint subscribes to it and
forwards events to the client. For horizontal scaling swap this for
Redis Pub/Sub — the interface is deliberately narrow.
"""
from __future__ import annotations

import asyncio
import logging
from typing import AsyncIterator

from app.schemas.events import PipelineEvent

log = logging.getLogger(__name__)


class EventBus:
    def __init__(self) -> None:
        # job_id -> list of subscriber queues
        self._subscribers: dict[str, list[asyncio.Queue[PipelineEvent]]] = {}
        # job_id -> historical events (so latecomers get a replay)
        self._history: dict[str, list[PipelineEvent]] = {}
        self._lock = asyncio.Lock()

    async def publish(self, event: PipelineEvent) -> None:
        async with self._lock:
            self._history.setdefault(event.job_id, []).append(event)
            subs = list(self._subscribers.get(event.job_id, []))
        for q in subs:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                log.warning("Dropping event for %s — subscriber queue full", event.job_id)

    async def subscribe(self, job_id: str) -> AsyncIterator[PipelineEvent]:
        queue: asyncio.Queue[PipelineEvent] = asyncio.Queue(maxsize=256)
        async with self._lock:
            self._subscribers.setdefault(job_id, []).append(queue)
            # Replay past events so a late-connecting client catches up.
            for ev in self._history.get(job_id, []):
                queue.put_nowait(ev)
        try:
            while True:
                ev = await queue.get()
                yield ev
                if ev.stage in ("done", "error"):
                    return
        finally:
            async with self._lock:
                lst = self._subscribers.get(job_id, [])
                if queue in lst:
                    lst.remove(queue)

    def history(self, job_id: str) -> list[PipelineEvent]:
        return list(self._history.get(job_id, []))


_event_bus = EventBus()


def get_event_bus() -> EventBus:
    return _event_bus
