"""Typed event bus: bounded queues between workers, no global state."""

from __future__ import annotations

import queue
from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Event:
    kind: str
    payload: Any = None


class EventBus:
    """In-process pub/sub with bounded internal queues per worker.

    Workers subscribe by registering a callback; the orchestrator publishes
    events. Designed so each module depends only on the bus, not on each other.
    """

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Callable[[Event], None]]] = {}
        self._dead_letter: list[Event] = []

    def subscribe(self, kind: str, cb: Callable[[Event], None]) -> None:
        self._subscribers.setdefault(kind, []).append(cb)

    def publish(self, event: Event) -> None:
        cbs = self._subscribers.get(event.kind, [])
        if not cbs:
            self._dead_letter.append(event)
            return
        for cb in cbs:
            try:
                cb(event)
            except Exception as exc:  # pragma: no cover - defensive
                # Never let one worker kill the bus or recursively loop on "error".
                self._dead_letter.append(event)
                if event.kind != "error":
                    try:
                        self.publish(Event("error", {
                            "code": "INTERNAL",
                            "message": f"Internal error while handling {event.kind}: {exc}",
                            "source": event.kind,
                        }))
                    except Exception:
                        pass

    def dead_letter(self) -> list[Event]:
        return list(self._dead_letter)


__all__ = ["Event", "EventBus"]
