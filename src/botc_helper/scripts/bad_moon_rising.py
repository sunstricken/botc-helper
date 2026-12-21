"""Core role handlers for Bad Moon Rising (黯月初升)."""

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


@register_role("grandmother")
class GrandmotherHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return ctx.is_first_night and seat.alive

    def suggest_info(self, ctx: NightContext, seat: Seat, choices: list[int]) -> InfoSuggestion:
        good_others = [
            s
            for s in ctx.room.seats
            if s.seat_num != seat.seat_num and not s.is_traveller and not ctx.seat_is_evil(s)
        ]
        if good_others:
            chosen = ctx.rng.choice(good_others)
            r = ctx.real_role(chosen)
            return InfoSuggestion(
                text=f"你的孙子是 {chosen.seat_num}号({chosen.name})，角色为「{r.name if r else ''}」。",
                reliable=not ctx.is_impaired(seat),
            )
        return InfoSuggestion(text="请指定一名善良玩家作为孙子并告知其角色。", reliable=not ctx.is_impaired(seat))


@register_role("sailor")
class SailorHandler(RoleHandler):
    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="水手：请选择一名存活玩家（你或他之一醉酒）", count=1, allow_self=True, allow_dead=False)

    def suggest_info(self, ctx: NightContext, seat: Seat, choices: list[int]) -> InfoSuggestion:
        target = choices[0] if choices else "无"
        return InfoSuggestion(
            text="今晚你没有获得信息。",
            reliable=True,
            notes=[f"水手选择了 {target}号：请决定为水手或目标放置「醉酒」标记"],
        )


@register_role("chambermaid")
class ChambermaidHandler(RoleHandler):
    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="侍女：请选择除你以外的两名存活玩家", count=2, allow_self=False, allow_dead=False)

    def suggest_info(self, ctx: NightContext, seat: Seat, choices: list[int]) -> InfoSuggestion:
        woke = 0
        for sn in choices:
            s = ctx.seat_by_num(sn)
            if not s:
                continue
            r = ctx.effective_role(s)
            if r and (r.first_night if ctx.is_first_night else r.other_night):
                woke += 1
        false_num = (woke + 1) % 3
        return InfoSuggestion(
            text=f"你查验的两名玩家中，有 {woke} 人在今晚因自身能力被唤醒。",
            reliable=not ctx.is_impaired(seat),
            false_text=f"你查验的两名玩家中，有 {false_num} 人在今晚因自身能力被唤醒。",
        )


@register_role("exorcist")
class ExorcistHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="驱魔人：请选择一名玩家（与昨晚不同）", count=1, allow_self=True, allow_dead=True)

    def apply_decision(self, ctx: NightContext, seat: Seat, choices: list[int]) -> DecisionEffect:
        if not choices or ctx.is_impaired(seat):
            return DecisionEffect()
        target = ctx.seat_by_num(choices[0])
        if target and (r := ctx.real_role(target)) and r.team == "demon":
            return DecisionEffect(
                notes=[f"驱魔人选中了恶魔 {target.seat_num}号({target.name})：恶魔今晚不能行动，请告知恶魔驱魔人是 {seat.seat_num}号"]
            )
        return DecisionEffect()


@register_role("innkeeper")
class InnkeeperHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="旅店老板：请选择两名玩家保护（其中一人会醉酒）", count=2, allow_self=True, allow_dead=True)

    def apply_decision(self, ctx: NightContext, seat: Seat, choices: list[int]) -> DecisionEffect:
        if not choices or ctx.is_impaired(seat):
            return DecisionEffect()
        rems = [(sn, "innkeeper", "被保护", True) for sn in choices[:2]]
        return DecisionEffect(
            add_reminders=rems,
            notes=[f"旅店老板保护了 {choices[:2]}号，请为其中一人手动添加「醉酒」标记"],
        )


@register_role("gambler")
class GamblerHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="赌徒：请选择一名玩家（私下告诉说书人你猜测的角色）", count=1, allow_self=True, allow_dead=True)


