from __future__ import annotations

import random
import uuid

from botc_helper.models.room import Reminder, Room, Seat
from botc_helper.models.script import RoleDef, ScriptDefinition

MISLED_ROLE_TEAMS: dict[str, tuple[str, ...]] = {
    "drunk": ("townsfolk",),
    "lunatic": ("demon",),
    "marionette": ("townsfolk", "outsider"),
}

# (townsfolk, outsider, minion, demon)
BASE_DISTRIBUTION: dict[int, tuple[int, int, int, int]] = {
    5: (3, 0, 1, 1),
    6: (3, 1, 1, 1),
    7: (5, 0, 1, 1),
    8: (5, 1, 1, 1),
    9: (5, 2, 1, 1),
    10: (7, 0, 2, 1),
    11: (7, 1, 2, 1),
    12: (7, 2, 2, 1),
    13: (9, 0, 3, 1),
    14: (9, 1, 3, 1),
    15: (9, 2, 3, 1),
}


def compute_expected_counts(
    player_count: int,
    role_ids: list[str],
    script: ScriptDefinition,
) -> tuple[dict[str, int] | None, list[str]]:
    """Compute expected role team counts and modifier descriptions."""
    base = BASE_DISTRIBUTION.get(player_count)
    if base is None:
        return None, [f"当前人数为 {player_count} 人，标准配比支持 5–15 人"]

    counts = {
        "townsfolk": base[0],
        "outsider": base[1],
        "minion": base[2],
        "demon": base[3],
    }
    notes: list[str] = []
    for rid in role_ids:
        role = script.get_role(rid)
        if not role or not role.setup_modifier:
            continue
        parts: list[str] = []
        for team, delta in role.setup_modifier.items():
            if team in counts:
                counts[team] = max(0, counts[team] + delta)
            team_cn = {
                "townsfolk": "镇民",
                "outsider": "外来者",
                "minion": "爪牙",
                "demon": "恶魔",
            }.get(team, team)
            sign = "+" if delta > 0 else ""
            parts.append(f"{team_cn}{sign}{delta}")
        if parts:
            notes.append(f"{role.name}：{'、'.join(parts)}")
    return counts, notes


