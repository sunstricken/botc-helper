from __future__ import annotations

import random
from dataclasses import dataclass, field

from botc_helper.models.room import Room, Seat
from botc_helper.models.script import RoleDef, ScriptDefinition


@dataclass
class NightContext:
    """Contextual rule helpers passed to RoleHandler hooks."""

    room: Room
    script: ScriptDefinition
    rng: random.Random = field(default_factory=random.Random)

    @property
    def is_first_night(self) -> bool:
        return self.room.night_num == 1

    @property
    def night_num(self) -> int:
        return self.room.night_num

    def seat_by_num(self, seat_num: int) -> Seat | None:
        for seat in self.room.seats:
            if seat.seat_num == seat_num:
                return seat
        return None

    def real_role(self, seat: Seat) -> RoleDef | None:
        if not seat.role_id:
            return None
        return self.script.get_role(seat.role_id)

    def effective_role(self, seat: Seat) -> RoleDef | None:
        """For Drunk and Marionette, returns their apparent role; otherwise real role."""
        if seat.role_id in ("drunk", "marionette") and seat.apparent_role_id:
            return self.script.get_role(seat.apparent_role_id)
        return self.real_role(seat)

    def is_impaired(self, seat: Seat) -> bool:
        """True if seat is Drunk, Marionette, Poisoned, or otherwise Drunk-marked."""
        if seat.role_id in ("drunk", "marionette"):
            return True
        return any(r.label in ("中毒", "醉酒") for r in seat.reminders)

    def vortox_active(self) -> bool:
        """True if a living, healthy Vortox is in play."""
        return any(
            s.alive and s.role_id == "vortox" and not self.is_impaired(s)
            for s in self.room.seats
        )

    def has_reminder(self, seat: Seat, label: str) -> bool:
        return any(r.label == label for r in seat.reminders)

    def alive_seats(self) -> list[Seat]:
        return [s for s in self.room.seats if s.alive]

    def all_neighbors(self, seat: Seat) -> tuple[Seat | None, Seat | None]:
        """Return (left, right) adjacent seats in circular order."""
        seats = self.room.seats
        n = len(seats)
        if n <= 1:
            return (None, None)
        idx = next((i for i, s in enumerate(seats) if s.seat_num == seat.seat_num), -1)
        if idx < 0:
            return (None, None)
        left = seats[(idx - 1) % n]
        right = seats[(idx + 1) % n]
        if n == 2:
            return (left, None)
        return (left, right)

    def alive_neighbors(self, seat: Seat) -> tuple[Seat | None, Seat | None]:
        """Return closest living (left, right) neighbors."""
        seats = self.room.seats
        n = len(seats)
        if n <= 1:
            return (None, None)
        idx = next((i for i, s in enumerate(seats) if s.seat_num == seat.seat_num), -1)
        if idx < 0:
            return (None, None)

        left: Seat | None = None
        for offset in range(1, n):
            cand = seats[(idx - offset) % n]
            if cand.alive:
                left = cand
                break

        right: Seat | None = None
        for offset in range(1, n):
            cand = seats[(idx + offset) % n]
            if cand.alive:
                right = cand
                break

        if left and right and left.seat_num == right.seat_num:
            return (left, None)
        return (left, right)

    def seat_is_evil(self, seat: Seat) -> bool:
        """Return actual alignment taking explicit override into account."""
        if seat.alignment is not None:
            return seat.alignment == "evil"
        role = self.real_role(seat)
        if not role:
            return False
        return role.team in ("minion", "demon")

    def registers_as(self, seat: Seat, query: str) -> tuple[bool, bool]:
        """Return (default_match, can_misregister) for alignment/team queries.

        query in {'good', 'evil', 'townsfolk', 'outsider', 'minion', 'demon'}.
        """
        role = self.real_role(seat)
        if not role and seat.alignment is None:
            return (False, False)

        is_evil = self.seat_is_evil(seat)
        if query == "evil":
            default_match = is_evil
        elif query == "good":
            default_match = not is_evil
        else:
            default_match = bool(role and role.team == query)

        can_misregister = False
        if role and not self.is_impaired(seat):
            if role.id == "recluse" and query in ("evil", "minion", "demon"):
                can_misregister = True
            elif role.id == "spy" and query in ("good", "townsfolk", "outsider"):
                can_misregister = True

        return (default_match, can_misregister)


