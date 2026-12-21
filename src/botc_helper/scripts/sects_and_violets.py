"""Core role handlers for Sects & Violets (梦殒春宵)."""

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


@register_role("clockmaker")
class ClockmakerHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return ctx.is_first_night and seat.alive

    def suggest_info(self, ctx: NightContext, seat: Seat, choices: list[int]) -> InfoSuggestion:
        # Travellers count as seats for step distance, but do NOT count as Minions/Demons
        seats = ctx.room.seats
        n = len(seats)
        demons = [
            i
            for i, s in enumerate(seats)
            if not s.is_traveller and (r := ctx.real_role(s)) and r.team == "demon"
        ]
        minions = [
            i
            for i, s in enumerate(seats)
            if not s.is_traveller and (r := ctx.real_role(s)) and r.team == "minion"
        ]
        if not demons or not minions or n < 2:
            return InfoSuggestion(text="无法计算恶魔与爪牙间距。", reliable=not ctx.is_impaired(seat))
        best = min(min((m - d) % n, (d - m) % n) for d in demons for m in minions)
        false_num = best + 1 if best < n // 2 else max(1, best - 1)
        return InfoSuggestion(
            text=f"恶魔与距离他最近的爪牙之间相隔 {best} 步（邻座为 1）。",
            data={"distance": best},
            reliable=not ctx.is_impaired(seat),
            false_text=f"恶魔与距离他最近的爪牙之间相隔 {false_num} 步（邻座为 1）。",
        )


@register_role("dreamer")
class DreamerHandler(RoleHandler):
    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="筑梦师：请选择除你以外的一名玩家", count=1, allow_self=False, allow_dead=True, allow_traveller=False)

    def suggest_info(self, ctx: NightContext, seat: Seat, choices: list[int]) -> InfoSuggestion:
        if not choices:
            return InfoSuggestion(text="未选择目标。", reliable=not ctx.is_impaired(seat))
        target = ctx.seat_by_num(choices[0])
        if not target or not target.role_id:
            return InfoSuggestion(text="目标无角色。", reliable=not ctx.is_impaired(seat))
        real = ctx.real_role(target)
        good_pool = [r for r in ctx.script.roles if r.team in ("townsfolk", "outsider") and r.id != target.role_id]
        evil_pool = [r for r in ctx.script.roles if r.team in ("minion", "demon") and r.id != target.role_id]
        fake_good = ctx.rng.choice(good_pool) if good_pool else real
        fake_evil = ctx.rng.choice(evil_pool) if evil_pool else real
        if real and real.team in ("minion", "demon"):
            good_name = fake_good.name if fake_good else ""
            evil_name = real.name
        else:
            good_name = real.name if real else ""
            evil_name = fake_evil.name if fake_evil else ""
        return InfoSuggestion(
            text=f"{target.seat_num}号({target.name}) 可能是「{good_name}」（善）或「{evil_name}」（恶）。",
            reliable=not ctx.is_impaired(seat),
            false_text=f"{target.seat_num}号({target.name}) 可能是「{fake_good.name if fake_good else ''}」（善）或「{fake_evil.name if fake_evil else ''}」（恶）。",
        )


@register_role("snake_charmer")
class SnakeCharmerHandler(RoleHandler):
    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="舞蛇人：请选择一名存活玩家", count=1, allow_self=True, allow_dead=False)

    def apply_decision(self, ctx: NightContext, seat: Seat, choices: list[int]) -> DecisionEffect:
        if not choices or ctx.is_impaired(seat):
            return DecisionEffect()
        target = ctx.seat_by_num(choices[0])
        if target and (r := ctx.real_role(target)) and r.team == "demon":
            return DecisionEffect(
                notes=[
                    f"舞蛇人 {seat.seat_num}号 选中了恶魔 {target.seat_num}号！请手动交换两人角色与阵营，并给原恶魔贴「中毒」标记"
                ]
            )
        return DecisionEffect()


@register_role("mathematician")
class MathematicianHandler(RoleHandler):
    def suggest_info(self, ctx: NightContext, seat: Seat, choices: list[int]) -> InfoSuggestion:
        impaired_cnt = len([s for s in ctx.room.seats if ctx.is_impaired(s)])
        return InfoSuggestion(
            text=f"今晚/今天共有 {impaired_cnt} 名玩家的能力未正常生效（参考值，请说书人按实际调整）。",
            reliable=not ctx.is_impaired(seat),
            false_text=f"今晚/今天共有 {(impaired_cnt + 1) % 4} 名玩家的能力未正常生效。",
        )


