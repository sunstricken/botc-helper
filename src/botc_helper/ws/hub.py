from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi import WebSocket

from botc_helper.engine.manager import RoomRuntime
from botc_helper.engine.views import (
    board_view,
    endgame_reveal,
    player_view,
    public_base,
    st_view,
)
from botc_helper.models.script import ScriptDefinition


@dataclass(eq=False)
class ClientConnection:
    """Single authenticated WebSocket client."""

    ws: WebSocket
    role: Literal["st", "player", "board"]
    seat_num: int | None = None
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_activity_ts: float = field(default_factory=time.monotonic)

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

    def total_connections(self) -> int:
        return sum(len(conns) for conns in self._rooms.values())

    def room_connection_count(self, code: str) -> int:
        return len(self._rooms.get(code, set()))

    def _build_view_for_conn(
        self,
        conn: ClientConnection,
        rt: RoomRuntime,
        script: ScriptDefinition,
        catalog_roles: dict[str, Any] | None = None,
        script_public: dict[str, Any] | None = None,
        script_full: dict[str, Any] | None = None,
        catalog_specials: dict[str, list[dict[str, Any]]] | None = None,
        precomputed_base: dict[str, Any] | None = None,
        precomputed_reveal: dict[str, Any] | None | object = ...,
        cached_st_view: dict[str, Any] | None = None,
        cached_board_view: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        room = rt.room
        if conn.role == "st":
            if cached_st_view is not None:
                return cached_st_view
            return st_view(
                room,
                script,
                can_undo=len(rt.undo_stack) > 0,
                can_redo=len(rt.redo_stack) > 0,
                catalog_roles=catalog_roles,
                catalog_specials=catalog_specials,
                script_full=script_full,
            )
        if conn.role == "player" and conn.seat_num is not None:
            seat = next((s for s in room.seats if s.seat_num == conn.seat_num), None)
            if seat is None:
                return None
            return player_view(
                room,
                seat,
                script,
                catalog_roles=catalog_roles,
                script_public=script_public,
                precomputed_base=precomputed_base,
                precomputed_reveal=precomputed_reveal,
            )
        if cached_board_view is not None:
            return cached_board_view
        return board_view(
            room,
            script,
            catalog_roles=catalog_roles,
            script_public=script_public,
            precomputed_base=precomputed_base,
            precomputed_reveal=precomputed_reveal,
        )

    async def send_state(
        self,
        conn: ClientConnection,
        rt: RoomRuntime,
        script: ScriptDefinition,
        catalog_roles: dict[str, Any] | None = None,
        script_public: dict[str, Any] | None = None,
        script_full: dict[str, Any] | None = None,
        catalog_specials: dict[str, list[dict[str, Any]]] | None = None,
    ) -> bool:
        view = self._build_view_for_conn(
            conn,
            rt,
            script,
            catalog_roles=catalog_roles,
            script_public=script_public,
            script_full=script_full,
            catalog_specials=catalog_specials,
        )
        if view is None:
            return False
        return await conn.send_json(
            {"type": "state", "version": rt.room.version, "view": view}
        )

    async def broadcast_room(
        self,
        rt: RoomRuntime,
        script: ScriptDefinition,
        catalog_roles: dict[str, Any] | None = None,
        script_public: dict[str, Any] | None = None,
        script_full: dict[str, Any] | None = None,
        catalog_specials: dict[str, list[dict[str, Any]]] | None = None,
    ) -> None:
        code = rt.room.code
        conns = list(self._rooms.get(code, set()))
        if not conns:
            return

        room = rt.room
        has_public = any(c.role != "st" for c in conns)
        has_board = any(c.role == "board" for c in conns)
        has_st = any(c.role == "st" for c in conns)

        shared_base: dict[str, Any] | None = None
        shared_reveal: dict[str, Any] | None | object = ...
        if has_public:
            shared_base = public_base(
                room, script, catalog_roles=catalog_roles, script_public=script_public
            )
            shared_reveal = endgame_reveal(room, script, catalog_roles=catalog_roles)

        cached_st = (
            st_view(
                room,
                script,
                can_undo=len(rt.undo_stack) > 0,
                can_redo=len(rt.redo_stack) > 0,
                catalog_roles=catalog_roles,
                catalog_specials=catalog_specials,
                script_full=script_full,
            )
            if has_st
            else None
        )
        cached_board = (
            board_view(
                room,
                script,
                catalog_roles=catalog_roles,
                script_public=script_public,
                precomputed_base=shared_base,
                precomputed_reveal=shared_reveal,
            )
            if has_board
            else None
        )

        st_payload = (
            {"type": "state", "version": room.version, "view": cached_st}
            if cached_st is not None
            else None
        )
        board_payload = (
            {"type": "state", "version": room.version, "view": cached_board}
            if cached_board is not None
            else None
        )

        async def _send_one(conn: ClientConnection) -> bool:
            if conn.role == "st" and st_payload is not None:
                return await conn.send_json(st_payload)
            if conn.role == "board" and board_payload is not None:
                return await conn.send_json(board_payload)
            view = self._build_view_for_conn(
                conn,
                rt,
                script,
                catalog_roles=catalog_roles,
                script_public=script_public,
                precomputed_base=shared_base,
                precomputed_reveal=shared_reveal,
            )
            if view is None:
                return False
            return await conn.send_json(
                {"type": "state", "version": room.version, "view": view}
            )

        results = await asyncio.gather(
            *(_send_one(conn) for conn in conns),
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

    async def close_room(
        self,
        code: str,
        reason: str = "房间已解散",
        close_code: int = 4010,
    ) -> None:
        """Notify and disconnect all clients in a room and clear its pool."""
        conns = list(self._rooms.pop(code, set()))
        if not conns:
            return
        payload = {"type": "room_closed", "reason": reason}

        async def _close_one(conn: ClientConnection) -> None:
            await conn.send_json(payload)
            try:
                await conn.ws.close(code=close_code, reason=reason)
            except Exception:
                pass

        await asyncio.gather(*(_close_one(c) for c in conns), return_exceptions=True)
