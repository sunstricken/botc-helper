from __future__ import annotations

import asyncio
import random
import uuid
from typing import TYPE_CHECKING, Any

from botc_helper.engine.rules import NightContext
from botc_helper.models.room import ChoosePrompt, InfoCard, Reminder, Room, Seat
from botc_helper.models.script import ScriptDefinition
from botc_helper.scripts.base import DecisionEffect, InfoSuggestion, get_handler

if TYPE_CHECKING:
    from botc_helper.engine.manager import RoomManager, RoomRuntime
    from botc_helper.ws.hub import ConnectionHub


def archive_seat_info(seat: Seat) -> None:
    """Move unacknowledged current_info to info_history before clearing."""
    if seat.current_info is not None:
        if not any(c.id == seat.current_info.id for c in seat.info_history):
            seat.info_history.append(seat.current_info)
        seat.current_info = None


def deliver_info_to_seat(
    room: Room,
    seat: Seat,
    message: str,
    extra: dict[str, Any] | None = None,
    round_label: str | None = None,
) -> None:
    """Attach or append an InfoCard message on the target seat."""
    label = round_label or (f"第 {room.night_num} 夜" if room.night_num > 0 else "夜晚")
    if seat.current_info is None:
        seat.current_info = InfoCard(
            id=uuid.uuid4().hex[:10],
            round_label=label,
            messages=[message],
            extra=extra or {},
            acknowledged=False,
        )
    else:
        seat.current_info.messages.append(message)
        if extra:
            seat.current_info.extra.update(extra)
        seat.current_info.acknowledged = False


