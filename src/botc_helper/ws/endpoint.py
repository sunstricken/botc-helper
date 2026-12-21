from __future__ import annotations

import asyncio
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from botc_helper.engine.commands import Actor, CommandError, dispatch
from botc_helper.engine.manager import RoomManager
from botc_helper.ws.hub import ClientConnection, ConnectionHub


async def _heartbeat_loop(conn: ClientConnection, interval: int) -> None:
    try:
        while True:
            await asyncio.sleep(interval)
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
        await websocket.send_json({"type": "error", "detail": "房间不存在或已归档"})
        await websocket.close(code=4004, reason="房间不存在")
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

    hub.register(rt.room.code, conn)
    script = manager.get_script(rt.room.settings.script_id)

    if conn.role == "player" and conn.seat_num is not None:
        async with rt.lock:
            for s in rt.room.seats:
                if s.seat_num == conn.seat_num:
                    s.online = True
                    break
        await hub.broadcast_room(rt, script, catalog_roles=manager.catalog_roles)
    else:
        await hub.send_state(conn, rt, script, catalog_roles=manager.catalog_roles)

    hb_task = asyncio.create_task(
        _heartbeat_loop(conn, max(5, manager.settings.heartbeat_seconds))
    )

    try:
        while True:
            msg = await websocket.receive_json()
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
        hub.unregister(rt.room.code, conn)
        if conn.role == "player" and conn.seat_num is not None:
            if not hub.has_seat_connection(rt.room.code, conn.seat_num):
                async with rt.lock:
                    for s in rt.room.seats:
                        if s.seat_num == conn.seat_num:
                            s.online = False
                            break
                await hub.broadcast_room(rt, script, catalog_roles=manager.catalog_roles)
