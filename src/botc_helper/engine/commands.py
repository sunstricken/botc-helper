from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from botc_helper.engine import setup as setup_engine
from botc_helper.engine.manager import RoomManager, RoomRuntime
from botc_helper.models.room import LogEntry, Seat

if TYPE_CHECKING:
    from botc_helper.ws.hub import ConnectionHub


class CommandError(Exception):
    """Domain validation or permission error during command dispatch."""


@dataclass
class Actor:
    """Caller identity for unified command dispatch."""

    role: Literal["st", "player"]
    seat_num: int | None = None


def _round_label(rt: RoomRuntime) -> str:
    room = rt.room
    if room.phase == "night":
        return f"第 {room.night_num} 夜"
    if room.phase in ("dawn", "day"):
        return f"第 {room.day_num} 天"
    if room.phase == "ended":
        return "终局"
    return "准备阶段"


def _add_log(
    rt: RoomRuntime,
    text: str,
    visibility: Literal["st", "public"] = "st",
    data: dict[str, Any] | None = None,
) -> None:
    rt.room.logs.append(
        LogEntry(
            id=uuid.uuid4().hex[:10],
            ts=time.time(),
            round_label=_round_label(rt),
            visibility=visibility,
            text=text,
            data=data or {},
        )
    )


def _find_seat(rt: RoomRuntime, seat_num: int) -> Seat:
    for seat in rt.room.seats:
        if seat.seat_num == seat_num:
            return seat
    raise CommandError(f"未找到 {seat_num} 号座位")


