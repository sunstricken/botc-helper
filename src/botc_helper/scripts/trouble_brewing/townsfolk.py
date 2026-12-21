from __future__ import annotations

from typing import TYPE_CHECKING

from botc_helper.models.room import ChoosePrompt, Seat
from botc_helper.models.script import RoleDef
from botc_helper.scripts.base import InfoSuggestion, RoleHandler, register_role

if TYPE_CHECKING:
    from botc_helper.engine.rules import NightContext


def _pick_wrong_role(ctx: NightContext, exclude_ids: set[str], team: str | None = None) -> RoleDef:
    pool = ctx.script.roles_by_team(team) if team else ctx.script.roles  # type: ignore[arg-type]
    candidates = [r for r in pool if r.id not in exclude_ids]
    if not candidates:
        candidates = [r for r in ctx.script.roles if r.id not in exclude_ids] or ctx.script.roles
    return ctx.rng.choice(candidates)


def _pair_info_suggestion(
    ctx: NightContext,
    seat: Seat,
    target_team: str,
    empty_text: str | None = None,
) -> InfoSuggestion:
    others = [s for s in ctx.room.seats if s.seat_num != seat.seat_num]
    true_matches: list[Seat] = []
    misreg_matches: list[Seat] = []

    for s in others:
        matched, can_misreg = ctx.registers_as(s, target_team)
        if matched:
            true_matches.append(s)
        elif can_misreg:
            misreg_matches.append(s)

    reliable = not ctx.is_impaired(seat)
    notes: list[str] = []

    def _format_pair(target: Seat, role_label: str, decoy: Seat) -> str:
        pair = [target, decoy]
        ctx.rng.shuffle(pair)
        return (
            f"{pair[0].seat_num}号({pair[0].name}) 和 {pair[1].seat_num}号({pair[1].name}) "
            f"中有一人是「{role_label}」。"
        )

    # Build true suggestion
    if true_matches and len(others) >= 2:
        chosen = ctx.rng.choice(true_matches)
        role_def = ctx.real_role(chosen)
        decoy = ctx.rng.choice([s for s in others if s.seat_num != chosen.seat_num])
        true_text = _format_pair(chosen, role_def.name if role_def else "", decoy)
    elif empty_text:
        true_text = empty_text
    else:
        true_text = "场上没有对应角色。"

    # Build false suggestion
    if len(others) >= 2:
        wrong_pair = ctx.rng.sample(others, 2)
        exclude = {
            r_id
            for s in wrong_pair
            if (r_id := s.role_id) is not None
        }
        wrong_role = _pick_wrong_role(ctx, exclude, team=target_team)
        false_text = _format_pair(wrong_pair[0], wrong_role.name, wrong_pair[1])
        if target_team == "outsider" and true_matches and empty_text and ctx.rng.random() < 0.4:
            # Librarian false text can claim 0 outsiders
            false_text = empty_text
    else:
        false_text = empty_text or "无法给出有效配对。"

    # Misregistration alternative (Recluse/Spy)
    alt_text: str | None = None
    alt_label: str | None = None
    can_misregister = False
    if misreg_matches and len(others) >= 2:
        can_misregister = True
        mis_seat = ctx.rng.choice(misreg_matches)
        mis_role = ctx.real_role(mis_seat)
        decoy = ctx.rng.choice([s for s in others if s.seat_num != mis_seat.seat_num])
        fake_role = _pick_wrong_role(ctx, {mis_seat.role_id or ""}, team=target_team)
        alt_text = _format_pair(mis_seat, fake_role.name, decoy)
        alt_label = f"按{mis_role.name if mis_role else '误登记'}伪装生成"
        notes.append(f"{mis_seat.seat_num}号({mis_role.name if mis_role else ''}) 可能被误登记")

    return InfoSuggestion(
        text=true_text,
        reliable=reliable,
        notes=notes,
        false_text=false_text,
        can_misregister=can_misregister,
        alt_text=alt_text,
        alt_label=alt_label,
    )