def list_single_round_reminders(room: Room) -> list[dict]:
    """Collect all single-round reminders currently on seats."""
    items: list[dict] = []
    for seat in room.seats:
        for rem in seat.reminders:
            if rem.single_round:
                items.append(
                    {
                        "seat_num": seat.seat_num,
                        "seat_name": seat.name,
                        "reminder_id": rem.id,
                        "role_id": rem.role_id,
                        "label": rem.label,
                    }
                )
    return items


def scarlet_woman_successor(
    room: Room, script: ScriptDefinition, alive_before: int
) -> Seat | None:
    """Return eligible Scarlet Woman seat to become Demon if alive_before >= 5."""
    if alive_before < 5:
        return None
    ctx = NightContext(room=room, script=script)
    for seat in room.seats:
        if seat.alive and seat.role_id == "scarlet_woman" and not ctx.is_impaired(seat):
            return seat
    return None


def check_win_suggestion(
    room: Room, script: ScriptDefinition, at_dusk: bool = False
) -> dict | None:
    """Evaluate board state and return an endgame suggestion if a win condition is met."""
    ctx = NightContext(room=room, script=script)
    alive_seats = [s for s in room.seats if s.alive and not s.is_traveller]
    demons_alive = [
        s
        for s in room.seats
        if not s.is_traveller
        and (r := script.get_role(s.role_id or ""))
        and r.team == "demon"
        and (
            s.alive
            or (
                s.role_id == "zombuul"
                and any(rem.role_id == "zombuul" and rem.label == "假死" for rem in s.reminders)
            )
        )
    ]

    # Executed Saint / Evil Twin pair check
    if room.executed_today_seat is not None:
        exec_seat = next(
            (s for s in room.seats if s.seat_num == room.executed_today_seat), None
        )
        if exec_seat and exec_seat.role_id == "saint":
            if not ctx.is_impaired(exec_seat):
                return {"winner": "evil", "reason": "圣徒被处决，邪恶阵营获胜"}
        if exec_seat and any(
            rem.role_id == "evil_twin" and rem.label == "双子" for rem in exec_seat.reminders
        ):
            has_live_et = any(
                s.alive and s.role_id == "evil_twin" and not ctx.is_impaired(s)
                for s in room.seats
            )
            if has_live_et:
                return {"winner": "evil", "reason": "善良对立双子被处决，邪恶阵营获胜"}

    if not demons_alive:
        # Evil Twin blocks good victory if both Evil Twin and their good twin are alive
        has_live_et = any(
            s.alive and s.role_id == "evil_twin" and not ctx.is_impaired(s)
            for s in room.seats
        )
        has_live_good_twin = any(
            s.alive
            and s.role_id != "evil_twin"
            and any(rem.role_id == "evil_twin" and rem.label == "双子" for rem in s.reminders)
            for s in room.seats
        )
        if not (has_live_et and has_live_good_twin):
            return {"winner": "good", "reason": "场上已无存活恶魔，善良阵营获胜"}

    if len(alive_seats) <= 2 and demons_alive:
        return {"winner": "evil", "reason": "仅剩 2 名或更少存活玩家且恶魔存活，邪恶阵营获胜"}

    # Vortox no-execution check at dusk
    if (
        at_dusk
        and room.day_num >= 1
        and room.executed_today_seat is None
        and ctx.vortox_active()
    ):
        return {"winner": "evil", "reason": "涡流在场且今日无人被处决，邪恶阵营获胜"}

    # Mayor 3-alive no-execution check only at dusk
    if (
        at_dusk
        and len(alive_seats) == 3
        and room.executed_today_seat is None
        and room.day_num >= 1
    ):
        for s in alive_seats:
            if s.role_id == "mayor" and not ctx.is_impaired(s):
                return {"winner": "good", "reason": "仅剩 3 名玩家存活且今日无人被处决（镇长胜利）"}

    return None