def validate_setup(room: Room, script: ScriptDefinition) -> list[str]:
    """Validate current role assignment and return human-readable warnings."""
    warnings: list[str] = []
    std_seats = [s for s in room.seats if not s.is_traveller]
    count = len(std_seats)
    if count < 5 or count > 15:
        warnings.append(f"当前共 {count} 个标准座位，建议 5–15 人开局（旅行者不计入）。")

    assigned_roles: list[RoleDef] = []
    seen_ids: dict[str, int] = {}
    actual_counts = {"townsfolk": 0, "outsider": 0, "minion": 0, "demon": 0}

    for seat in std_seats:
        if not seat.role_id:
            warnings.append(f"{seat.seat_num}号({seat.name}) 尚未分配角色。")
            continue
        role = script.get_role(seat.role_id)
        if not role:
            warnings.append(f"{seat.seat_num}号角色 {seat.role_id} 不在当前剧本中。")
            continue
        assigned_roles.append(role)
        if role.team in actual_counts:
            actual_counts[role.team] += 1
        seen_ids[role.id] = seen_ids.get(role.id, 0) + 1

    for rid, cnt in seen_ids.items():
        if cnt > 1:
            role = script.get_role(rid)
            name = role.name if role else rid
            warnings.append(f"角色「{name}」重复分配了 {cnt} 次。")

    expected, mod_notes = compute_expected_counts(
        count, [r.id for r in assigned_roles], script
    )
    if expected is not None and len(assigned_roles) == count:
        has_sentinel = "sentinel" in room.fabled_ids
        is_match = actual_counts == expected
        if not is_match and has_sentinel:
            # Sentinel allows +/- 1 outsider offset (with opposite townsfolk offset)
            diff_o = actual_counts["outsider"] - expected["outsider"]
            diff_t = actual_counts["townsfolk"] - expected["townsfolk"]
            if (
                abs(diff_o) == 1
                and diff_t == -diff_o
                and actual_counts["minion"] == expected["minion"]
                and actual_counts["demon"] == expected["demon"]
            ):
                is_match = True
        if not is_match:
            warnings.append(
                "阵营人数与推荐配比不一致："
                f"当前 镇{actual_counts['townsfolk']}/外{actual_counts['outsider']}/"
                f"爪{actual_counts['minion']}/魔{actual_counts['demon']}，"
                f"推荐 镇{expected['townsfolk']}/外{expected['outsider']}/"
                f"爪{expected['minion']}/魔{expected['demon']}"
                + (f"（{'；'.join(mod_notes)}）" if mod_notes else "")
            )

    in_play_ids = {r.id for r in assigned_roles}
    for idx, seat in enumerate(std_seats):
        if seat.role_id == "drunk":
            fake = script.get_role(seat.apparent_role_id or "")
            if not fake or fake.team != "townsfolk":
                warnings.append(f"{seat.seat_num}号(酒鬼) 未设置有效的镇民伪装角色。")
            elif fake.id in in_play_ids:
                warnings.append(
                    f"{seat.seat_num}号(酒鬼) 伪装角色「{fake.name}」已在场，建议更换为不在场镇民。"
                )
        elif seat.role_id == "lunatic":
            fake = script.get_role(seat.apparent_role_id or "")
            if not fake or fake.team != "demon":
                warnings.append(f"{seat.seat_num}号(疯子) 未设置有效的恶魔伪装角色。")
        elif seat.role_id == "marionette":
            fake = script.get_role(seat.apparent_role_id or "")
            if not fake or fake.team not in ("townsfolk", "outsider"):
                warnings.append(f"{seat.seat_num}号(提线木偶) 未设置有效的善良伪装角色。")
            elif fake.id in in_play_ids:
                warnings.append(
                    f"{seat.seat_num}号(提线木偶) 伪装角色「{fake.name}」已在场，建议更换为不在场善良角色。"
                )
            # Check adjacency to Demon in circular seating order
            all_seats = room.seats
            n_all = len(all_seats)
            pos = next((i for i, x in enumerate(all_seats) if x.seat_num == seat.seat_num), -1)
            if pos >= 0 and n_all >= 2:
                neighbors = [all_seats[(pos - 1) % n_all], all_seats[(pos + 1) % n_all]]
                adj_demon = any(
                    (nr := script.get_role(nb.role_id or "")) and nr.team == "demon"
                    for nb in neighbors
                )
                if not adj_demon:
                    warnings.append(
                        f"{seat.seat_num}号(提线木偶) 按规则必须与恶魔邻座，请调整座位或角色。"
                    )

    misled_fakes = {
        s.apparent_role_id
        for s in std_seats
        if s.role_id in ("drunk", "marionette") and s.apparent_role_id
    }
    for bluff_id in room.bluffs:
        if bluff_id in in_play_ids:
            role = script.get_role(bluff_id)
            warnings.append(f"恶魔伪装身份「{role.name if role else bluff_id}」已在场。")
        if bluff_id in misled_fakes:
            role = script.get_role(bluff_id)
            warnings.append(
                f"恶魔伪装身份「{role.name if role else bluff_id}」与酒鬼/提线木偶以为的角色冲突。"
            )

    return warnings


def set_seat_red_herring(room: Room, seat_num: int | None) -> None:
    """Update room.red_herring_seat and synchronize the 干扰项 reminder token."""
    for seat in room.seats:
        seat.reminders = [
            r
            for r in seat.reminders
            if not (r.role_id == "fortune_teller" and r.label in ("干扰项", "红鲱鱼"))
        ]
    room.red_herring_seat = seat_num
    if seat_num is not None:
        for seat in room.seats:
            if seat.seat_num == seat_num:
                seat.reminders.append(
                    Reminder(
                        id=uuid.uuid4().hex[:8],
                        role_id="fortune_teller",
                        label="干扰项",
                        single_round=False,
                    )
                )
                break


