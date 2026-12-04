"""In-process WebSocket fan-out.

This manager only knows the sockets connected to *this* API process. Status changes from
REST ingestion (same process) are broadcast; status changes found by Celery workers (other
processes) are not, until Redis pub/sub is added. See "Known Limitations" in the README.
"""

import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self) -> None:
        self.active: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self.active.discard(websocket)

    async def broadcast(self, message: dict[str, Any]) -> int:
        """Send to every client; drop clients whose socket has gone away. Returns deliveries."""
        delivered = 0
        for ws in list(self.active):
            try:
                await ws.send_json(message)
                delivered += 1
            except Exception:
                logger.info("dropping dead websocket")
                self.disconnect(ws)
        return delivered


manager = ConnectionManager()
