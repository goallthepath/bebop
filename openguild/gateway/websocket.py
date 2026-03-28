"""WebSocket connection manager — typed events, broadcast, per-client state."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime

import structlog
from fastapi import WebSocket, WebSocketDisconnect

log = structlog.get_logger()


class WSConnection:
    """A single WebSocket connection with metadata."""

    __slots__ = ("ws", "client_id", "connected_at", "subscriptions")

    def __init__(self, ws: WebSocket, client_id: str):
        self.ws = ws
        self.client_id = client_id
        self.connected_at = datetime.utcnow()
        self.subscriptions: set[str] = {"*"}  # subscribe to all by default

    async def send(self, event: dict) -> bool:
        try:
            await self.ws.send_text(json.dumps(event))
            return True
        except Exception:
            return False


class WebSocketHub:
    """Manages all WebSocket connections to the Bebop UI."""

    def __init__(self):
        self._connections: dict[str, WSConnection] = {}
        self._event_count = 0

    @property
    def client_count(self) -> int:
        return len(self._connections)

    async def connect(self, ws: WebSocket, client_id: str) -> WSConnection:
        await ws.accept()
        conn = WSConnection(ws, client_id)
        self._connections[client_id] = conn
        log.info("ws_client_connected", client=client_id, total=self.client_count)
        await self.broadcast({"type": "system", "event": "client_connected", "client": client_id, "total": self.client_count})
        return conn

    async def disconnect(self, client_id: str) -> None:
        if client_id in self._connections:
            del self._connections[client_id]
            log.info("ws_client_disconnected", client=client_id, total=self.client_count)

    async def broadcast(self, event: dict) -> int:
        """Send event to all connected clients. Returns number of successful sends."""
        self._event_count += 1
        event["_seq"] = self._event_count
        event["_ts"] = datetime.utcnow().isoformat()

        disconnected = []
        sent = 0
        for cid, conn in self._connections.items():
            # Check subscription filter
            event_channel = event.get("channel", "*")
            if "*" not in conn.subscriptions and event_channel not in conn.subscriptions:
                continue
            if not await conn.send(event):
                disconnected.append(cid)
            else:
                sent += 1

        for cid in disconnected:
            await self.disconnect(cid)

        return sent

    async def send_to(self, client_id: str, event: dict) -> bool:
        conn = self._connections.get(client_id)
        if conn:
            return await conn.send(event)
        return False

    async def listen(self, conn: WSConnection, on_message) -> None:
        """Listen for messages from a client until disconnect."""
        try:
            while True:
                data = await conn.ws.receive_text()
                try:
                    msg = json.loads(data)
                    await on_message(conn.client_id, msg)
                except json.JSONDecodeError:
                    await conn.send({"type": "error", "message": "invalid JSON"})
        except WebSocketDisconnect:
            await self.disconnect(conn.client_id)

    def get_stats(self) -> dict:
        return {
            "clients": self.client_count,
            "total_events": self._event_count,
            "connections": [
                {"client_id": c.client_id, "connected_at": c.connected_at.isoformat()}
                for c in self._connections.values()
            ],
        }
