from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Set


@dataclass
class Event:
    topic: str
    payload: Dict[str, Any]
    occurred_at: int
    idempotency_key: Optional[str] = None


class EventBus:
    def __init__(self) -> None:
        self._handlers: Dict[str, List[Callable[[Event], None]]] = {}
        self._seen_keys: Set[str] = set()
        self.history: List[Event] = []

    def subscribe(self, topic: str, handler: Callable[[Event], None]) -> None:
        self._handlers.setdefault(topic, []).append(handler)

    def publish(self, event: Event) -> bool:
        if event.idempotency_key and event.idempotency_key in self._seen_keys:
            return False
        if event.idempotency_key:
            self._seen_keys.add(event.idempotency_key)
        self.history.append(event)
        handlers = [*self._handlers.get(event.topic, []), *self._handlers.get("*", [])]
        for handler in handlers:
            handler(event)
        return True
