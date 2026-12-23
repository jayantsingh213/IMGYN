"""Bounded thread-to-async batch event broadcaster."""

from __future__ import annotations

import asyncio
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

_COALESCIBLE = {"batch_progress", "worker_update", "queue_update", "memory_update"}


@dataclass(eq=False)
class EventSubscription:
    batch_id: str
    queue: asyncio.Queue[dict[str, Any]]


class BatchEventHub:
    """Fan out worker-thread events without blocking workers or growing queues.

    Each batch has a bounded pending deque and each socket has a bounded async
    queue. At most one event-loop callback is scheduled per batch at a time.
    Frequent metric events are coalesced when back-pressure occurs; lifecycle
    events displace old events rather than block image workers.
    """

    def __init__(self, *, queue_size: int = 64, pending_size: int = 128, max_clients_per_batch: int = 32) -> None:
        self.queue_size = queue_size
        self.pending_size = pending_size
        self.max_clients_per_batch = max_clients_per_batch
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subscribers: dict[str, set[EventSubscription]] = {}
        self._pending: dict[str, deque[dict[str, Any]]] = {}
        self._scheduled: set[str] = set()

    async def subscribe(self, batch_id: str) -> EventSubscription | None:
        """Create a bounded subscription on the calling event loop."""
        loop = asyncio.get_running_loop()
        with self._lock:
            clients = self._subscribers.setdefault(batch_id, set())
            if len(clients) >= self.max_clients_per_batch:
                if not clients:
                    self._subscribers.pop(batch_id, None)
                return None
            self._loop = loop
            subscription = EventSubscription(batch_id, asyncio.Queue(maxsize=self.queue_size))
            clients.add(subscription)
            return subscription

    def unsubscribe(self, subscription: EventSubscription) -> None:
        with self._lock:
            clients = self._subscribers.get(subscription.batch_id)
            if clients is not None:
                clients.discard(subscription)
                if not clients:
                    self._subscribers.pop(subscription.batch_id, None)
                    self._pending.pop(subscription.batch_id, None)
                    self._scheduled.discard(subscription.batch_id)

    def publish(self, batch_id: str, event_type: str, data: dict[str, Any]) -> None:
        """Publish from any thread using one coalesced loop callback."""
        event = {
            "type": event_type,
            "batch_id": batch_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }
        with self._lock:
            if not self._subscribers.get(batch_id):
                return
            pending = self._pending.setdefault(batch_id, deque())
            self._append_bounded(pending, event)
            if batch_id in self._scheduled:
                return
            loop = self._loop
            if loop is None or loop.is_closed():
                return
            self._scheduled.add(batch_id)
        try:
            loop.call_soon_threadsafe(self._drain, batch_id)
        except RuntimeError:
            with self._lock:
                self._scheduled.discard(batch_id)

    def _drain(self, batch_id: str) -> None:
        with self._lock:
            events = list(self._pending.pop(batch_id, ()))
            self._scheduled.discard(batch_id)
            subscribers = tuple(self._subscribers.get(batch_id, ()))
        for subscription in subscribers:
            for event in events:
                queue = subscription.queue
                if queue.full():
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    queue.put_nowait(event)
                except asyncio.QueueFull:
                    # A disconnect or a simultaneous drain can only lose an
                    # update for this subscriber; other subscribers continue.
                    continue

    def _append_bounded(self, events: deque[dict[str, Any]], event: dict[str, Any]) -> None:
        event_type = event["type"]
        if event_type in _COALESCIBLE:
            for index in range(len(events) - 1, -1, -1):
                if events[index]["type"] == event_type:
                    events[index] = event
                    return
        if len(events) >= self.pending_size:
            removable = next((index for index, item in enumerate(events) if item["type"] in _COALESCIBLE), 0)
            del events[removable]
        events.append(event)

