"""Live delivery to connected sockets.

Process-local: a message is pushed to sockets held by *this* worker. With several workers a
recipient connected elsewhere still gets it by polling `GET .../messages?after=`, which the
app does as a fallback, so nothing is lost, only delayed.
"""

import asyncio
from collections import defaultdict
from typing import Any

from fastapi import WebSocket


class Hub:
    def __init__(self) -> None:
        self._sockets: dict[str, set[WebSocket]] = defaultdict(set)

    def add(self, user_id: str, ws: WebSocket) -> None:
        self._sockets[user_id].add(ws)

    def remove(self, user_id: str, ws: WebSocket) -> None:
        self._sockets[user_id].discard(ws)
        if not self._sockets[user_id]:
            self._sockets.pop(user_id, None)

    async def publish(self, user_ids: list[str], event: dict[str, Any]) -> None:
        async def send(ws: WebSocket) -> None:
            try:
                await asyncio.wait_for(ws.send_json(event), timeout=3)
            except Exception:  # a dead socket must not stop delivery to the others
                pass

        targets = [ws for uid in set(user_ids) for ws in list(self._sockets.get(uid, ()))]
        await asyncio.gather(*(send(ws) for ws in targets))


hub = Hub()
