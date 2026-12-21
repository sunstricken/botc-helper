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


@register_role("imp")
class ImpHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(
            step_id="",
            text="小恶魔：请选择一名玩家击杀（若选自己则自杀传位）",
            count=1,
            allow_self=True,
            allow_dead=True,
        )

    def apply_decision(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> DecisionEffect:
        if not choices:
            return DecisionEffect()

        if ctx.is_impaired(seat):
            return DecisionEffect(
                notes=[f"小恶魔 {seat.seat_num}号({seat.name}) 处于中毒/醉酒状态，今晚击杀无效"]
            )

        target = ctx.seat_by_num(choices[0])
        if not target:
            return DecisionEffect()

        # Starpass (self-kill)
        if target.seat_num == seat.seat_num:
            living_minions = [
                s
                for s in ctx.room.seats
                if s.alive
                and s.seat_num != seat.seat_num
                and (r := ctx.real_role(s))
                and r.team == "minion"
            ]
            # Prefer Scarlet Woman
            sw = next((s for s in living_minions if s.role_id == "scarlet_woman"), None)
            successor = sw or (living_minions[0] if living_minions else None)

            if successor:
                return DecisionEffect(
                    pending_deaths=[seat.seat_num],
                    add_reminders=[(seat.seat_num, "imp", "死亡", True)],
                    role_changes=[(successor.seat_num, "imp")],
                    private_messages=[
                        (successor.seat_num, "原小恶魔自杀，你成为了新的小恶魔！")
                    ],
                    notes=[
                        f"小恶魔 {seat.seat_num}号自杀传位给 {successor.seat_num}号({successor.name})"
                    ],
                )
            return DecisionEffect(
                pending_deaths=[seat.seat_num],
                add_reminders=[(seat.seat_num, "imp", "死亡", True)],
                notes=[f"小恶魔 {seat.seat_num}号自杀，但场上已无存活爪牙可传位"],
            )

        # Check Monk protection
        monk_rems = [
            r for r in target.reminders if r.role_id == "monk" and r.label == "被保护"
        ]
        for mrem in monk_rems:
            monk_seat = (
                ctx.seat_by_num(mrem.source_seat)
                if mrem.source_seat is not None
                else None
            )
            if monk_seat is None or not ctx.is_impaired(monk_seat):
                return DecisionEffect(
                    notes=[f"{target.seat_num}号({target.name}) 受僧侣保护，今晚未死亡"]
                )

        # Check Soldier immunity
        if target.role_id == "soldier" and not ctx.is_impaired(target):
            return DecisionEffect(
                notes=[f"{target.seat_num}号({target.name}) 是士兵，免疫恶魔击杀"]
            )

        # Check Mayor bounce
        if target.role_id == "mayor" and not ctx.is_impaired(target):
            if len(choices) >= 2:
                bounce_sn = choices[1]
                bounce_seat = ctx.seat_by_num(bounce_sn)
                if bounce_seat and bounce_seat.seat_num != target.seat_num:
                    return DecisionEffect(
                        pending_deaths=[bounce_seat.seat_num],
                        add_reminders=[(bounce_seat.seat_num, "imp", "死亡", True)],
                        notes=[
                            f"镇长 {target.seat_num}号({target.name}) 触发替死，死亡已转移给 {bounce_seat.seat_num}号({bounce_seat.name})"
                        ],
                    )
            return DecisionEffect(
                pending_deaths=[target.seat_num],
                add_reminders=[(target.seat_num, "imp", "死亡", True)],
                notes=[
                    f"镇长 {target.seat_num}号({target.name}) 成为恶魔目标：说书人可将死亡转移给其他玩家（请在确认时选择替死目标或在黎明名单修改）"
                ],
            )

        return DecisionEffect(
            pending_deaths=[target.seat_num],
            add_reminders=[(target.seat_num, "imp", "死亡", True)],
        )

    def suggest_info(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> InfoSuggestion:
        return InfoSuggestion(text="今晚你没有获得信息。", reliable=True)
