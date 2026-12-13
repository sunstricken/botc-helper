from __future__ import annotations

import math
import uuid
from typing import Any

from botc_helper.engine.night import deliver_info_to_seat
from botc_helper.engine.rules import (
    NightContext,
    check_win_suggestion,
    scarlet_woman_successor,
)
from botc_helper.models.room import Reminder, Room, Seat
from botc_helper.models.script import ScriptDefinition


def _get_seat(room: Room, seat_num: int) -> Seat:
    for s in room.seats:
        if s.seat_num == seat_num:
            return s
    raise ValueError(f"未找到 {seat_num} 号座位")


def _mark_used_ability(seat: Seat, role_id: str) -> None:
    if not any(r.role_id == role_id and r.label == "已用技能" for r in seat.reminders):
        seat.reminders.append(
            Reminder(
                id=uuid.uuid4().hex[:8],
                role_id=role_id,
                label="已用技能",
                single_round=False,
            )
        )


def start_nomination(
    room: Room, script: ScriptDefinition, nominator_sn: int, nominee_sn: int
) -> tuple[list[str], list[str]]:
    """Create a nomination and run Virgin trigger checks. Returns (warnings, alerts)."""
    nominator = _get_seat(room, nominator_sn)
    nominee = _get_seat(room, nominee_sn)

    warnings: list[str] = []
    alerts: list[str] = []

    if not nominator.alive:
        warnings.append(f"{nominator_sn}号({nominator.name}) 已死亡，按规则不可发起提名。")
    if nominator_sn in room.nominators_today:
        warnings.append(f"{nominator_sn}号({nominator.name}) 今天已发起过提名。")
    if nominee_sn in room.nominees_today:
        warnings.append(f"{nominee_sn}号({nominee.name}) 今天已被提名过。")

    room.nominators_today.append(nominator_sn)
    room.nominees_today.append(nominee_sn)

    alive_count = len([s for s in room.seats if s.alive])
    threshold = max(1, math.ceil(alive_count / 2))

    room.active_nomination = {
        "nominator": nominator_sn,
        "nominee": nominee_sn,
        "open": room.settings.vote_mode == "phone",
        "closed": False,
        "votes": {},
        "yes_seats": [],
        "voted_seats": [],
        "threshold": threshold,
        "passed": False,
    }

    # Virgin check on first nomination
    if nominee.role_id == "virgin":
        already_used = any(
            r.role_id == "virgin" and r.label == "已用技能" for r in nominee.reminders
        )
        if not already_used:
            _mark_used_ability(nominee, "virgin")
            ctx = NightContext(room=room, script=script)
            if not ctx.is_impaired(nominee):
                is_tf, can_misreg = ctx.registers_as(nominator, "townsfolk")
                if is_tf:
                    alerts.append(
                        f"贞洁者触发：{nominator_sn}号({nominator.name}) 是镇民，请立即处决 {nominator_sn}号！"
                    )
                elif can_misreg:
                    alerts.append(
                        f"贞洁者提示：{nominator_sn}号({nominator.name}) 是间谍，可被当作镇民触发处决！"
                    )

    room.day_alerts = warnings + alerts
    return warnings, alerts


def finalize_nomination_tally(
    room: Room, yes_seats: list[int]
) -> tuple[bool, list[str]]:
    """Finalize vote tally, consume ghost votes, and update on-the-block status."""
    nom = room.active_nomination
    if not nom:
        raise ValueError("当前没有进行中的提名")

    alerts: list[str] = []
    unique_yes: list[int] = []
    for sn in yes_seats:
        if sn not in unique_yes:
            unique_yes.append(sn)

    for sn in unique_yes:
        seat = _get_seat(room, sn)
        if not seat.alive:
            if seat.ghost_vote_used:
                raise ValueError(f"{sn}号({seat.name}) 幽灵票已用尽，不可再次投票")
            seat.ghost_vote_used = True

    count = len(unique_yes)
    threshold = int(nom.get("threshold", 1))
    nominee_sn = int(nom["nominee"])
    passed = False

    if count >= threshold:
        if count > room.on_the_block_votes:
            room.on_the_block_seat = nominee_sn
            room.on_the_block_votes = count
            room.tied_votes = 0
            passed = True
            alerts.append(f"{nominee_sn}号获得 {count} 票，当前最高票上处决台！")
        elif count == room.on_the_block_votes:
            room.on_the_block_seat = None
            room.tied_votes = count
            passed = False
            alerts.append(f"出现 {count} 票平票，当前无人处于处决台！")
        else:
            alerts.append(f"{nominee_sn}号获得 {count} 票，未超过当前最高票 {room.on_the_block_votes} 票。")
    else:
        alerts.append(f"{nominee_sn}号仅获得 {count} 票（需至少 {threshold} 票）。")

    nom["yes_seats"] = unique_yes
    nom["open"] = False
    nom["closed"] = True
    nom["passed"] = passed
    room.day_alerts = alerts
    return passed, alerts


