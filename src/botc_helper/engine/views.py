from __future__ import annotations

from typing import Any

from botc_helper.engine.rules import list_single_round_reminders
from botc_helper.models.room import Room, Seat
from botc_helper.models.script import ScriptDefinition


def _public_seats(room: Room) -> list[dict[str, Any]]:
    return [
        {
            "seat_num": s.seat_num,
            "name": s.name,
            "alive": s.alive,
            "ghost_vote_used": s.ghost_vote_used,
            "online": s.online,
            "bound": s.bound,
        }
        for s in room.seats
    ]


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
    }


def _public_base(room: Room, script: ScriptDefinition) -> dict[str, Any]:
    return {
        "code": room.code,
        "version": room.version,
        "phase": room.phase,
        "day_num": room.day_num,
        "night_num": room.night_num,
        "settings": room.settings.model_dump(),
        "script": {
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
        },
        "seats": _public_seats(room),
        "dawn_deaths": list(room.dawn_deaths),
        "executed_today_seat": room.executed_today_seat,
        "on_the_block_seat": room.on_the_block_seat,
        "on_the_block_votes": room.on_the_block_votes,
        "active_nomination": _public_nomination(room),
        "winner": room.winner,
        "win_reason": room.win_reason,
    }


def _endgame_reveal(room: Room, script: ScriptDefinition) -> dict[str, Any] | None:
    if room.phase != "ended" or not room.settings.reveal_on_end:
        return None
    revealed_seats = []
    for s in room.seats:
        role = script.get_role(s.role_id or "")
        apparent = script.get_role(s.apparent_role_id or "") if s.apparent_role_id else None
        revealed_seats.append(
            {
                "seat_num": s.seat_num,
                "name": s.name,
                "alive": s.alive,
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


def st_view(room: Room, script: ScriptDefinition) -> dict[str, Any]:
    """Full storyteller view including grimoire, night queue, and logs."""
    seats_data = []
    for s in room.seats:
        role = script.get_role(s.role_id or "")
        apparent = script.get_role(s.apparent_role_id or "") if s.apparent_role_id else None
        seats_data.append(
            {
                "seat_num": s.seat_num,
                "name": s.name,
                "bound": s.bound,
                "online": s.online,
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

    return {
        "role": "st",
        "code": room.code,
        "version": room.version,
        "phase": room.phase,
        "day_num": room.day_num,
        "night_num": room.night_num,
        "settings": room.settings.model_dump(),
        "script": script.model_dump(),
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
        "day_alerts": list(room.day_alerts),
        "winner": room.winner,
        "win_reason": room.win_reason,
        "win_suggestion": room.win_suggestion,
        "logs": [entry.model_dump() for entry in room.logs],
    }


def player_view(room: Room, seat: Seat, script: ScriptDefinition) -> dict[str, Any]:
    """Filtered player view. Never exposes other roles or the 'drunk' identity."""
    base = _public_base(room, script)

    self_role_data: dict[str, Any] | None = None
    if room.phase != "lobby" and seat.role_id:
        display_role_id = (
            seat.apparent_role_id
            if seat.role_id == "drunk" and seat.apparent_role_id
            else seat.role_id
        )
        role_def = script.get_role(display_role_id)
        if role_def:
            # Never expose 'drunk' to a drunk player
            self_role_data = {
                "id": role_def.id,
                "name": role_def.name,
                "team": "townsfolk" if seat.role_id == "drunk" else role_def.team,
                "ability": role_def.ability,
            }

    my_vote: bool | None = None
    if room.active_nomination:
        votes_map = room.active_nomination.get("votes", {})
        if str(seat.seat_num) in votes_map:
            my_vote = bool(votes_map[str(seat.seat_num)])
        elif seat.seat_num in votes_map:
            my_vote = bool(votes_map[seat.seat_num])

    base["role"] = "player"
    base["me"] = {
        "seat_num": seat.seat_num,
        "name": seat.name,
        "alive": seat.alive,
        "ghost_vote_used": seat.ghost_vote_used,
        "assigned_role": self_role_data,
        "current_choose": seat.current_choose.model_dump() if seat.current_choose else None,
        "current_info": seat.current_info.model_dump() if seat.current_info else None,
        "info_history": [c.model_dump() for c in seat.info_history],
        "my_vote": my_vote,
    }
    reveal = _endgame_reveal(room, script)
    if reveal is not None:
        base["reveal"] = reveal
    return base


def board_view(room: Room, script: ScriptDefinition) -> dict[str, Any]:
    """Public board/spectator view. Strictly hides all secret roles and night info."""
    base = _public_base(room, script)
    base["role"] = "board"
    reveal = _endgame_reveal(room, script)
    if reveal is not None:
        base["reveal"] = reveal
    return base
