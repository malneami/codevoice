from __future__ import annotations

import asyncio
from dataclasses import asdict
from typing import Any, Dict, Optional

from fastapi import WebSocket

from .event_bus import Event


class RealtimeConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[int, tuple[WebSocket, asyncio.Queue[Dict[str, Any]], str, Optional[str]]] = {}

    async def connect(self, websocket: WebSocket, channel: str, session_id: Optional[str]) -> int:
        await websocket.accept()
        queue: asyncio.Queue[Dict[str, Any]] = asyncio.Queue(maxsize=100)
        connection_id = id(websocket)
        self._connections[connection_id] = (websocket, queue, channel, session_id)
        await queue.put({"type": "connection.ready", "channel": channel, "session_id": session_id})
        return connection_id

    def disconnect(self, connection_id: int) -> None:
        self._connections.pop(connection_id, None)

    def publish(self, event: Event) -> None:
        message = {"type": "event", "event": asdict(event)}
        code_id = event.payload.get("code_id")
        stale_connections: list[int] = []

        for connection_id, (_, queue, channel, session_id) in self._connections.items():
            if session_id and code_id and session_id != code_id:
                continue
            if not self._should_receive(channel, event.topic):
                continue
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                stale_connections.append(connection_id)

        for connection_id in stale_connections:
            self.disconnect(connection_id)

    async def send_loop(self, connection_id: int) -> None:
        while connection_id in self._connections:
            websocket, queue, _, _ = self._connections[connection_id]
            try:
                message = await asyncio.wait_for(queue.get(), timeout=15)
                await websocket.send_json(message)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "heartbeat"})

    @staticmethod
    def _should_receive(channel: str, topic: str) -> bool:
        if channel == "command-center":
            return topic.startswith(("session.", "role.", "report.", "announcement.", "voice."))
        if channel == "room-screen":
            return topic.startswith(("session.", "role.", "cpr.", "medication.", "recorder.", "trigger.", "announcement."))
        if channel == "mobile":
            return topic.startswith(("role.", "trigger.", "medication.", "announcement."))
        return channel == "all"