def build_night_queue(room: Room, script: ScriptDefinition) -> list[dict[str, Any]]:
    """Build or recompute the dynamic night queue preserving completed steps."""
    done_steps = {
        s["step_id"]: s for s in room.night_queue if s.get("done")
    }
    existing_imp_step_id = next(
        (s["step_id"] for s in room.night_queue if s.get("role_id") == "imp"),
        None,
    )
    ctx = NightContext(room=room, script=script, rng=random.Random(room.seed))
    order = script.first_night_order if ctx.is_first_night else script.other_night_order

    queue: list[dict[str, Any]] = []

    std_count = len([s for s in room.seats if not s.is_traveller])
    show_team_info = std_count >= 7 or "toymaker" in room.fabled_ids

    for key in order:
        if key == "__minion_info__":
            if ctx.is_first_night and show_team_info:
                step_id = "__minion_info__"
                if step_id in done_steps:
                    queue.append(done_steps[step_id])
                else:
                    minions = [
                        s.seat_num
                        for s in room.seats
                        if not s.is_traveller
                        and s.role_id != "marionette"
                        and (r := ctx.real_role(s))
                        and r.team == "minion"
                    ]
                    queue.append(
                        {
                            "step_id": step_id,
                            "kind": "minion_info",
                            "role_id": "__minion_info__",
                            "seat_nums": minions,
                            "label": "首夜爪牙相认",
                            "highlights": [],
                            "reminder": "向爪牙推送恶魔座位及其他爪牙信息。",
                            "has_choice": False,
                            "done": False,
                        }
                    )
            continue

        if key == "__demon_info__":
            if ctx.is_first_night and show_team_info:
                step_id = "__demon_info__"
                if step_id in done_steps:
                    queue.append(done_steps[step_id])
                else:
                    demons = [
                        s.seat_num
                        for s in room.seats
                        if not s.is_traveller and (r := ctx.real_role(s)) and r.team == "demon"
                    ]
                    queue.append(
                        {
                            "step_id": step_id,
                            "kind": "demon_info",
                            "role_id": "__demon_info__",
                            "seat_nums": demons,
                            "label": "首夜恶魔信息",
                            "highlights": [],
                            "reminder": "向恶魔推送爪牙座位与 3 个不在场善良身份。",
                            "has_choice": False,
                            "done": False,
                        }
                    )
            continue

        role_def = script.get_role(key)
        if not role_def:
            continue

        if key == "scarlet_woman" and not ctx.is_first_night and room.pending_sw_notify_seat is not None:
            sw_seat = ctx.seat_by_num(room.pending_sw_notify_seat)
            if sw_seat and sw_seat.alive:
                sw_step_id = f"scarlet_woman:{sw_seat.seat_num}"
                if sw_step_id in done_steps:
                    queue.append(done_steps[sw_step_id])
                else:
                    queue.append(
                        {
                            "step_id": sw_step_id,
                            "kind": "role",
                            "role_id": "scarlet_woman",
                            "seat_num": sw_seat.seat_num,
                            "label": f"{sw_seat.seat_num}号 {sw_seat.name}（红唇女郎接任恶魔）",
                            "highlights": [],
                            "reminder": "唤醒新恶魔，告知其因红唇女郎能力已成为恶魔。",
                            "has_choice": False,
                            "done": False,
                        }
                    )
            continue

        for seat in room.seats:
            eff_role = ctx.effective_role(seat)
            if not eff_role or eff_role.id != key:
                continue

            step_id = f"{key}:{seat.seat_num}"
            if key == "imp" and existing_imp_step_id and step_id != existing_imp_step_id:
                continue
            if step_id in done_steps:
                queue.append(done_steps[step_id])
                continue

            handler = get_handler(eff_role)
            if not handler.should_wake(ctx, seat):
                continue

            highlights: list[dict[str, str]] = []
            if seat.role_id == "drunk":
                highlights.append(
                    {
                        "type": "drunk",
                        "text": f"酒鬼以为是「{eff_role.name}」：正常唤醒，请给错误信息",
                    }
                )
            elif seat.role_id == "marionette":
                highlights.append(
                    {
                        "type": "marionette",
                        "text": f"提线木偶以为是「{eff_role.name}」：正常唤醒，请给错误信息",
                    }
                )
            elif seat.role_id == "lunatic":
                fake_d = script.get_role(seat.apparent_role_id or "")
                highlights.append(
                    {
                        "type": "lunatic",
                        "text": f"疯子以为是「{fake_d.name if fake_d else '恶魔'}」：不会造成真实死亡，请将选择转告真恶魔",
                    }
                )
            if ctx.vortox_active() and eff_role.team == "townsfolk":
                highlights.append(
                    {
                        "type": "vortox",
                        "text": "涡流在场：镇民必须获得错误信息",
                    }
                )
            if ctx.has_reminder(seat, "中毒"):
                highlights.append(
                    {
                        "type": "poisoned",
                        "text": "已中毒：正常唤醒，通常给错误信息",
                    }
                )
            if ctx.has_reminder(seat, "醉酒"):
                highlights.append(
                    {
                        "type": "custom_drunk",
                        "text": "醉酒状态：正常唤醒，通常给错误信息",
                    }
                )

            reminder_text = (
                eff_role.first_night_reminder
                if ctx.is_first_night
                else eff_role.other_night_reminder
            ) or f"唤醒 {eff_role.name}"

            prompt = handler.build_player_prompt(ctx, seat)
            queue.append(
                {
                    "step_id": step_id,
                    "kind": "role",
                    "role_id": key,
                    "seat_num": seat.seat_num,
                    "label": f"{seat.seat_num}号 {seat.name}（{eff_role.name}）",
                    "highlights": highlights,
                    "reminder": reminder_text,
                    "has_choice": prompt is not None,
                    "choice_count": prompt.count if prompt else 0,
                    "done": False,
                }
            )

    room.night_queue = queue
    next_idx = next(
        (i for i, item in enumerate(queue) if not item.get("done")), len(queue)
    )
    room.night_cursor = next_idx
    return queue


def current_night_step(room: Room) -> dict[str, Any] | None:
    if room.night_cursor < 0 or room.night_cursor >= len(room.night_queue):
        return None
    step = room.night_queue[room.night_cursor]
    if step.get("done"):
        return None
    return step


