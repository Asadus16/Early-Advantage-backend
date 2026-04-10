"""In-memory WebSocket connection manager.

Tracks active connections per user and broadcasts JSON payloads.
For multi-server deployments, swap the dict for a Redis pub/sub.
"""

from collections import defaultdict

from fastapi import WebSocket


class ConnectionManager:
    def __init__(self) -> None:
        self._active: dict[str, set[WebSocket]] = defaultdict(set)

    async def connect(self, user_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._active[user_id].add(websocket)

    def disconnect(self, user_id: str, websocket: WebSocket) -> None:
        if user_id in self._active:
            self._active[user_id].discard(websocket)
            if not self._active[user_id]:
                del self._active[user_id]

    async def send_to_user(self, user_id: str, payload: dict) -> None:
        if user_id not in self._active:
            return

        dead: list[WebSocket] = []
        for ws in self._active[user_id]:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)

        for ws in dead:
            self._active[user_id].discard(ws)


manager = ConnectionManager()