async def dispatch(
    manager: RoomManager,
    hub: ConnectionHub,
    rt: RoomRuntime,
    actor: Actor,
    action: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute a room action under the room lock, persist, and broadcast state."""
    data = payload or {}
    kicked_seat: int | None = None

    async with rt.lock:
        room = rt.room
        script = manager.get_script(room.settings.script_id)

        if action == "rename":
            new_name = str(data.get("name", "")).strip()
            if not new_name:
                raise CommandError("昵称不能为空")
            new_name = new_name[:24]
            if actor.role == "st":
                seat_num = int(data.get("seat_num", 0))
            else:
                seat_num = actor.seat_num or 0
                if "seat_num" in data and int(data["seat_num"]) != seat_num:
                    raise CommandError("无权修改其他玩家昵称")
            seat = _find_seat(rt, seat_num)
            old_name = seat.name
            seat.name = new_name
            _add_log(rt, f"{seat.seat_num}号玩家改名：{old_name} -> {new_name}")

        elif actor.role != "st":
            raise CommandError("只有说书人可执行此操作")

        elif action == "add_seat":
            if room.phase != "lobby":
                raise CommandError("只有准备大厅可以新增座位")
            if len(room.seats) >= 15:
                raise CommandError("最多支持 15 名玩家")
            name = str(data.get("name", "")).strip() or f"玩家{len(room.seats) + 1}"
            seat = Seat(seat_num=len(room.seats) + 1, name=name[:24], bound=False)
            room.seats.append(seat)
            _add_log(rt, f"说书人新增空座：{seat.seat_num}号({seat.name})")

        elif action == "remove_seat":
            if room.phase != "lobby":
                raise CommandError("只有准备大厅可以移除座位")
            seat_num = int(data.get("seat_num", 0))
            seat = _find_seat(rt, seat_num)
            room.seats = [s for s in room.seats if s.seat_num != seat_num]
            for idx, s in enumerate(room.seats, start=1):
                s.seat_num = idx
            if room.red_herring_seat == seat_num:
                setup_engine.set_seat_red_herring(room, None)
            kicked_seat = seat_num
            _add_log(rt, f"说书人移除座位：{seat_num}号({seat.name})")

        elif action == "reorder_seats":
            if room.phase not in ("lobby", "setup"):
                raise CommandError("开局后不可调整座位顺序")
            order = [int(x) for x in data.get("order", [])]
            current_nums = [s.seat_num for s in room.seats]
            if sorted(order) != sorted(current_nums):
                raise CommandError("座位顺序列表无效")
            by_num = {s.seat_num: s for s in room.seats}
            old_rh = room.red_herring_seat
            new_seats: list[Seat] = []
            new_rh: int | None = None
            for idx, old_num in enumerate(order, start=1):
                s = by_num[old_num]
                if old_rh == old_num:
                    new_rh = idx
                s.seat_num = idx
                new_seats.append(s)
            room.seats = new_seats
            room.red_herring_seat = new_rh
            _add_log(rt, "说书人调整了座位顺序")

        elif action == "unbind_seat":
            seat_num = int(data.get("seat_num", 0))
            seat = _find_seat(rt, seat_num)
            seat.player_token_hash = None
            seat.bound = False
            seat.online = False
            kicked_seat = seat_num
            _add_log(rt, f"说书人解绑了 {seat_num}号({seat.name}) 的设备会话")

        elif action == "auto_setup":
            if room.phase not in ("lobby", "setup"):
                raise CommandError("仅大厅或发牌阶段可重新配牌")
            seed = data.get("seed")
            try:
                warnings = setup_engine.auto_setup(
                    room, script, seed=int(seed) if seed is not None else None
                )
            except ValueError as exc:
                raise CommandError(str(exc)) from exc
            room.setup_warnings = warnings
            _add_log(rt, "说书人执行了随机配牌")

        elif action == "set_role":
            if room.phase not in ("lobby", "setup"):
                raise CommandError("仅大厅或发牌阶段可调整角色")
            seat_num = int(data.get("seat_num", 0))
            role_id = data.get("role_id") or None
            seat = _find_seat(rt, seat_num)
            if role_id is not None and not script.get_role(role_id):
                raise CommandError(f"剧本中不存在角色: {role_id}")
            seat.role_id = role_id
            seat.original_role_id = role_id
            if role_id == "drunk":
                if not seat.apparent_role_id:
                    in_play = {s.role_id for s in room.seats if s.role_id}
                    candidates = [
                        r for r in script.roles_by_team("townsfolk") if r.id not in in_play
                    ]
                    if candidates:
                        seat.apparent_role_id = candidates[0].id
            else:
                seat.apparent_role_id = None
            room.setup_warnings = setup_engine.validate_setup(room, script)
            role_obj = script.get_role(role_id) if role_id else None
            _add_log(
                rt,
                f"设置 {seat.seat_num}号({seat.name}) 角色为 {role_obj.name if role_obj else '未分配'}",
            )

        elif action == "set_drunk_fake":
            if room.phase not in ("lobby", "setup"):
                raise CommandError("仅大厅或发牌阶段可设置酒鬼伪装")
            seat_num = int(data.get("seat_num", 0))
            apparent_id = str(data.get("apparent_role_id", "")).strip()
            seat = _find_seat(rt, seat_num)
            if seat.role_id != "drunk":
                raise CommandError("只有酒鬼座位可以设置伪装镇民")
            role_obj = script.get_role(apparent_id)
            if not role_obj or role_obj.team != "townsfolk":
                raise CommandError("酒鬼伪装必须是当前剧本中的镇民角色")
            seat.apparent_role_id = apparent_id
            room.setup_warnings = setup_engine.validate_setup(room, script)
            _add_log(rt, f"设置酒鬼 {seat.seat_num}号 以为的角色为 {role_obj.name}")

        elif action == "set_bluffs":
            if room.phase not in ("lobby", "setup"):
                raise CommandError("仅大厅或发牌阶段可修改不在场身份")
            bluffs = [str(x) for x in data.get("bluffs", [])]
            for bid in bluffs:
                role_obj = script.get_role(bid)
                if not role_obj or role_obj.team not in ("townsfolk", "outsider"):
                    raise CommandError(f"不在场身份必须是善良角色: {bid}")
            room.bluffs = bluffs[:3]
            room.setup_warnings = setup_engine.validate_setup(room, script)
            _add_log(rt, f"更新恶魔不在场身份：{', '.join(room.bluffs)}")

        elif action == "set_red_herring":
            raw_seat = data.get("seat_num")
            rh_seat = int(raw_seat) if raw_seat is not None else None
            if rh_seat is not None:
                _find_seat(rt, rh_seat)
            setup_engine.set_seat_red_herring(room, rh_seat)
            room.setup_warnings = setup_engine.validate_setup(room, script)
            _add_log(rt, f"设置占卜师红鲱鱼：{rh_seat}号" if rh_seat else "清除占卜师红鲱鱼")

        elif action == "deal":
            if len(room.seats) < 5:
                raise CommandError("至少需要 5 名玩家才能发牌开局")
            unassigned = [s for s in room.seats if not s.role_id]
            if unassigned:
                raise CommandError("仍有座位未分配角色，请先配牌")
            room.phase = "setup"
            room.setup_warnings = setup_engine.validate_setup(room, script)
            _add_log(rt, "说书人已发牌，玩家可查看各自身份卡", visibility="public")

        elif action == "update_settings":
            if "vote_mode" in data and data["vote_mode"] in ("offline", "phone"):
                room.settings.vote_mode = data["vote_mode"]
            if "reveal_on_end" in data:
                room.settings.reveal_on_end = bool(data["reveal_on_end"])
            _add_log(rt, "更新房间设置")

        else:
            raise CommandError(f"未知或未启用的操作: {action}")

        room.version += 1
        room.last_active = time.time()
        await asyncio.to_thread(manager.storage.save_room, room)

    if kicked_seat is not None:
        await hub.disconnect_seat(room.code, kicked_seat)

    await hub.broadcast_room(rt, script)
    return {"version": room.version, "phase": room.phase}