@register_role("flowergirl")
class FlowergirlHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def suggest_info(self, ctx: NightContext, seat: Seat, choices: list[int]) -> InfoSuggestion:
        demon_seats = {
            s.seat_num
            for s in ctx.room.seats
            if (r := ctx.real_role(s)) and r.team == "demon"
        }
        voted = any(
            sn in demon_seats
            for h in ctx.room.day_nominations_history
            for sn in h.get("yes_seats", [])
        )
        yes_txt = "今天白天有恶魔投过赞成票（是）。"
        no_txt = "今天白天没有恶魔投过赞成票（否）。"
        return InfoSuggestion(
            text=yes_txt if voted else no_txt,
            data={"voted": voted},
            reliable=not ctx.is_impaired(seat),
            false_text=no_txt if voted else yes_txt,
        )


@register_role("town_crier")
class TownCrierHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def suggest_info(self, ctx: NightContext, seat: Seat, choices: list[int]) -> InfoSuggestion:
        minion_seats = {
            s.seat_num
            for s in ctx.room.seats
            if (r := ctx.real_role(s)) and r.team == "minion"
        }
        nominated = any(sn in minion_seats for sn in ctx.room.nominators_today)
        yes_txt = "今天白天有爪牙发起过提名（是）。"
        no_txt = "今天白天没有爪牙发起过提名（否）。"
        return InfoSuggestion(
            text=yes_txt if nominated else no_txt,
            data={"nominated": nominated},
            reliable=not ctx.is_impaired(seat),
            false_text=no_txt if nominated else yes_txt,
        )


@register_role("oracle")
class OracleHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def suggest_info(self, ctx: NightContext, seat: Seat, choices: list[int]) -> InfoSuggestion:
        dead_evil = [s for s in ctx.room.seats if not s.alive and ctx.seat_is_evil(s)]
        count = len(dead_evil)
        return InfoSuggestion(
            text=f"当前已死亡的玩家中，有 {count} 名邪恶玩家。",
            data={"count": count},
            reliable=not ctx.is_impaired(seat),
            false_text=f"当前已死亡的玩家中，有 {count + 1} 名邪恶玩家。",
        )


@register_role("seamstress")
class SeamstressHandler(RoleHandler):
    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="女裁缝：每局限一次，请选择除你以外的两名玩家查验是否同阵营", count=2, allow_self=False, allow_dead=True)

    def suggest_info(self, ctx: NightContext, seat: Seat, choices: list[int]) -> InfoSuggestion:
        if len(choices) < 2:
            return InfoSuggestion(text="未选满两名玩家。", reliable=not ctx.is_impaired(seat))
        a = ctx.seat_by_num(choices[0])
        b = ctx.seat_by_num(choices[1])
        if not a or not b:
            return InfoSuggestion(text="目标无效。", reliable=not ctx.is_impaired(seat))
        same = ctx.seat_is_evil(a) == ctx.seat_is_evil(b)
        same_txt = f"{a.seat_num}号 与 {b.seat_num}号 属于同一阵营（是）。"
        diff_txt = f"{a.seat_num}号 与 {b.seat_num}号 不属于同一阵营（否）。"
        return InfoSuggestion(
            text=same_txt if same else diff_txt,
            data={"same": same},
            reliable=not ctx.is_impaired(seat),
            false_text=diff_txt if same else same_txt,
        )


@register_role("witch")
class WitchHandler(RoleHandler):
    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="女巫：请选择一名玩家施加诅咒（明天发起提名则死）", count=1, allow_self=True, allow_dead=True)

    def apply_decision(self, ctx: NightContext, seat: Seat, choices: list[int]) -> DecisionEffect:
        if not choices or ctx.is_impaired(seat):
            return DecisionEffect()
        removals = [
            (s.seat_num, "被诅咒")
            for s in ctx.room.seats
            if any(r.role_id == "witch" and r.label == "被诅咒" for r in s.reminders)
        ]
        return DecisionEffect(
            remove_reminders=removals,
            add_reminders=[(choices[0], "witch", "被诅咒", False)],
        )