def auto_setup(
    room: Room, script: ScriptDefinition, seed: int | None = None
) -> list[str]:
    """Randomly assign roles, drunk fake role, demon bluffs, and red herring."""
    std_seats = [s for s in room.seats if not s.is_traveller]
    count = len(std_seats)
    if count < 5 or count > 15:
        raise ValueError("自动发牌仅支持 5–15 名标准玩家")

    rng = random.Random(seed if seed is not None else room.seed)
    base = BASE_DISTRIBUTION[count]
    t_need, o_need, m_need, d_need = base

    demons_pool = script.roles_by_team("demon")
    minions_pool = script.roles_by_team("minion")
    outsiders_pool = script.roles_by_team("outsider")
    townsfolk_pool = script.roles_by_team("townsfolk")

    if len(demons_pool) < d_need or len(minions_pool) < m_need:
        raise ValueError("剧本中邪恶角色数量不足，无法自动配牌")

    chosen_demons = rng.sample(demons_pool, d_need)
    chosen_minions = rng.sample(minions_pool, m_need)

    # Apply setup modifiers (e.g., Baron: +2 outsiders, -2 townsfolk)
    for role in chosen_demons + chosen_minions:
        if role.setup_modifier:
            o_need += role.setup_modifier.get("outsider", 0)
            t_need += role.setup_modifier.get("townsfolk", 0)

    o_need = max(0, min(o_need, len(outsiders_pool)))
    t_need = count - d_need - m_need - o_need
    if t_need < 0 or t_need > len(townsfolk_pool):
        raise ValueError("剧本中善良角色数量不足，无法满足当前人数配比")

    chosen_outsiders = rng.sample(outsiders_pool, o_need)
    chosen_townsfolk = rng.sample(townsfolk_pool, t_need)

    chosen_roles = chosen_townsfolk + chosen_outsiders + chosen_minions + chosen_demons
    rng.shuffle(chosen_roles)

    for seat, role in zip(std_seats, chosen_roles):
        seat.role_id = role.id
        seat.original_role_id = role.id
        seat.apparent_role_id = None
        seat.alignment = None
        seat.alive = True
        seat.ghost_vote_used = False
        seat.reminders = []

    in_play_ids = {r.id for r in chosen_roles}

    # Apparent roles for misled characters (drunk / lunatic / marionette)
    misled_fakes: set[str] = set()
    for seat in room.seats:
        if seat.role_id == "drunk":
            available_towns = [r for r in townsfolk_pool if r.id not in in_play_ids and r.id not in misled_fakes]
            if not available_towns:
                available_towns = [r for r in townsfolk_pool if r.id != "drunk"]
            fake = rng.choice(available_towns)
            seat.apparent_role_id = fake.id
            misled_fakes.add(fake.id)
        elif seat.role_id == "lunatic":
            fake = chosen_demons[0] if chosen_demons else (rng.choice(demons_pool) if demons_pool else None)
            if fake:
                seat.apparent_role_id = fake.id
        elif seat.role_id == "marionette":
            good_pool = townsfolk_pool + outsiders_pool
            avail_good = [
                r
                for r in good_pool
                if r.id not in in_play_ids and r.id not in misled_fakes and r.id != "drunk"
            ]
            if not avail_good:
                avail_good = [r for r in good_pool if r.id != "drunk"]
            if avail_good:
                fake = rng.choice(avail_good)
                seat.apparent_role_id = fake.id
                misled_fakes.add(fake.id)

    # Bluffs: 3 out-of-play good roles, excluding drunk/marionette fake role(s)
    bluff_candidates = [
        r
        for r in (townsfolk_pool + outsiders_pool)
        if r.id not in in_play_ids and r.id not in misled_fakes and r.id != "drunk"
    ]
    bluff_count = min(3, len(bluff_candidates))
    room.bluffs = [r.id for r in rng.sample(bluff_candidates, bluff_count)]

    # Red herring only if a REAL fortune_teller is in play (Drunk FT has no real red herring)
    has_ft = any(s.role_id == "fortune_teller" for s in room.seats)
    if has_ft:
        good_seats = [
            s
            for s in room.seats
            if (r := script.get_role(s.role_id or "")) and r.team in ("townsfolk", "outsider")
        ]
        if good_seats:
            rh = rng.choice(good_seats)
            set_seat_red_herring(room, rh.seat_num)
    else:
        set_seat_red_herring(room, None)

    room.setup_warnings = validate_setup(room, script)
    return room.setup_warnings