def cast_phone_vote(
    room: Room, seat_num: int, vote: bool
) -> tuple[bool, list[int]]:
    """Record a player's phone vote; return (all_voted, yes_seats)."""
    nom = room.active_nomination
    if not nom or not nom.get("open"):
        raise ValueError("当前未开启手机投票")
    seat = _get_seat(room, seat_num)
    if vote and not seat.alive and seat.ghost_vote_used:
        raise ValueError("你的幽灵票已用尽，只能选择不投")

    votes: dict[str, bool] = nom.setdefault("votes", {})
    votes[str(seat_num)] = bool(vote)

    voted_seats = sorted(int(k) for k in votes.keys())
    yes_seats = sorted(int(k) for k, v in votes.items() if v)
    nom["voted_seats"] = voted_seats
    nom["yes_seats"] = yes_seats

    eligible = [
        s.seat_num for s in room.seats if s.alive or not s.ghost_vote_used
    ]
    all_voted = all(sn in votes or str(sn) in votes for sn in eligible)
    return all_voted, yes_seats


def handle_death_triggers(
    room: Room, script: ScriptDefinition, dead_seat: Seat, is_execution: bool
) -> list[str]:
    """Check Saint execution, Scarlet Woman takeover, and win suggestions after a death."""
    alerts: list[str] = []
    ctx = NightContext(room=room, script=script)

    if is_execution and dead_seat.role_id == "saint" and not ctx.is_impaired(dead_seat):
        alerts.append(f"圣徒 {dead_seat.seat_num}号({dead_seat.name}) 被处决，邪恶阵营获胜！")
        room.win_suggestion = {"winner": "evil", "reason": "圣徒被处决，邪恶阵营获胜"}
        return alerts

    dead_role = script.get_role(dead_seat.role_id or "")
    if dead_role and dead_role.team == "demon":
        alive_before = len([s for s in room.seats if s.alive]) + 1
        sw = scarlet_woman_successor(room, script, alive_before)
        if sw is not None:
            if not sw.original_role_id:
                sw.original_role_id = sw.role_id
            sw.role_id = "imp"
            sw.apparent_role_id = None
            sw.reminders.append(
                Reminder(
                    id=uuid.uuid4().hex[:8],
                    role_id="scarlet_woman",
                    label="是恶魔",
                    single_round=False,
                )
            )
            deliver_info_to_seat(
                room, sw, "恶魔已死亡，你因猩红女郎能力成为了新的小恶魔！"
            )
            alerts.append(
                f"恶魔死亡且此前存活 {alive_before} 人（≥5），猩红女郎 {sw.seat_num}号({sw.name}) 已接任为小恶魔！"
            )
        else:
            alerts.append("恶魔死亡且无猩红女郎接任，善良阵营获胜！")

    room.win_suggestion = check_win_suggestion(room, script)
    return alerts


def execute_seat(
    room: Room, script: ScriptDefinition, target_sn: int
) -> list[str]:
    """Execute a seat during the day and run Saint / Scarlet Woman / win checks."""
    seat = _get_seat(room, target_sn)
    seat.alive = False
    room.executed_today_seat = target_sn
    room.on_the_block_seat = None
    room.on_the_block_votes = 0
    room.tied_votes = 0
    seat.reminders.append(
        Reminder(
            id=uuid.uuid4().hex[:8],
            role_id="undertaker",
            label="今日处决",
            single_round=True,
        )
    )
    alerts = handle_death_triggers(room, script, seat, is_execution=True)
    room.day_alerts = alerts
    return alerts


def slayer_shoot(
    room: Room, script: ScriptDefinition, shooter_sn: int, target_sn: int
) -> tuple[bool, list[str]]:
    """Process a public Slayer shot; returns (should_die, alerts)."""
    shooter = _get_seat(room, shooter_sn)
    target = _get_seat(room, target_sn)
    alerts: list[str] = []

    already_used = any(
        r.role_id == "slayer" and r.label == "已用技能" for r in shooter.reminders
    )
    _mark_used_ability(shooter, "slayer")
    if already_used:
        alerts.append(f"注意：{shooter_sn}号({shooter.name}) 此前已标记过「已用技能」。")

    ctx = NightContext(room=room, script=script)
    should_die = False
    if shooter.role_id == "slayer" and not ctx.is_impaired(shooter) and not already_used:
        is_demon, can_misreg = ctx.registers_as(target, "demon")
        if is_demon:
            should_die = True
            alerts.append(
                f"猎手命中！{target_sn}号({target.name}) 是恶魔，请点击「击杀 {target_sn}号」使其死亡。"
            )
        elif can_misreg:
            alerts.append(
                f"猎手提示：{target_sn}号({target.name}) 是陌客，说书人可决定是否当作恶魔击杀。"
            )
        else:
            alerts.append(f"猎手向 {target_sn}号({target.name}) 开枪，无事发生。")
    else:
        alerts.append(f"{shooter_sn}号({shooter.name}) 公开对 {target_sn}号({target.name}) 开枪，无事发生。")

    room.day_alerts = alerts
    return should_die, alerts
