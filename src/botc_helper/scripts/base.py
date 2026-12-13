from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from botc_helper.models.script import RoleDef, ScriptDefinition

if TYPE_CHECKING:
    from botc_helper.models.room import ChoosePrompt, Seat


@dataclass
class InfoSuggestion:
    """Suggested night information computed by a role handler."""

    text: str
    data: dict[str, Any] = field(default_factory=dict)
    reliable: bool = True
    notes: list[str] = field(default_factory=list)
    false_text: str | None = None
    can_misregister: bool = False
    alt_text: str | None = None
    alt_label: str | None = None
    grimoire_snapshot: list[dict[str, Any]] | None = None


@dataclass
class DecisionEffect:
    """State changes produced when the storyteller confirms a night choice."""

    add_reminders: list[tuple[int, str, str, bool]] = field(default_factory=list)
    # tuple: (target_seat_num, role_id, label, single_round)
    remove_reminders: list[tuple[int, str]] = field(default_factory=list)
    # tuple: (target_seat_num, label)
    pending_deaths: list[int] = field(default_factory=list)
    role_changes: list[tuple[int, str]] = field(default_factory=list)
    # tuple: (target_seat_num, new_role_id)
    notes: list[str] = field(default_factory=list)
    private_messages: list[tuple[int, str]] = field(default_factory=list)


class RoleHandler:
    """Base class for role-specific night hooks."""

    role_id: str = ""

    def should_wake(self, ctx: Any, seat: Seat) -> bool:
        """Return whether this seat should wake in the current night."""
        role = ctx.effective_role(seat)
        if not role:
            return False
        if not seat.alive:
            return False
        return role.first_night if ctx.is_first_night else role.other_night

    def build_player_prompt(self, ctx: Any, seat: Seat) -> ChoosePrompt | None:
        """Return a ChoosePrompt if the player must pick target(s), else None."""
        return None

    def suggest_info(
        self, ctx: Any, seat: Seat, choices: list[int]
    ) -> InfoSuggestion:
        """Compute suggested storyteller information for this step."""
        role = ctx.effective_role(seat)
        name = role.name if role else self.role_id
        return InfoSuggestion(
            text=f"请填写发送给 {seat.seat_num}号({name}) 的夜晚信息。",
            reliable=not ctx.is_impaired(seat),
        )

    def apply_decision(
        self, ctx: Any, seat: Seat, choices: list[int]
    ) -> DecisionEffect:
        """Return state effects when the storyteller confirms the player's choice."""
        return DecisionEffect()


class GenericRoleHandler(RoleHandler):
    """Fallback handler for roles without a specialized implementation."""

    def __init__(self, role_id: str) -> None:
        self.role_id = role_id


_ROLE_REGISTRY: dict[str, type[RoleHandler]] = {}


def register_role(role_id: str) -> Callable[[type[RoleHandler]], type[RoleHandler]]:
    """Decorator to register a RoleHandler subclass for a given role_id."""

    def decorator(cls: type[RoleHandler]) -> type[RoleHandler]:
        cls.role_id = role_id
        _ROLE_REGISTRY[role_id] = cls
        return cls

    return decorator


def get_handler(role_def: RoleDef | str) -> RoleHandler:
    """Return a specialized handler or fallback to GenericRoleHandler."""
    role_id = role_def.id if isinstance(role_def, RoleDef) else role_def
    cls = _ROLE_REGISTRY.get(role_id)
    if cls is not None:
        return cls()
    return GenericRoleHandler(role_id)


def _normalize_id(raw_id: str) -> str:
    return re.sub(r"[^a-z0-9_]", "_", raw_id.strip().lower()).strip("_")


def parse_script_payload(
    raw: Any,
    fallback_id: str,
    role_library: dict[str, RoleDef] | None = None,
) -> ScriptDefinition:
    """Parse either native ScriptDefinition JSON or official script tool list JSON."""
    if isinstance(raw, dict):
        return ScriptDefinition.model_validate(raw)

    if isinstance(raw, list):
        lib = role_library or {}
        meta_name = fallback_id
        meta_id = fallback_id
        roles: list[RoleDef] = []
        first_order: list[str] = []
        other_order: list[str] = []

        for item in raw:
            if isinstance(item, dict) and item.get("id") == "_meta":
                meta_name = str(item.get("name") or fallback_id)
                if item.get("author") and not item.get("id_override"):
                    pass
                continue

            if isinstance(item, str):
                rid = _normalize_id(item)
                role_def = lib.get(rid)
                if role_def is None:
                    raise ValueError(f"未知角色 ID: {item}")
                roles.append(role_def)
            elif isinstance(item, dict):
                if "name" in item and "team" in item and "ability" in item:
                    role_def = RoleDef.model_validate(item)
                    roles.append(role_def)
                elif "id" in item:
                    rid = _normalize_id(str(item["id"]))
                    role_def = lib.get(rid)
                    if role_def is None:
                        raise ValueError(f"未知角色 ID: {item['id']}")
                    roles.append(role_def)
                else:
                    raise ValueError(f"无法识别的剧本条目: {item}")
            else:
                raise ValueError(f"无法识别的剧本条目类型: {type(item).__name__}")

        if not roles:
            raise ValueError("剧本中不包含任何有效角色")

        first_order = [r.id for r in roles if r.first_night]
        other_order = [r.id for r in roles if r.other_night]
        return ScriptDefinition(
            id=meta_id,
            name=meta_name,
            roles=roles,
            first_night_order=first_order,
            other_night_order=other_order,
        )

    raise ValueError("剧本 JSON 必须是对象或官方列表格式")


def load_all_scripts(
    scripts_dir: Path, custom_scripts_dir: Path | None = None
) -> dict[str, ScriptDefinition]:
    """Load built-in and custom scripts from disk."""
    scripts: dict[str, ScriptDefinition] = {}
    role_library: dict[str, RoleDef] = {}

    if scripts_dir.exists():
        for path in sorted(scripts_dir.glob("*.json")):
            raw = json.loads(path.read_text(encoding="utf-8"))
            script = parse_script_payload(raw, fallback_id=path.stem)
            scripts[script.id] = script
            for role in script.roles:
                role_library[role.id] = role

    if custom_scripts_dir and custom_scripts_dir.exists():
        for path in sorted(custom_scripts_dir.glob("*.json")):
            raw = json.loads(path.read_text(encoding="utf-8"))
            script = parse_script_payload(
                raw, fallback_id=path.stem, role_library=role_library
            )
            scripts[script.id] = script
            for role in script.roles:
                role_library[role.id] = role

    return scripts


def load_script(
    script_id: str,
    scripts_dir: Path,
    custom_scripts_dir: Path | None = None,
) -> ScriptDefinition:
    """Load a single script by id."""
    scripts = load_all_scripts(scripts_dir, custom_scripts_dir)
    if script_id not in scripts:
        raise KeyError(f"未找到剧本: {script_id}")
    return scripts[script_id]