@register_role("courtier")
class CourtierHandler(RoleHandler):
    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="侍臣：请选择任意一名玩家提示（或私下告诉说书人要醉酒的角色）", count=1, allow_self=True, allow_dead=True)


@register_role("professor")
class ProfessorHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="教授：每局限一次，可选择一名死亡玩家（若为镇民则复活）", count=1, allow_self=False, allow_dead=True)


@register_role("godfather")
class GodfatherHandler(RoleHandler):
    def suggest_info(self, ctx: NightContext, seat: Seat, choices: list[int]) -> InfoSuggestion:
        if ctx.is_first_night:
            outsiders = [
                r.name
                for s in ctx.room.seats
                if (r := ctx.real_role(s)) and r.team == "outsider"
            ]
            txt = f"本局在场的外来者有：{'、'.join(outsiders)}。" if outsiders else "本局没有外来者在场。"
            return InfoSuggestion(text=txt, reliable=not ctx.is_impaired(seat))
        return InfoSuggestion(text="若今天有外来者死亡，请选择一名玩家击杀。", reliable=not ctx.is_impaired(seat))


@register_role("devils_advocate")
class DevilsAdvocateHandler(RoleHandler):
    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="魔鬼代言人：请选择一名存活玩家（明天处决不死）", count=1, allow_self=True, allow_dead=False)

    def apply_decision(self, ctx: NightContext, seat: Seat, choices: list[int]) -> DecisionEffect:
        if not choices or ctx.is_impaired(seat):
            return DecisionEffect()
        return DecisionEffect(add_reminders=[(choices[0], "devils_advocate", "免死", False)])


@register_role("assassin")
class AssassinHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="刺客：每局限一次，可选择一名玩家无视保护击杀", count=1, allow_self=True, allow_dead=True)


@register_role("zombuul")
class ZombuulHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="僵怖：若今日无人死亡，请选择一名玩家击杀", count=1, allow_self=True, allow_dead=True)

    def apply_decision(self, ctx: NightContext, seat: Seat, choices: list[int]) -> DecisionEffect:
        if not choices or ctx.is_impaired(seat):
            return DecisionEffect()
        return DecisionEffect(
            pending_deaths=[choices[0]],
            add_reminders=[(choices[0], "zombuul", "死亡", True)],
        )


@register_role("pukka")
class PukkaHandler(RoleHandler):
    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="普卡：请选择一名玩家中毒（昨晚中毒者将会死亡）", count=1, allow_self=True, allow_dead=True)

    def apply_decision(self, ctx: NightContext, seat: Seat, choices: list[int]) -> DecisionEffect:
        if not choices or ctx.is_impaired(seat):
            return DecisionEffect()
        prev_poisoned = [
            s.seat_num
            for s in ctx.room.seats
            if any(r.role_id == "pukka" and r.label == "中毒" for r in s.reminders)
        ]
        return DecisionEffect(
            pending_deaths=prev_poisoned,
            remove_reminders=[(sn, "中毒") for sn in prev_poisoned],
            add_reminders=[(choices[0], "pukka", "中毒", False)],
        )


@register_role("shabaloth")
class ShabalothHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="沙巴洛斯：请选择两名玩家击杀", count=2, allow_self=True, allow_dead=True)

    def apply_decision(self, ctx: NightContext, seat: Seat, choices: list[int]) -> DecisionEffect:
        if not choices or ctx.is_impaired(seat):
            return DecisionEffect()
        return DecisionEffect(
            pending_deaths=list(choices[:2]),
            add_reminders=[(sn, "shabaloth", "死亡", True) for sn in choices[:2]],
        )


@register_role("po")
class PoHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(step_id="", text="珀：请选择攻击目标（蓄力或三杀请说书人协助调整）", count=1, allow_self=True, allow_dead=True)

    def apply_decision(self, ctx: NightContext, seat: Seat, choices: list[int]) -> DecisionEffect:
        if not choices or ctx.is_impaired(seat):
            return DecisionEffect()
        return DecisionEffect(
            pending_deaths=list(choices),
            add_reminders=[(sn, "po", "死亡", True) for sn in choices],
        )
