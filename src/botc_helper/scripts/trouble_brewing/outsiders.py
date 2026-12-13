from __future__ import annotations

from typing import TYPE_CHECKING

from botc_helper.models.room import ChoosePrompt, Seat
from botc_helper.scripts.base import (
    DecisionEffect,
    InfoSuggestion,
    RoleHandler,
    register_role,
)

if TYPE_CHECKING:
    from botc_helper.engine.rules import NightContext


@register_role("butler")
class ButlerHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(
            step_id="",
            text="管家：请选择除你以外的一名玩家作为明日投票时的「主人」",
            count=1,
            allow_self=False,
            allow_dead=True,
        )

    def apply_decision(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> DecisionEffect:
        if not choices:
            return DecisionEffect()
        removals = [
            (s.seat_num, "主人")
            for s in ctx.room.seats
            if any(r.role_id == "butler" and r.label == "主人" for r in s.reminders)
        ]
        return DecisionEffect(
            remove_reminders=removals,
            add_reminders=[(choices[0], "butler", "主人", False)],
        )

    def suggest_info(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> InfoSuggestion:
        return InfoSuggestion(text="今晚你没有获得信息。", reliable=True)


@register_role("drunk")
class DrunkHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return False


@register_role("recluse")
class RecluseHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return False


@register_role("saint")
class SaintHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return False
