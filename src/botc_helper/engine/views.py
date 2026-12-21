from __future__ import annotations

from typing import Any

from botc_helper.engine.rules import list_single_round_reminders
from botc_helper.models.room import Room, Seat
from botc_helper.models.script import RoleDef, ScriptDefinition


def _lookup_role(
    role_id: str | None,
    script: ScriptDefinition,
    catalog_roles: dict[str, RoleDef] | None = None,
) -> RoleDef | None:
    if not role_id:
        return None
    r = script.get_role(role_id)
    if r is not None:
        return r
    if catalog_roles:
        return catalog_roles.get(role_id)
    return None


def _public_seats(
    room: Room,
    script: ScriptDefinition,
    catalog_roles: dict[str, RoleDef] | None = None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for s in room.seats:
        entry: dict[str, Any] = {
            "seat_num": s.seat_num,
            "name": s.name,
            "alive": s.alive,
            "ghost_vote_used": s.ghost_vote_used,
            "online": s.online,
            "bound": s.bound,
            "is_traveller": s.is_traveller,
        }
        if s.is_traveller and s.role_id:
            tr = _lookup_role(s.role_id, script, catalog_roles)
            entry["traveller_role_id"] = s.role_id
            entry["traveller_role_name"] = tr.name if tr else s.role_id
        items.append(entry)
    return items


def _special_list(
    ids: list[str], catalog_roles: dict[str, RoleDef] | None
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not catalog_roles:
        return out
    for rid in ids:
        r = catalog_roles.get(rid)
        if r:
            out.append(
                {
                    "id": r.id,
                    "name": r.name,
                    "team": r.team,
                    "ability": r.ability,
                }
            )
    return out


def _public_nomination(room: Room) -> dict[str, Any] | None:
    if not room.active_nomination:
        return None
    nom = room.active_nomination
    return {
        "nominator": nom.get("nominator"),
        "nominee": nom.get("nominee"),
        "open": nom.get("open", False),
        "closed": nom.get("closed", False),
        "yes_count": len(nom.get("yes_seats", [])),
        "yes_seats": list(nom.get("yes_seats", [])),
        "threshold": nom.get("threshold", 0),
        "passed": nom.get("passed", False),
        "voted_seats": list(nom.get("voted_seats", [])),
        "vote_order": list(nom.get("vote_order", [])),
    }


def _find_butler_master(room: Room) -> dict[str, int] | None:
    butler = next((s for s in room.seats if s.alive and s.role_id == "butler"), None)
    if not butler:
        return None
    master = next(
        (
            s
            for s in room.seats
            if any(r.role_id == "butler" and r.label == "主人" for r in s.reminders)
        ),
        None,
    )
    if not master:
        return None
    return {"butler_seat": butler.seat_num, "master_seat": master.seat_num}


def build_public_script_dict(script: ScriptDefinition) -> dict[str, Any]:
    """Precompute serializable public script definition for caching across broadcasts."""
    return {
        "id": script.id,
        "name": script.name,
        "roles": [
            {
                "id": r.id,
                "name": r.name,
                "team": r.team,
                "ability": r.ability,
                "first_night": r.first_night,
                "other_night": r.other_night,
            }
            for r in script.roles
        ],
        "first_night_order": list(script.first_night_order),
        "other_night_order": list(script.other_night_order),
        "jinxes": [j.model_dump() for j in script.jinxes],
    }


def build_catalog_specials(
    catalog_roles: dict[str, RoleDef] | None,
) -> dict[str, list[dict[str, Any]]]:
    """Precompute travellers/fabled/loric list dict for storyteller views."""
    specials: dict[str, list[dict[str, Any]]] = {
        "travellers": [],
        "fabled": [],
        "loric": [],
    }
    if catalog_roles:
        for r in catalog_roles.values():
            item = {"id": r.id, "name": r.name, "team": r.team, "ability": r.ability}
            if r.team == "traveller":
                specials["travellers"].append(item)
            elif r.team == "fabled":
                specials["fabled"].append(item)
            elif r.team == "loric":
                specials["loric"].append(item)
    return specials


def public_base(
    room: Room,
    script: ScriptDefinition,
    catalog_roles: dict[str, RoleDef] | None = None,
    script_public: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "code": room.code,
        "version": room.version,
        "phase": room.phase,
        "day_num": room.day_num,
        "night_num": room.night_num,
        "settings": room.settings.model_dump(),
        "script": script_public if script_public is not None else build_public_script_dict(script),
        "fabled": _special_list(room.fabled_ids, catalog_roles),
        "loric": _special_list(room.loric_ids, catalog_roles),
        "seats": _public_seats(room, script, catalog_roles),
        "dawn_deaths": list(room.dawn_deaths),
        "executed_today_seat": room.executed_today_seat,
        "nominators_today": list(room.nominators_today),
        "nominees_today": list(room.nominees_today),
        "on_the_block_seat": room.on_the_block_seat,
        "on_the_block_votes": room.on_the_block_votes,
        "active_nomination": _public_nomination(room),
        "active_exile": dict(room.active_exile) if room.active_exile else None,
        "day_nominations_history": list(room.day_nominations_history),
        "timer_ends_at": room.timer_ends_at,
        "timer_label": room.timer_label,
        "winner": room.winner,
        "win_reason": room.win_reason,
    }


_public_base = public_base


def endgame_reveal(
    room: Room,
    script: ScriptDefinition,
    catalog_roles: dict[str, RoleDef] | None = None,
) -> dict[str, Any] | None:
    if room.phase != "ended" or not room.settings.reveal_on_end:
        return None
    revealed_seats = []
    for s in room.seats:
        role = _lookup_role(s.role_id, script, catalog_roles)
        apparent = _lookup_role(s.apparent_role_id, script, catalog_roles)
        revealed_seats.append(
            {
                "seat_num": s.seat_num,
                "name": s.name,
                "alive": s.alive,
                "is_traveller": s.is_traveller,
                "alignment": s.alignment,
                "role_id": s.role_id,
                "role_name": role.name if role else "",
                "team": role.team if role else "",
                "apparent_role_id": s.apparent_role_id,
                "apparent_role_name": apparent.name if apparent else "",
                "original_role_id": s.original_role_id,
            }
        )
    return {
        "seats": revealed_seats,
        "bluffs": list(room.bluffs),
        "logs": [entry.model_dump() for entry in room.logs],
    }


_endgame_reveal = endgame_reveal


def st_view(
    room: Room,
    script: ScriptDefinition,
    can_undo: bool = False,
    can_redo: bool = False,
    catalog_roles: dict[str, RoleDef] | None = None,
    catalog_specials: dict[str, list[dict[str, Any]]] | None = None,
    script_full: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Full storyteller view including grimoire, night queue, specials, and logs."""
    seats_data = []
    for s in room.seats:
        role = _lookup_role(s.role_id, script, catalog_roles)
        apparent = _lookup_role(s.apparent_role_id, script, catalog_roles)
        seats_data.append(
            {
                "seat_num": s.seat_num,
                "name": s.name,
                "bound": s.bound,
                "online": s.online,
                "is_traveller": s.is_traveller,
                "alignment": s.alignment,
                "role_id": s.role_id,
                "role_name": role.name if role else "",
                "team": role.team if role else "",
                "apparent_role_id": s.apparent_role_id,
                "apparent_role_name": apparent.name if apparent else "",
                "original_role_id": s.original_role_id,
                "alive": s.alive,
                "ghost_vote_used": s.ghost_vote_used,
                "reminders": [r.model_dump() for r in s.reminders],
                "current_choose": s.current_choose.model_dump() if s.current_choose else None,
                "current_info": s.current_info.model_dump() if s.current_info else None,
            }
        )

    specials = (
        catalog_specials
        if catalog_specials is not None
        else build_catalog_specials(catalog_roles)
    )

    return {
        "role": "st",
        "code": room.code,
        "version": room.version,
        "phase": room.phase,
        "day_num": room.day_num,
        "night_num": room.night_num,
        "settings": room.settings.model_dump(),
        "script": script_full if script_full is not None else script.model_dump(),
        "fabled_ids": list(room.fabled_ids),
        "loric_ids": list(room.loric_ids),
        "fabled": _special_list(room.fabled_ids, catalog_roles),
        "loric": _special_list(room.loric_ids, catalog_roles),
        "catalog_specials": specials,
        "seats": seats_data,
        "bluffs": list(room.bluffs),
        "red_herring_seat": room.red_herring_seat,
        "setup_warnings": list(room.setup_warnings),
        "night_queue": list(room.night_queue),
        "night_cursor": room.night_cursor,
        "night_step_state": dict(room.night_step_state),
        "single_round_reminders": list_single_round_reminders(room),
        "pending_deaths": list(room.pending_deaths),
        "pending_dawn_notes": list(room.pending_dawn_notes),
        "dawn_deaths": list(room.dawn_deaths),
        "executed_today_seat": room.executed_today_seat,
        "nominators_today": list(room.nominators_today),
        "nominees_today": list(room.nominees_today),
        "on_the_block_seat": room.on_the_block_seat,
        "on_the_block_votes": room.on_the_block_votes,
        "active_nomination": room.active_nomination,
        "active_exile": dict(room.active_exile) if room.active_exile else None,
        "day_nominations_history": list(room.day_nominations_history),
        "butler_master": _find_butler_master(room),
        "timer_ends_at": room.timer_ends_at,
        "timer_label": room.timer_label,
        "can_undo": can_undo,
        "can_redo": can_redo,
        "day_alerts": list(room.day_alerts),
        "winner": room.winner,
        "win_reason": room.win_reason,
        "win_suggestion": room.win_suggestion,
        "logs": [entry.model_dump() for entry in room.logs],
    }


def player_view(
    room: Room,
    seat: Seat,
    script: ScriptDefinition,
    catalog_roles: dict[str, RoleDef] | None = None,
    script_public: dict[str, Any] | None = None,
    precomputed_base: dict[str, Any] | None = None,
    precomputed_reveal: dict[str, Any] | None | object = ...,
) -> dict[str, Any]:
    """Filtered player view. Never exposes other roles or the 'drunk' identity."""
    base = (
        dict(precomputed_base)
        if precomputed_base is not None
        else public_base(room, script, catalog_roles, script_public=script_public)
    )

    self_role_data: dict[str, Any] | None = None
    self_alignment: str | None = None
    if (room.phase != "lobby" or seat.is_traveller) and seat.role_id:
        is_misled = seat.role_id in ("drunk", "lunatic", "marionette") and bool(seat.apparent_role_id)
        display_role_id = seat.apparent_role_id if is_misled else seat.role_id
        role_def = _lookup_role(display_role_id, script, catalog_roles)
        if role_def:
            # Never expose drunk / lunatic / marionette identity to the misled player
            shown_team = role_def.team
            if seat.role_id == "drunk":
                shown_team = "townsfolk"
            elif seat.role_id == "lunatic":
                shown_team = "demon"
            elif seat.role_id == "marionette":
                shown_team = role_def.team
            self_role_data = {
                "id": role_def.id,
                "name": role_def.name,
                "team": shown_team,
                "ability": role_def.ability,
            }
            if seat.alignment is not None:
                self_alignment = seat.alignment
            elif seat.role_id in ("drunk", "marionette"):
                self_alignment = "good"
            elif seat.role_id == "lunatic":
                self_alignment = "evil"
            else:
                self_alignment = "evil" if role_def.team in ("minion", "demon") else "good"

    my_vote: bool | None = None
    if room.active_nomination:
        votes_map = room.active_nomination.get("votes", {})
        if str(seat.seat_num) in votes_map:
            my_vote = bool(votes_map[str(seat.seat_num)])
        elif seat.seat_num in votes_map:
            my_vote = bool(votes_map[seat.seat_num])

    my_exile_vote: bool | None = None
    if room.active_exile:
        evotes = room.active_exile.get("votes", {})
        if str(seat.seat_num) in evotes:
            my_exile_vote = bool(evotes[str(seat.seat_num)])

    my_master_seat: int | None = None
    if seat.role_id == "butler":
        master = next(
            (
                s
                for s in room.seats
                if any(r.role_id == "butler" and r.label == "主人" for r in s.reminders)
            ),
            None,
        )
        if master:
            my_master_seat = master.seat_num

    base["role"] = "player"
    base["me"] = {
        "seat_num": seat.seat_num,
        "name": seat.name,
        "alive": seat.alive,
        "is_traveller": seat.is_traveller,
        "alignment": self_alignment,
        "ghost_vote_used": seat.ghost_vote_used,
        "assigned_role": self_role_data,
        "current_choose": seat.current_choose.model_dump() if seat.current_choose else None,
        "current_info": seat.current_info.model_dump() if seat.current_info else None,
        "info_history": [c.model_dump() for c in seat.info_history],
        "my_vote": my_vote,
        "my_exile_vote": my_exile_vote,
        "my_master_seat": my_master_seat,
    }
    if precomputed_reveal is ...:
        reveal = endgame_reveal(room, script, catalog_roles)
    else:
        reveal = precomputed_reveal  # type: ignore[assignment]
    if reveal is not None:
        base["reveal"] = reveal
    return base


def board_view(
    room: Room,
    script: ScriptDefinition,
    catalog_roles: dict[str, RoleDef] | None = None,
    script_public: dict[str, Any] | None = None,
    precomputed_base: dict[str, Any] | None = None,
    precomputed_reveal: dict[str, Any] | None | object = ...,
) -> dict[str, Any]:
    """Public board/spectator view. Strictly hides all secret roles and night info."""
    base = (
        dict(precomputed_base)
        if precomputed_base is not None
        else public_base(room, script, catalog_roles, script_public=script_public)
    )
    base["role"] = "board"
    if precomputed_reveal is ...:
        reveal = endgame_reveal(room, script, catalog_roles)
    else:
        reveal = precomputed_reveal  # type: ignore[assignment]
    if reveal is not None:
        base["reveal"] = reveal
    return base