def build_team_info_texts(
    room: Room, script: ScriptDefinition, kind: str
) -> list[tuple[int, str]]:
    """Build first-night minion or demon info messages per recipient seat."""
    ctx = NightContext(room=room, script=script)
    minions = [
        s
        for s in room.seats
        if not s.is_traveller
        and s.role_id != "marionette"
        and (r := ctx.real_role(s))
        and r.team == "minion"
    ]
    demons = [
        s for s in room.seats if not s.is_traveller and (r := ctx.real_role(s)) and r.team == "demon"
    ]
    lunatics = [s for s in room.seats if s.role_id == "lunatic"]
    marionettes = [s for s in room.seats if s.role_id == "marionette"]

    results: list[tuple[int, str]] = []
    if kind == "minion_info":
        demon_str = (
            "、".join(f"{d.seat_num}号({d.name})" for d in demons) or "无"
        )
        for m in minions:
            others = [
                f"{o.seat_num}号({o.name})"
                for o in minions
                if o.seat_num != m.seat_num
            ]
            other_str = "、".join(others) if others else "无"
            results.append(
                (
                    m.seat_num,
                    f"【邪恶相认】恶魔是：{demon_str}；其他爪牙：{other_str}。",
                )
            )
    elif kind == "demon_info":
        minion_str = (
            "、".join(f"{m.seat_num}号({m.name})" for m in minions) or "无"
        )
        bluff_names = []
        for bid in room.bluffs:
            r = script.get_role(bid)
            bluff_names.append(r.name if r else bid)
        bluff_str = "、".join(bluff_names) if bluff_names else "无"
        extra_parts: list[str] = []
        if lunatics:
            extra_parts.append(
                "疯子是：" + "、".join(f"{x.seat_num}号({x.name})" for x in lunatics)
            )
        if marionettes:
            extra_parts.append(
                "提线木偶是：" + "、".join(f"{x.seat_num}号({x.name})" for x in marionettes)
            )
        extra_str = ("；" + "；".join(extra_parts)) if extra_parts else ""
        for d in demons:
            results.append(
                (
                    d.seat_num,
                    f"【恶魔信息】你的爪牙：{minion_str}；不在场善良身份：{bluff_str}{extra_str}。",
                )
            )
    return results


def build_prompt_for_step(
    room: Room, script: ScriptDefinition, step: dict[str, Any]
) -> ChoosePrompt:
    """Build real or dummy ChoosePrompt for a waking step."""
    ctx = NightContext(room=room, script=script)
    seat_num = step.get("seat_num")
    seat = ctx.seat_by_num(int(seat_num)) if seat_num is not None else None
    if seat is not None:
        eff_role = ctx.effective_role(seat)
        if eff_role:
            handler = get_handler(eff_role)
            prompt = handler.build_player_prompt(ctx, seat)
            if prompt is not None:
                prompt.step_id = step["step_id"]
                return prompt

    # Info-only roles still get a uniform dummy selection card (anti-meta)
    return ChoosePrompt(
        step_id=step["step_id"],
        text="请任选一名玩家",
        count=1,
        allow_self=True,
        allow_dead=True,
        is_dummy=True,
    )


def compute_suggestion_for_step(
    room: Room,
    script: ScriptDefinition,
    step: dict[str, Any],
    choices: list[int],
    seed: int | None = None,
) -> InfoSuggestion:
    ctx = NightContext(
        room=room,
        script=script,
        rng=random.Random(seed if seed is not None else room.seed),
    )
    seat = ctx.seat_by_num(int(step["seat_num"]))
    if seat is None:
        return InfoSuggestion(text="今晚你没有获得信息")
    if step.get("role_id") == "scarlet_woman":
        real_role = ctx.real_role(seat)
        new_role_name = real_role.name if real_role else "恶魔"
        return InfoSuggestion(
            text=f"恶魔已死亡，你因红唇女郎能力成为了新的「{new_role_name}」！",
            reliable=True,
        )
    eff_role = ctx.effective_role(seat)
    if not eff_role:
        return InfoSuggestion(text="今晚你没有获得信息")
    handler = get_handler(eff_role)
    sug = handler.suggest_info(ctx, seat, choices)
    if ctx.vortox_active() and eff_role.team == "townsfolk":
        sug.reliable = False
        if "涡流在场：镇民必须获得错误信息" not in sug.notes:
            sug.notes.append("涡流在场：镇民必须获得错误信息")
    return sug


