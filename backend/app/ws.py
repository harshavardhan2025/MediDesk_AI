import asyncio
import json
from typing import Any
from fastapi import WebSocket


class DashboardWSManager:
    def __init__(self):
        self.connections: list[WebSocket] = []
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_loop(self, loop: asyncio.AbstractEventLoop | None):
        self._loop = loop

    async def connect(self, websocket: WebSocket):
        self._loop = asyncio.get_running_loop()
        await websocket.accept()
        self.connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.connections:
            self.connections.remove(websocket)

    async def broadcast(self, event_type: str, payload: dict[str, Any]):
        dead = []
        msg = json.dumps({"event": event_type, "data": payload})
        for ws in list(self.connections):
            try:
                await ws.send_text(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    def broadcast_sync(self, event_type: str, payload: dict[str, Any]):
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.broadcast(event_type, payload))
            return
        except RuntimeError:
            pass
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self.broadcast(event_type, payload), self._loop)


ws_manager = DashboardWSManager()
