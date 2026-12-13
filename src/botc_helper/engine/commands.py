from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any, Literal

from botc_helper.engine import day as day_engine
from botc_helper.engine import night as night_engine
from botc_helper.engine import setup as setup_engine
from botc_helper.engine.manager import RoomManager, RoomRuntime
from botc_helper.engine.rules import check_win_suggestion
from botc_helper.models.room import LogEntry, Reminder, Seat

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


def _find_night_step(rt: RoomRuntime, step_id: str | None = None) -> dict[str, Any]:
    if step_id:
        for step in rt.room.night_queue:
            if step["step_id"] == step_id:
                return step
        raise CommandError(f"未找到夜晚步骤: {step_id}")
    step = night_engine.current_night_step(rt.room)
    if step is None:
        raise CommandError("当前夜晚队列已全部完成")
    return step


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

        # Player-allowed actions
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

        elif action == "submit_choice":
            if room.phase != "night":
                raise CommandError("当前不是夜晚阶段")
            seat_num = actor.seat_num if actor.role == "player" else int(data.get("seat_num", 0))
            seat = _find_seat(rt, seat_num or 0)
            prompt = seat.current_choose
            if prompt is None or prompt.submitted:
                raise CommandError("当前没有待提交的夜晚选人卡")
            raw_choices = [int(x) for x in data.get("choices", [])]
            if len(raw_choices) != prompt.count:
                raise CommandError(f"请选择 {prompt.count} 名玩家")
            if len(set(raw_choices)) != len(raw_choices):
                raise CommandError("不能重复选择同一名玩家")
            for target_sn in raw_choices:
                target = _find_seat(rt, target_sn)
                if not prompt.allow_self and target.seat_num == seat.seat_num:
                    raise CommandError("不能选择自己")
                if not prompt.allow_dead and not target.alive:
                    raise CommandError("不能选择已死亡的玩家")

            prompt.choices = raw_choices
            prompt.submitted = True

            # Check whether this belongs to an active waking step or a dummy non-waking seat
            matched_step = next(
                (
                    st
                    for st in room.night_queue
                    if st.get("step_id") == prompt.step_id
                    and st.get("kind") == "role"
                    and not st.get("done")
                ),
                None,
            )
            if matched_step is not None:
                room.night_step_state["submitted"] = True
                room.night_step_state["choices"] = raw_choices
                if not matched_step.get("has_choice"):
                    sug = night_engine.compute_suggestion_for_step(
                        room, script, matched_step, raw_choices
                    )
                    room.night_step_state["confirmed"] = True
                    room.night_step_state["suggestion"] = asdict(sug)
            else:
                night_engine.schedule_dummy_info(manager, hub, rt, seat.seat_num)

        elif action == "ack_info":
            seat_num = actor.seat_num if actor.role == "player" else int(data.get("seat_num", 0))
            seat = _find_seat(rt, seat_num or 0)
            if seat.current_info is None:
                raise CommandError("当前没有待确认的信息")
            seat.current_info.acknowledged = True
            night_engine.archive_seat_info(seat)

        elif action == "cast_vote":
            if room.phase != "day":
                raise CommandError("当前不是白天阶段")
            if room.settings.vote_mode != "phone":
                raise CommandError("当前房间未开启手机投票模式")
            seat_num = actor.seat_num if actor.role == "player" else int(data.get("seat_num", 0))
            vote_val = bool(data.get("vote", False))
            try:
                all_voted, yes_seats = day_engine.cast_phone_vote(
                    room, seat_num or 0, vote_val
                )
                if all_voted:
                    passed, _ = day_engine.finalize_nomination_tally(room, yes_seats)
                    nom = room.active_nomination or {}
                    _add_log(
                        rt,
                        f"手机投票结束：{nom.get('nominator')}号提名{nom.get('nominee')}号，共 {len(yes_seats)} 票（{'上处决台' if passed else '未上台'}）",
                        visibility="public",
                    )
            except ValueError as exc:
                raise CommandError(str(exc)) from exc

        elif actor.role != "st":
            raise CommandError("只有说书人可执行此操作")

        # Storyteller-only actions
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

        elif action == "start_night":
            if room.phase not in ("setup", "day"):
                raise CommandError("当前阶段无法入夜")
            rt.cancel_tasks()
            for s in room.seats:
                s.current_choose = None
                night_engine.archive_seat_info(s)
            room.night_num += 1
            room.phase = "night"
            room.night_killed_seats = []
            room.pending_deaths = []
            room.pending_dawn_notes = []
            room.dawn_deaths = []
            room.night_queue = []
            room.night_cursor = 0
            room.night_step_state = {}
            room.active_nomination = None
            room.win_suggestion = None
            night_engine.build_night_queue(room, script)
            night_engine.schedule_dummy_prompts(manager, hub, rt)
            _add_log(rt, f"进入第 {room.night_num} 夜", visibility="public")

        elif action == "push_choose":
            if room.phase != "night":
                raise CommandError("当前不是夜晚阶段")
            step = _find_night_step(rt, data.get("step_id"))
            if step["kind"] != "role":
                raise CommandError("邪恶相认步骤无需选人，请直接发送信息")
            seat = _find_seat(rt, int(step["seat_num"]))
            prompt = night_engine.build_prompt_for_step(room, script, step)
            seat.current_choose = prompt
            room.night_step_state = {
                "step_id": step["step_id"],
                "pushed": True,
                "submitted": False,
                "confirmed": False,
                "choices": [],
                "suggestion": None,
            }

        elif action == "confirm_choice":
            if room.phase != "night":
                raise CommandError("当前不是夜晚阶段")
            step = _find_night_step(rt, data.get("step_id"))
            if step["kind"] != "role":
                raise CommandError("该步骤无需确认选人")
            seat = _find_seat(rt, int(step["seat_num"]))
            if "choices" in data and data["choices"] is not None:
                choices = [int(x) for x in data["choices"]]
            elif seat.current_choose and seat.current_choose.submitted:
                choices = list(seat.current_choose.choices)
            else:
                choices = []

            night_engine.apply_decision_for_step(room, script, step, choices)
            sug = night_engine.compute_suggestion_for_step(room, script, step, choices)
            room.night_step_state = {
                "step_id": step["step_id"],
                "pushed": True,
                "submitted": True,
                "confirmed": True,
                "choices": choices,
                "suggestion": asdict(sug),
            }
            night_engine.build_night_queue(room, script)
            _add_log(
                rt,
                f"确认 {step['label']} 行动目标：{choices or '无'}",
            )

        elif action == "send_info":
            if room.phase != "night":
                raise CommandError("当前不是夜晚阶段")
            step = _find_night_step(rt, data.get("step_id"))
            if step["kind"] in ("minion_info", "demon_info"):
                pairs = night_engine.build_team_info_texts(room, script, step["kind"])
                custom_text = str(data.get("text", "")).strip()
                for target_sn, msg_text in pairs:
                    target = _find_seat(rt, target_sn)
                    final_msg = custom_text or msg_text
                    night_engine.deliver_info_to_seat(room, target, final_msg)
                step["done"] = True
                room.night_step_state = {}
                night_engine.build_night_queue(room, script)
                _add_log(rt, f"完成 {step['label']} 信息推送")
            else:
                seat = _find_seat(rt, int(step["seat_num"]))
                choices = list(room.night_step_state.get("choices") or [])
                if not choices and seat.current_choose and seat.current_choose.submitted:
                    choices = list(seat.current_choose.choices)
                sug_dict = room.night_step_state.get("suggestion")
                if sug_dict is None:
                    sug = night_engine.compute_suggestion_for_step(room, script, step, choices)
                    sug_dict = asdict(sug)

                custom_text = str(data.get("text", "")).strip()
                if custom_text:
                    final_text = custom_text
                elif data.get("use_false") and sug_dict.get("false_text"):
                    final_text = str(sug_dict["false_text"])
                elif data.get("use_alt") and sug_dict.get("alt_text"):
                    final_text = str(sug_dict["alt_text"])
                else:
                    final_text = str(sug_dict.get("text") or "今晚你没有获得信息。")

                extra: dict[str, Any] = {}
                if sug_dict.get("grimoire_snapshot"):
                    extra["grimoire"] = sug_dict["grimoire_snapshot"]

                night_engine.deliver_info_to_seat(room, seat, final_text, extra=extra)
                step["done"] = True
                room.night_step_state = {}
                night_engine.build_night_queue(room, script)
                _add_log(rt, f"向 {seat.seat_num}号({seat.name}) 发送夜晚信息：{final_text}")

        elif action == "skip_step":
            if room.phase != "night":
                raise CommandError("当前不是夜晚阶段")
            step = _find_night_step(rt, data.get("step_id"))
            step["done"] = True
            room.night_step_state = {}
            night_engine.build_night_queue(room, script)
            _add_log(rt, f"跳过夜晚步骤：{step['label']}")

        elif action == "add_reminder":
            seat_num = int(data.get("seat_num", 0))
            label = str(data.get("label", "")).strip()
            role_id = str(data.get("role_id", "")).strip() or "custom"
            single_round = bool(data.get("single_round", False))
            if not label:
                raise CommandError("提示标记名称不能为空")
            seat = _find_seat(rt, seat_num)
            seat.reminders.append(
                Reminder(
                    id=uuid.uuid4().hex[:8],
                    role_id=role_id,
                    label=label,
                    single_round=single_round,
                )
            )
            _add_log(rt, f"为 {seat_num}号 添加标记：{label}")

        elif action == "remove_reminder":
            seat_num = int(data.get("seat_num", 0))
            rem_id = str(data.get("reminder_id", "")).strip()
            seat = _find_seat(rt, seat_num)
            seat.reminders = [r for r in seat.reminders if r.id != rem_id]
            _add_log(rt, f"移除 {seat_num}号 的提示标记")

        elif action == "clear_single_round_reminders":
            target_ids = set(data.get("reminder_ids") or [])
            removed = 0
            for s in room.seats:
                before = len(s.reminders)
                if target_ids:
                    s.reminders = [
                        r for r in s.reminders if not (r.single_round and r.id in target_ids)
                    ]
                else:
                    s.reminders = [r for r in s.reminders if not r.single_round]
                removed += before - len(s.reminders)
            _add_log(rt, f"清理了 {removed} 个单回合提示标记")

        elif action == "start_dawn":
            if room.phase != "night":
                raise CommandError("只有在夜晚阶段可以进入天亮结算")
            rt.cancel_tasks()
            for s in room.seats:
                s.current_choose = None
                night_engine.archive_seat_info(s)
            room.phase = "dawn"
            _add_log(rt, "进入黎明死亡确认阶段")

        elif action == "set_pending_deaths":
            if room.phase not in ("night", "dawn"):
                raise CommandError("当前阶段不可编辑待死亡名单")
            seats_list = [int(x) for x in data.get("seats", [])]
            for sn in seats_list:
                _find_seat(rt, sn)
            room.pending_deaths = list(dict.fromkeys(seats_list))
            _add_log(rt, f"调整待死亡名单：{room.pending_deaths}")

        elif action == "announce_dawn":
            if room.phase != "dawn":
                raise CommandError("请先进入黎明确认阶段")
            died: list[int] = []
            for sn in room.pending_deaths:
                seat = _find_seat(rt, sn)
                if seat.alive:
                    seat.alive = False
                    died.append(sn)
            room.dawn_deaths = died
            room.pending_deaths = []
            room.pending_dawn_notes = []
            room.day_num += 1
            room.phase = "day"
            room.executed_today_seat = None
            room.nominators_today = []
            room.nominees_today = []
            room.on_the_block_seat = None
            room.on_the_block_votes = 0
            room.tied_votes = 0
            room.active_nomination = None
            room.day_alerts = []
            room.win_suggestion = check_win_suggestion(room, script)
            msg = (
                f"天亮了，昨晚死亡：{'、'.join(f'{n}号' for n in died)}"
                if died
                else "天亮了，昨晚是平安夜"
            )
            _add_log(rt, msg, visibility="public")

        elif action == "nominate":
            if room.phase != "day":
                raise CommandError("只有在白天可以发起提名")
            nominator = int(data.get("nominator", 0))
            nominee = int(data.get("nominee", 0))
            try:
                warnings, alerts = day_engine.start_nomination(
                    room, script, nominator, nominee
                )
            except ValueError as exc:
                raise CommandError(str(exc)) from exc
            _add_log(
                rt,
                f"{nominator}号提名 {nominee}号",
                visibility="public",
            )
            for al in alerts:
                _add_log(rt, al, visibility="st")

        elif action == "record_vote":
            if room.phase != "day":
                raise CommandError("只有在白天可以记录投票")
            yes_seats = [int(x) for x in data.get("yes_seats", [])]
            try:
                passed, _ = day_engine.finalize_nomination_tally(room, yes_seats)
            except ValueError as exc:
                raise CommandError(str(exc)) from exc
            nom = room.active_nomination or {}
            _add_log(
                rt,
                f"投票结果：{nom.get('nominator')}号提名{nom.get('nominee')}号，{len(yes_seats)} 票（{'上处决台' if passed else '未上台'}）",
                visibility="public",
            )

        elif action == "open_vote":
            if room.phase != "day":
                raise CommandError("只有在白天可以开启投票")
            if not room.active_nomination:
                raise CommandError("请先发起提名")
            room.active_nomination["open"] = True
            room.active_nomination["closed"] = False

        elif action == "close_vote":
            if room.phase != "day":
                raise CommandError("只有在白天可以结束投票")
            if not room.active_nomination:
                raise CommandError("当前没有进行中的投票")
            yes_seats = [int(x) for x in room.active_nomination.get("yes_seats", [])]
            try:
                passed, _ = day_engine.finalize_nomination_tally(room, yes_seats)
            except ValueError as exc:
                raise CommandError(str(exc)) from exc
            nom = room.active_nomination or {}
            _add_log(
                rt,
                f"投票结束：{nom.get('nominator')}号提名{nom.get('nominee')}号，{len(yes_seats)} 票（{'上处决台' if passed else '未上台'}）",
                visibility="public",
            )

        elif action == "execute":
            if room.phase != "day":
                raise CommandError("只有在白天可以执行处决")
            target_sn = data.get("seat_num")
            if target_sn is None:
                target_sn = room.on_the_block_seat
            if target_sn is None:
                raise CommandError("当前无人处于处决台，请指定处决座位")
            try:
                alerts = day_engine.execute_seat(room, script, int(target_sn))
            except ValueError as exc:
                raise CommandError(str(exc)) from exc
            seat = _find_seat(rt, int(target_sn))
            _add_log(
                rt,
                f"处决执行：{seat.seat_num}号({seat.name}) 被处决死亡",
                visibility="public",
            )
            for al in alerts:
                _add_log(rt, al, visibility="st")

        elif action == "slayer_shot":
            if room.phase != "day":
                raise CommandError("猎手只能在白天公开开枪")
            shooter = int(data.get("shooter", 0))
            target = int(data.get("target", 0))
            try:
                should_die, alerts = day_engine.slayer_shoot(
                    room, script, shooter, target
                )
            except ValueError as exc:
                raise CommandError(str(exc)) from exc
            _add_log(
                rt,
                f"{shooter}号 公开声明猎手对 {target}号 开枪",
                visibility="public",
            )
            for al in alerts:
                _add_log(rt, al, visibility="st")

        elif action == "kill_seat":
            seat_num = int(data.get("seat_num", 0))
            seat = _find_seat(rt, seat_num)
            seat.alive = False
            alerts = day_engine.handle_death_triggers(
                room, script, seat, is_execution=False
            )
            _add_log(rt, f"{seat.seat_num}号({seat.name}) 死亡", visibility="public")
            for al in alerts:
                _add_log(rt, al, visibility="st")

        elif action == "revive_seat":
            seat_num = int(data.get("seat_num", 0))
            seat = _find_seat(rt, seat_num)
            seat.alive = True
            room.win_suggestion = check_win_suggestion(room, script)
            _add_log(rt, f"说书人恢复 {seat.seat_num}号({seat.name}) 为存活状态")

        elif action == "toggle_ghost_vote":
            seat_num = int(data.get("seat_num", 0))
            seat = _find_seat(rt, seat_num)
            seat.ghost_vote_used = bool(data.get("used", not seat.ghost_vote_used))
            _add_log(
                rt,
                f"设置 {seat.seat_num}号 幽灵票状态：{'已使用' if seat.ghost_vote_used else '可用'}",
            )

        elif action == "end_game":
            winner = data.get("winner")
            if winner not in ("good", "evil"):
                raise CommandError("胜方必须为 good 或 evil")
            reason = str(data.get("reason", "")).strip() or (
                "善良阵营获胜" if winner == "good" else "邪恶阵营获胜"
            )
            rt.cancel_tasks()
            room.phase = "ended"
            room.winner = winner
            room.win_reason = reason
            room.win_suggestion = None
            _add_log(rt, f"游戏结束：{reason}", visibility="public")

        else:
            raise CommandError(f"未知或未启用的操作: {action}")

        room.version += 1
        room.last_active = time.time()
        await asyncio.to_thread(manager.storage.save_room, room)

    if kicked_seat is not None:
        await hub.disconnect_seat(room.code, kicked_seat)

    await hub.broadcast_room(rt, script)
    return {"version": room.version, "phase": room.phase}
