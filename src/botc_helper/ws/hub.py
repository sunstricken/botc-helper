from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi import WebSocket

from botc_helper.engine.manager import RoomRuntime
from botc_helper.engine.views import board_view, player_view, st_view
from botc_helper.models.script import ScriptDefinition


@dataclass(eq=False)
class ClientConnection:
    """Single authenticated WebSocket client."""

    ws: WebSocket
    role: Literal["st", "player", "board"]
    seat_num: int | None = None
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def send_json(self, payload: dict[str, Any]) -> bool:
        async with self.send_lock:
            try:
                await self.ws.send_json(payload)
                return True
            except Exception:
                return False


class ConnectionHub:
    """Per-room WebSocket connection pool and view-filtered broadcaster."""

    def __init__(self) -> None:
        self._rooms: dict[str, set[ClientConnection]] = {}

    def register(self, code: str, conn: ClientConnection) -> None:
        self._rooms.setdefault(code, set()).add(conn)

    def unregister(self, code: str, conn: ClientConnection) -> None:
        conns = self._rooms.get(code)
        if not conns:
            return
        conns.discard(conn)
        if not conns:
            self._rooms.pop(code, None)

    def has_seat_connection(self, code: str, seat_num: int) -> bool:
        for conn in self._rooms.get(code, set()):
            if conn.role == "player" and conn.seat_num == seat_num:
                return True
        return False

    def active_room_codes(self) -> set[str]:
        return set(self._rooms.keys())

    async def send_state(
        self,
        conn: ClientConnection,
        rt: RoomRuntime,
        script: ScriptDefinition,
        catalog_roles: dict[str, Any] | None = None,
    ) -> bool:
        room = rt.room
        if conn.role == "st":
            view = st_view(
                room,
                script,
                can_undo=len(rt.undo_stack) > 0,
                can_redo=len(rt.redo_stack) > 0,
                catalog_roles=catalog_roles,
            )
        elif conn.role == "player" and conn.seat_num is not None:
            seat = next((s for s in room.seats if s.seat_num == conn.seat_num), None)
            if seat is None:
                return False
            view = player_view(room, seat, script, catalog_roles=catalog_roles)
        else:
            view = board_view(room, script, catalog_roles=catalog_roles)
        return await conn.send_json(
            {"type": "state", "version": room.version, "view": view}
        )

    async def broadcast_room(
        self,
        rt: RoomRuntime,
        script: ScriptDefinition,
        catalog_roles: dict[str, Any] | None = None,
    ) -> None:
        code = rt.room.code
        conns = list(self._rooms.get(code, set()))
        if not conns:
            return
        results = await asyncio.gather(
            *(self.send_state(conn, rt, script, catalog_roles=catalog_roles) for conn in conns),
            return_exceptions=True,
        )
        for conn, res in zip(conns, results):
            if res is False or isinstance(res, Exception):
                self.unregister(code, conn)

    async def disconnect_seat(self, code: str, seat_num: int) -> None:
        conns = [
            c
            for c in list(self._rooms.get(code, set()))
            if c.role == "player" and c.seat_num == seat_num
        ]
        for conn in conns:
            self.unregister(code, conn)
            try:
                await conn.ws.close(code=4002, reason="座位已解绑")
            except Exception:
                pass