@register_role("cerenovus")
class CerenovusHandler(RoleHandler):
    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="洗脑师：请选择一名玩家令其陷入「疯狂」", count=1, allow_self=True, allow_dead=True)

    def apply_decision(self, ctx: NightContext, seat: Seat, choices: list[int]) -> DecisionEffect:
        if not choices or ctx.is_impaired(seat):
            return DecisionEffect()
        return DecisionEffect(
            add_reminders=[(choices[0], "cerenovus", "疯狂", False)],
            notes=[f"已为 {choices[0]}号 贴上「疯狂」标记，请发送私密提示告知必须疯狂证明的角色"],
        )


@register_role("pit_hag")
class PitHagHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="麻脸巫婆：请选择要变换角色的目标玩家", count=1, allow_self=True, allow_dead=True)


@register_role("fang_gu")
class FangGuHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="方古：请选择一名玩家击杀（首次选中外来者将转化）", count=1, allow_self=True, allow_dead=True)

    def apply_decision(self, ctx: NightContext, seat: Seat, choices: list[int]) -> DecisionEffect:
        if not choices or ctx.is_impaired(seat):
            return DecisionEffect()
        target = ctx.seat_by_num(choices[0])
        already_jumped = any(
            any(rem.role_id == "fang_gu" and rem.label == "已转化" for rem in s.reminders)
            for s in ctx.room.seats
        )
        if not already_jumped and target and (r := ctx.real_role(target)) and r.team == "outsider":
            return DecisionEffect(
                pending_deaths=[seat.seat_num],
                role_changes=[(target.seat_num, "fang_gu")],
                alignment_changes=[(target.seat_num, "evil")],
                add_reminders=[
                    (seat.seat_num, "fang_gu", "死亡", True),
                    (target.seat_num, "fang_gu", "已转化", False),
                ],
                private_messages=[
                    (target.seat_num, "你被方古转化，现在是邪恶阵营的新方古！")
                ],
                notes=[f"方古首次转化：外来者 {target.seat_num}号({target.name}) 已成为邪恶方古，原方古 {seat.seat_num}号 死亡"],
            )
        return DecisionEffect(
            pending_deaths=[choices[0]],
            add_reminders=[(choices[0], "fang_gu", "死亡", True)],
        )


@register_role("vigormortis")
class VigormortisHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="亡骨魔：请选择一名玩家击杀", count=1, allow_self=True, allow_dead=True)

    def apply_decision(self, ctx: NightContext, seat: Seat, choices: list[int]) -> DecisionEffect:
        if not choices or ctx.is_impaired(seat):
            return DecisionEffect()
        target = ctx.seat_by_num(choices[0])
        extra_notes = []
        if target and (r := ctx.real_role(target)) and r.team == "minion":
            extra_notes.append(f"亡骨魔杀死了爪牙 {target.seat_num}号：该爪牙保留能力，请手动给其邻近一名镇民贴「中毒」标记")
        return DecisionEffect(
            pending_deaths=[choices[0]],
            add_reminders=[(choices[0], "vigormortis", "死亡", True)],
            notes=extra_notes,
        )


@register_role("no_dashii")
class NoDashiiHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="诺-达鲊：请选择一名玩家击杀", count=1, allow_self=True, allow_dead=True)

    def apply_decision(self, ctx: NightContext, seat: Seat, choices: list[int]) -> DecisionEffect:
        if not choices or ctx.is_impaired(seat):
            return DecisionEffect()
        return DecisionEffect(
            pending_deaths=[choices[0]],
            add_reminders=[(choices[0], "no_dashii", "死亡", True)],
            notes=["提醒：与诺-达鲊邻近的两名镇民持续处于中毒状态"],
        )


@register_role("vortox")
class VortoxHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="涡流：请选择一名玩家击杀", count=1, allow_self=True, allow_dead=True)

    def apply_decision(self, ctx: NightContext, seat: Seat, choices: list[int]) -> DecisionEffect:
        if not choices or ctx.is_impaired(seat):
            return DecisionEffect()
        return DecisionEffect(
            pending_deaths=[choices[0]],
            add_reminders=[(choices[0], "vortox", "死亡", True)],
            notes=["涡流在场：所有镇民获得的信息必须为错误，且白天无人被处决则邪恶获胜"],
        )