def apply_decision_for_step(
    room: Room,
    script: ScriptDefinition,
    step: dict[str, Any],
    choices: list[int],
) -> DecisionEffect:
    ctx = NightContext(
        room=room,
        script=script,
        rng=random.Random(room.seed),
    )
    seat = ctx.seat_by_num(int(step["seat_num"]))
    if seat is None:
        return DecisionEffect()
    eff_role = ctx.effective_role(seat)
    if not eff_role:
        return DecisionEffect()
    handler = get_handler(eff_role)
    if step.get("has_choice"):
        effect = handler.apply_decision(ctx, seat, choices)
    else:
        effect = DecisionEffect()

    # Apply effects to room state
    for target_sn, role_id, label, single_round in effect.add_reminders:
        target = ctx.seat_by_num(target_sn)
        if target:
            expires = "manual"
            if (role_id, label) in (
                ("poisoner", "中毒"),
                ("devils_advocate", "免死"),
                ("witch", "被诅咒"),
                ("cerenovus", "疯狂"),
            ):
                expires = "dusk"
            elif (role_id, label) in (
                ("monk", "被保护"),
                ("innkeeper", "被保护"),
                ("lunatic", "攻击"),
            ) or label == "死亡":
                expires = "dawn"
            target.reminders.append(
                Reminder(
                    id=uuid.uuid4().hex[:8],
                    role_id=role_id,
                    label=label,
                    single_round=single_round,
                    source_seat=seat.seat_num,
                    expires=expires,
                )
            )

    for target_sn, label in effect.remove_reminders:
        target = ctx.seat_by_num(target_sn)
        if target:
            target.reminders = [r for r in target.reminders if r.label != label]

    for dead_sn in effect.pending_deaths:
        if dead_sn not in room.pending_deaths:
            room.pending_deaths.append(dead_sn)
        if dead_sn not in room.night_killed_seats:
            room.night_killed_seats.append(dead_sn)

    for target_sn, new_role_id in effect.role_changes:
        target = ctx.seat_by_num(target_sn)
        if target:
            if not target.original_role_id:
                target.original_role_id = target.role_id
            target.role_id = new_role_id
            target.apparent_role_id = None

    for target_sn, new_align in effect.alignment_changes:
        target = ctx.seat_by_num(target_sn)
        if target and new_align in ("good", "evil"):
            target.alignment = new_align  # type: ignore[assignment]

    for note in effect.notes:
        if note not in room.pending_dawn_notes:
            room.pending_dawn_notes.append(note)

    for msg_sn, msg_text in effect.private_messages:
        target = ctx.seat_by_num(msg_sn)
        if target:
            deliver_info_to_seat(room, target, msg_text)

    return effect


def _make_dummy_choose(seat_num: int) -> ChoosePrompt:
    return ChoosePrompt(
        step_id=f"dummy:{seat_num}",
        text="请任选一名玩家",
        count=1,
        allow_self=True,
        allow_dead=True,
        is_dummy=True,
    )


