from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from botc_helper.engine.commands import Actor, CommandError, dispatch
from botc_helper.engine.manager import RoomManager
from botc_helper.ws.hub import ClientConnection, ConnectionHub


class _ActionBucket:
    """Per-connection token bucket limiting WebSocket action frequency."""

    def __init__(self, capacity: float = 30.0, refill_per_sec: float = 3.0) -> None:
        self.capacity = capacity
        self.refill_per_sec = refill_per_sec
        self.tokens = capacity
        self.last_ts = time.monotonic()

    def allow(self) -> bool:
        now = time.monotonic()
        elapsed = max(0.0, now - self.last_ts)
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_per_sec)
        self.last_ts = now
        if self.tokens < 1.0:
            return False
        self.tokens -= 1.0
        return True


async def _heartbeat_loop(
    conn: ClientConnection,
    interval: int,
    pong_timeout: int,
) -> None:
    try:
        while True:
            await asyncio.sleep(interval)
            if pong_timeout > 0 and time.monotonic() - conn.last_activity_ts > pong_timeout:
                try:
                    await conn.ws.close(code=1001, reason="心跳超时")
                except Exception:
                    pass
                break
            ok = await conn.send_json({"type": "ping"})
            if not ok:
                break
    except asyncio.CancelledError:
        pass


async def handle_websocket(
    websocket: WebSocket,
    code: str,
    manager: RoomManager,
    hub: ConnectionHub,
) -> None:
    """Authenticate and serve a per-room WebSocket connection."""
    await websocket.accept()
    rt = manager.get_room(code)
    if rt is None:
        await websocket.send_json({"type": "error", "detail": "房间不存在或已解散"})
        await websocket.close(code=4004, reason="房间不存在")
        return

    if hub.total_connections() >= manager.settings.max_ws_total:
        await websocket.send_json({"type": "error", "detail": "当前连接数已达上限，请稍后再试"})
        await websocket.close(code=4029, reason="连接数已满")
        return

    if hub.room_connection_count(rt.room.code) >= manager.settings.max_ws_per_room:
        await websocket.send_json({"type": "error", "detail": "当前房间连接数已达上限，请稍后再试"})
        await websocket.close(code=4029, reason="房间连接数已满")
        return

    try:
        auth_msg: dict[str, Any] = await asyncio.wait_for(
            websocket.receive_json(), timeout=15.0
        )
    except Exception:
        await websocket.close(code=4001, reason="鉴权超时")
        return

    if auth_msg.get("type") != "auth":
        await websocket.send_json({"type": "error", "detail": "首条消息必须为 auth"})
        await websocket.close(code=4001, reason="鉴权失败")
        return

    role = auth_msg.get("role")
    token = auth_msg.get("token")
    conn: ClientConnection | None = None

    if role == "st":
        if not manager.verify_st_token(rt.room, token):
            await websocket.send_json({"type": "error", "detail": "说书人密钥无效"})
            await websocket.close(code=4001, reason="鉴权失败")
            return
        conn = ClientConnection(ws=websocket, role="st")
    elif role == "player":
        seat = manager.find_seat_by_token(rt.room, token)
        if seat is None:
            await websocket.send_json({"type": "error", "detail": "玩家会话无效或已被解绑"})
            await websocket.close(code=4001, reason="鉴权失败")
            return
        conn = ClientConnection(ws=websocket, role="player", seat_num=seat.seat_num)
    elif role == "board":
        conn = ClientConnection(ws=websocket, role="board")
    else:
        await websocket.send_json({"type": "error", "detail": "无效的连接角色"})
        await websocket.close(code=4001, reason="鉴权失败")
        return

    # Re-check caps right before registering to close TOCTOU window during auth wait
    if (
        hub.total_connections() >= manager.settings.max_ws_total
        or hub.room_connection_count(rt.room.code) >= manager.settings.max_ws_per_room
    ):
        await websocket.send_json({"type": "error", "detail": "当前连接数已达上限，请稍后再试"})
        await websocket.close(code=4029, reason="连接数已满")
        return

    room_code = rt.room.code
    hub.register(room_code, conn)
    script = manager.get_script(rt.room.settings.script_id)
    script_pub = manager.get_script_public(script.id)
    script_full = manager.get_script_full(script.id)

    if conn.role == "player" and conn.seat_num is not None:
        async with rt.lock:
            for s in rt.room.seats:
                if s.seat_num == conn.seat_num:
                    s.online = True
                    break
        await hub.broadcast_room(
            rt,
            script,
            catalog_roles=manager.catalog_roles,
            script_public=script_pub,
            script_full=script_full,
            catalog_specials=manager.catalog_specials_cache,
        )
    else:
        await hub.send_state(
            conn,
            rt,
            script,
            catalog_roles=manager.catalog_roles,
            script_public=script_pub,
            script_full=script_full,
            catalog_specials=manager.catalog_specials_cache,
        )

    hb_task = asyncio.create_task(
        _heartbeat_loop(
            conn,
            max(5, manager.settings.heartbeat_seconds),
            max(0, manager.settings.ws_pong_timeout_seconds),
        )
    )
    action_bucket = _ActionBucket()

    try:
        while True:
            msg = await websocket.receive_json()
            conn.last_activity_ts = time.monotonic()
            msg_type = msg.get("type")
            if msg_type == "ping":
                await conn.send_json({"type": "pong"})
            elif msg_type == "pong":
                continue
            elif msg_type == "action":
                req_id = msg.get("req_id")
                if conn.role == "board":
                    await conn.send_json(
                        {
                            "type": "ack",
                            "req_id": req_id,
                            "ok": False,
                            "error": "大屏模式仅支持只读观看",
                        }
                    )
                    continue
                if manager.settings.rate_limit_enabled and not action_bucket.allow():
                    await conn.send_json(
                        {
                            "type": "ack",
                            "req_id": req_id,
                            "ok": False,
                            "error": "操作过于频繁，请稍候",
                        }
                    )
                    continue
                actor = Actor(
                    role="st" if conn.role == "st" else "player",
                    seat_num=conn.seat_num,
                )
                try:
                    res = await dispatch(
                        manager,
                        hub,
                        rt,
                        actor,
                        str(msg.get("action", "")),
                        msg.get("payload") or {},
                    )
                    await conn.send_json(
                        {"type": "ack", "req_id": req_id, "ok": True, "result": res}
                    )
                except CommandError as exc:
                    await conn.send_json(
                        {
                            "type": "ack",
                            "req_id": req_id,
                            "ok": False,
                            "error": str(exc),
                        }
                    )
                except Exception as exc:
                    await conn.send_json(
                        {
                            "type": "ack",
                            "req_id": req_id,
                            "ok": False,
                            "error": f"内部错误: {exc}",
                        }
                    )
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        hb_task.cancel()
        hub.unregister(room_code, conn)
        if conn.role == "player" and conn.seat_num is not None:
            active_rt = manager.get_room(room_code)
            if active_rt is not None and not hub.has_seat_connection(room_code, conn.seat_num):
                async with active_rt.lock:
                    for s in active_rt.room.seats:
                        if s.seat_num == conn.seat_num:
                            s.online = False
                            break
                cur_script = manager.get_script(active_rt.room.settings.script_id)
                await hub.broadcast_room(
                    active_rt,
                    cur_script,
                    catalog_roles=manager.catalog_roles,
                    script_public=manager.get_script_public(cur_script.id),
                    script_full=manager.get_script_full(cur_script.id),
                    catalog_specials=manager.catalog_specials_cache,
                )