@register_role("washerwoman")
class WasherwomanHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return ctx.is_first_night and seat.alive

    def suggest_info(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> InfoSuggestion:
        return _pair_info_suggestion(ctx, seat, "townsfolk")


@register_role("librarian")
class LibrarianHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return ctx.is_first_night and seat.alive

    def suggest_info(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> InfoSuggestion:
        return _pair_info_suggestion(
            ctx, seat, "outsider", empty_text="场上没有外来者在场（0 外来者）。"
        )


@register_role("investigator")
class InvestigatorHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return ctx.is_first_night and seat.alive

    def suggest_info(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> InfoSuggestion:
        return _pair_info_suggestion(ctx, seat, "minion")


@register_role("chef")
class ChefHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return ctx.is_first_night and seat.alive

    def suggest_info(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> InfoSuggestion:
        seats = ctx.room.seats
        n = len(seats)

        def _count_pairs(misreg_flip: bool = False) -> tuple[int, list[str]]:
            if n <= 1:
                return 0, []
            flags: list[bool] = []
            notes_local: list[str] = []
            for s in seats:
                is_evil, can_misreg = ctx.registers_as(s, "evil")
                if can_misreg:
                    notes_local.append(f"{s.seat_num}号({ctx.real_role(s).name}) 可能误登记")  # type: ignore[union-attr]
                    if misreg_flip:
                        is_evil = not is_evil
                elif s.role_id == "spy" and not ctx.is_impaired(s):
                    # Spy can register as good
                    notes_local.append(f"{s.seat_num}号(间谍) 可能被当作善良")
                    if misreg_flip:
                        is_evil = False
                flags.append(is_evil)
            pairs = 0
            for i in range(n):
                if flags[i] and flags[(i + 1) % n]:
                    pairs += 1
            return pairs, list(dict.fromkeys(notes_local))

        count, notes = _count_pairs(misreg_flip=False)
        alt_count, _ = _count_pairs(misreg_flip=True)
        false_num = 1 if count == 0 else count - 1
        return InfoSuggestion(
            text=f"场上邻座的邪恶玩家共有 {count} 对。",
            data={"count": count},
            reliable=not ctx.is_impaired(seat),
            notes=notes,
            false_text=f"场上邻座的邪恶玩家共有 {false_num} 对。",
            can_misregister=bool(notes),
            alt_text=f"场上邻座的邪恶玩家共有 {alt_count} 对。" if notes else None,
            alt_label="按陌客/间谍误登记计算" if notes else None,
        )


@register_role("empath")
class EmpathHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return seat.alive

    def suggest_info(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> InfoSuggestion:
        left, right = ctx.alive_neighbors(seat)
        neighbors = [x for x in (left, right) if x is not None]

        def _eval(misreg_flip: bool) -> tuple[int, list[str]]:
            cnt = 0
            notes_local: list[str] = []
            for nb in neighbors:
                is_evil, can_misreg = ctx.registers_as(nb, "evil")
                if can_misreg:
                    notes_local.append(f"{nb.seat_num}号(陌客) 可能被当作邪恶")
                    if misreg_flip:
                        is_evil = True
                elif nb.role_id == "spy" and not ctx.is_impaired(nb):
                    notes_local.append(f"{nb.seat_num}号(间谍) 可能被当作善良")
                    if misreg_flip:
                        is_evil = False
                if is_evil:
                    cnt += 1
            return cnt, list(dict.fromkeys(notes_local))

        count, notes = _eval(False)
        alt_count, _ = _eval(True)
        false_num = (count + 1) % 3
        return InfoSuggestion(
            text=f"与你邻近的存活玩家中，有 {count} 名邪恶玩家。",
            data={"count": count},
            reliable=not ctx.is_impaired(seat),
            notes=notes,
            false_text=f"与你邻近的存活玩家中，有 {false_num} 名邪恶玩家。",
            can_misregister=bool(notes),
            alt_text=f"与你邻近的存活玩家中，有 {alt_count} 名邪恶玩家。" if notes else None,
            alt_label="按邻座误登记计算" if notes else None,
        )


@register_role("fortune_teller")
class FortuneTellerHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(
            step_id="",
            text="占卜师：请选择两名玩家查验其中是否有恶魔",
            count=2,
            allow_self=True,
            allow_dead=True,
        )

    def suggest_info(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> InfoSuggestion:
        has_demon = False
        misreg_notes: list[str] = []
        for sn in choices:
            target = ctx.seat_by_num(sn)
            if not target:
                continue
            is_demon, can_misreg = ctx.registers_as(target, "demon")
            is_rh = (
                ctx.room.red_herring_seat == target.seat_num
                or ctx.has_reminder(target, "干扰项")
                or ctx.has_reminder(target, "红鲱鱼")
            )
            if is_demon or is_rh:
                has_demon = True
            if can_misreg:
                misreg_notes.append(f"{target.seat_num}号(陌客) 可能被当作恶魔")

        yes_txt = "你查验的两名玩家中，有恶魔（是）。"
        no_txt = "你查验的两名玩家中，没有恶魔（否）。"
        text = yes_txt if has_demon else no_txt
        false_text = no_txt if has_demon else yes_txt
        alt_text = yes_txt if misreg_notes and not has_demon else None

        return InfoSuggestion(
            text=text,
            data={"result": has_demon},
            reliable=not ctx.is_impaired(seat),
            notes=misreg_notes,
            false_text=false_text,
            can_misregister=bool(misreg_notes),
            alt_text=alt_text,
            alt_label="按陌客误登记为恶魔" if alt_text else None,
        )


@register_role("undertaker")
class UndertakerHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return (
            not ctx.is_first_night
            and seat.alive
            and ctx.room.executed_today_seat is not None
        )

    def suggest_info(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> InfoSuggestion:
        exec_sn = ctx.room.executed_today_seat
        exec_seat = ctx.seat_by_num(exec_sn) if exec_sn is not None else None
        if not exec_seat or not exec_seat.role_id:
            return InfoSuggestion(text="今天没有玩家被处决。")

        role = ctx.real_role(exec_seat)
        role_name = role.name if role else exec_seat.role_id
        wrong_role = _pick_wrong_role(ctx, {exec_seat.role_id})
        notes: list[str] = []
        alt_text: str | None = None
        if exec_seat.role_id in ("recluse", "spy") and not ctx.is_impaired(exec_seat):
            notes.append(f"{exec_seat.seat_num}号({role_name}) 可能被误登记为其他角色")
            alt_role = _pick_wrong_role(
                ctx,
                {exec_seat.role_id},
                team="minion" if exec_seat.role_id == "recluse" else "townsfolk",
            )
            alt_text = f"今天被处决的 {exec_seat.seat_num}号({exec_seat.name}) 是「{alt_role.name}」。"

        return InfoSuggestion(
            text=f"今天被处决的 {exec_seat.seat_num}号({exec_seat.name}) 是「{role_name}」。",
            reliable=not ctx.is_impaired(seat),
            notes=notes,
            false_text=f"今天被处决的 {exec_seat.seat_num}号({exec_seat.name}) 是「{wrong_role.name}」。",
            can_misregister=bool(notes),
            alt_text=alt_text,
            alt_label="按误登记角色生成" if alt_text else None,
        )


@register_role("monk")
class MonkHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return not ctx.is_first_night and seat.alive

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(
            step_id="",
            text="僧侣：请选择除你以外的一名玩家，今晚恶魔能力对他无效",
            count=1,
            allow_self=False,
            allow_dead=True,
        )

    def apply_decision(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ):
        from botc_helper.scripts.base import DecisionEffect

        if not choices:
            return DecisionEffect()
        if ctx.is_impaired(seat):
            return DecisionEffect(
                notes=[f"僧侣 {seat.seat_num}号({seat.name}) 处于醉酒/中毒状态，今晚保护无效"]
            )
        target_sn = choices[0]
        return DecisionEffect(
            add_reminders=[(target_sn, "monk", "被保护", True)],
        )

    def suggest_info(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> InfoSuggestion:
        return InfoSuggestion(text="今晚你没有获得信息。", reliable=True)


@register_role("ravenkeeper")
class RavenkeeperHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        # Killed tonight (still alive=True until announce_dawn)
        return (
            not ctx.is_first_night
            and seat.seat_num in ctx.room.night_killed_seats
        )

    def build_player_prompt(self, ctx: NightContext, seat: Seat) -> ChoosePrompt:
        return ChoosePrompt(
            step_id="",
            text="守鸦人：你在夜晚死亡，请选择一名玩家得知其角色",
            count=1,
            allow_self=True,
            allow_dead=True,
        )

    def suggest_info(
        self, ctx: NightContext, seat: Seat, choices: list[int]
    ) -> InfoSuggestion:
        if not choices:
            return InfoSuggestion(text="未选择目标。", reliable=not ctx.is_impaired(seat))
        target = ctx.seat_by_num(choices[0])
        if not target or not target.role_id:
            return InfoSuggestion(text="目标无角色。", reliable=not ctx.is_impaired(seat))
        role = ctx.real_role(target)
        role_name = role.name if role else target.role_id
        wrong_role = _pick_wrong_role(ctx, {target.role_id})
        notes: list[str] = []
        alt_text: str | None = None
        if target.role_id in ("recluse", "spy") and not ctx.is_impaired(target):
            notes.append(f"{target.seat_num}号({role_name}) 可能被误登记为其他角色")
            alt_role = _pick_wrong_role(
                ctx,
                {target.role_id},
                team="demon" if target.role_id == "recluse" else "townsfolk",
            )
            alt_text = f"{target.seat_num}号({target.name}) 的角色是「{alt_role.name}」。"

        return InfoSuggestion(
            text=f"{target.seat_num}号({target.name}) 的角色是「{role_name}」。",
            reliable=not ctx.is_impaired(seat),
            notes=notes,
            false_text=f"{target.seat_num}号({target.name}) 的角色是「{wrong_role.name}」。",
            can_misregister=bool(notes),
            alt_text=alt_text,
            alt_label="按误登记角色生成" if alt_text else None,
        )


@register_role("virgin")
class VirginHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return False


@register_role("slayer")
class SlayerHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return False


@register_role("soldier")
class SoldierHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return False


@register_role("mayor")
class MayorHandler(RoleHandler):
    def should_wake(self, ctx: NightContext, seat: Seat) -> bool:
        return False