def schedule_dummy_prompts(
    manager: RoomManager, hub: ConnectionHub, rt: RoomRuntime
) -> None:
    """Push dummy (and optionally uniform first-wave real choice) cards after randomized delay."""
    room = rt.room
    script = manager.get_script(room.settings.script_id)

    active_role_steps: dict[int, dict[str, Any]] = {}
    for s in room.night_queue:
        if s.get("kind") == "role" and not s.get("done"):
            active_role_steps[int(s["seat_num"])] = s

    uniform = bool(getattr(room.settings, "uniform_night_cards", True))
    target_seats: list[int] = [
        s.seat_num for s in room.seats if s.seat_num not in active_role_steps
    ]
    uniform_choice_steps: dict[int, dict[str, Any]] = {}
    if uniform:
        for sn, step in active_role_steps.items():
            if step.get("has_choice") and step.get("role_id") != "ravenkeeper":
                uniform_choice_steps[sn] = step

    all_targets = target_seats + list(uniform_choice_steps.keys())
    if not all_targets:
        return

    min_d = manager.settings.dummy_delay_min
    max_d = manager.settings.dummy_delay_max

    if max_d <= 0:
        for sn in target_seats:
            seat = next((x for x in room.seats if x.seat_num == sn), None)
            if seat and seat.current_choose is None:
                seat.current_choose = _make_dummy_choose(sn)
        return

    async def _worker(sn: int, delay: float, choice_step: dict[str, Any] | None) -> None:
        try:
            await asyncio.sleep(delay)
            async with rt.lock:
                if rt.room.phase != "night":
                    return
                seat = next((x for x in rt.room.seats if x.seat_num == sn), None)
                if seat is None or seat.current_choose is not None:
                    return
                if choice_step is not None:
                    still_pending = any(
                        st.get("step_id") == choice_step["step_id"] and not st.get("done")
                        for st in rt.room.night_queue
                    )
                    if not still_pending:
                        return
                    seat.current_choose = build_prompt_for_step(rt.room, script, choice_step)
                    if (
                        not rt.room.night_step_state
                        and (cur := current_night_step(rt.room))
                        and cur.get("step_id") == choice_step["step_id"]
                    ):
                        rt.room.night_step_state = {
                            "step_id": choice_step["step_id"],
                            "pushed": True,
                            "submitted": False,
                            "confirmed": False,
                            "choices": [],
                            "suggestion": None,
                        }
                else:
                    still_active = any(
                        st.get("kind") == "role"
                        and not st.get("done")
                        and st.get("seat_num") == sn
                        for st in rt.room.night_queue
                    )
                    if still_active:
                        return
                    seat.current_choose = _make_dummy_choose(sn)
                rt.room.version += 1
                await asyncio.to_thread(manager.storage.save_room, rt.room)
            await hub.broadcast_room(rt, script, catalog_roles=manager.catalog_roles)
        except asyncio.CancelledError:
            pass

    for sn in target_seats:
        delay = random.uniform(min_d, max_d)
        rt.add_task(asyncio.create_task(_worker(sn, delay, None)))
    for sn, step in uniform_choice_steps.items():
        delay = random.uniform(min_d, max_d)
        rt.add_task(asyncio.create_task(_worker(sn, delay, step)))


def schedule_dummy_info(
    manager: RoomManager, hub: ConnectionHub, rt: RoomRuntime, seat_num: int
) -> None:
    """Deliver dummy 'no info tonight' card after randomized delay."""
    room = rt.room
    min_d = manager.settings.dummy_delay_min
    max_d = manager.settings.dummy_delay_max

    def _apply_dummy_info(target: Seat) -> None:
        if target.current_info is None:
            deliver_info_to_seat(room, target, "今晚你没有获得信息。")
        elif not any("没有获得" in m for m in target.current_info.messages):
            deliver_info_to_seat(room, target, "今晚你没有获得其他信息。")

    if max_d <= 0:
        seat = next((x for x in room.seats if x.seat_num == seat_num), None)
        if seat:
            _apply_dummy_info(seat)
        return

    script = manager.get_script(room.settings.script_id)

    async def _worker() -> None:
        try:
            delay = random.uniform(min_d, max_d)
            await asyncio.sleep(delay)
            async with rt.lock:
                if rt.room.phase != "night":
                    return
                seat = next((x for x in rt.room.seats if x.seat_num == seat_num), None)
                if seat is None:
                    return
                _apply_dummy_info(seat)
                rt.room.version += 1
                await asyncio.to_thread(manager.storage.save_room, rt.room)
            await hub.broadcast_room(rt, script, catalog_roles=manager.catalog_roles)
        except asyncio.CancelledError:
            pass

    rt.add_task(asyncio.create_task(_worker()))
