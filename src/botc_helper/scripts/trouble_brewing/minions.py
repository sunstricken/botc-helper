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


@register_role("poisoner")
class PoisonerHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(
            step_id="",
            text="投毒者：请选择一名玩家，令其在今晚和明天白天中毒",
            count=1,
            allow_self=True,
            allow_dead=True,
        )

    def apply_decision(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> DecisionEffect:
        if not choices:
            return DecisionEffect()
        removals = [
            (s.seat_num, "中毒")
            for s in ctx.room.seats
            if any(
                r.role_id == "poisoner"
                and r.label == "中毒"
                and r.source_seat == seat.seat_num
                for r in s.reminders
            )
        ]
        if ctx.is_impaired(seat):
            return DecisionEffect(
                remove_reminders=removals,
                notes=["投毒者处于中毒/醉酒状态，今晚下毒无效"],
            )
        return DecisionEffect(
            remove_reminders=removals,
            add_reminders=[(choices[0], "poisoner", "中毒", False)],
        )

    def suggest_info(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> InfoSuggestion:
        return InfoSuggestion(text="今晚你没有获得信息。", reliable=True)


@register_role("spy")
class SpyHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return seat.alive

    def suggest_info(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> InfoSuggestion:
        snapshot = []
        for s in ctx.room.seats:
            real = ctx.real_role(s)
            role_name = real.name if real else "未分配"
            if s.role_id == "drunk" and s.apparent_role_id:
                fake = ctx.effective_role(s)
                if fake:
                    role_name = f"{role_name}(以为:{fake.name})"
            snapshot.append(
                {
                    "seat_num": s.seat_num,
                    "name": s.name,
                    "role_name": role_name,
                    "alive": s.alive,
                    "ghost_vote_used": s.ghost_vote_used,
                    "reminders": [r.label for r in s.reminders],
                }
            )
        return InfoSuggestion(
            text="【魔典快照】请长按下方魔典记录查看全员真实角色与标记。",
            reliable=not ctx.is_impaired(seat),
            false_text="间谍查看魔典受到干扰，无法获取可靠信息。",
            grimoire_snapshot=snapshot,
        )


@register_role("scarlet_woman")
class ScarletWomanHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return False


@register_role("baron")
class BaronHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return False
