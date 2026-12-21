from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from botc_helper.models.script import JinxDef, RoleDef, ScriptDefinition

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
    alignment_changes: list[tuple[int, str]] = field(default_factory=list)
    # tuple: (target_seat_num, "good" | "evil")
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


def load_catalog_roles(catalog_dir: Path | None) -> dict[str, RoleDef]:
    """Load official Chinese role metadata dictionary."""
    roles: dict[str, RoleDef] = {}
    if not catalog_dir:
        return roles
    path = catalog_dir / "roles_zh.json"
    if not path.exists():
        return roles
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            cleaned = {k: v for k, v in item.items() if k in RoleDef.model_fields}
            role = RoleDef.model_validate(cleaned)
            roles[role.id] = role
    return roles


def load_catalog_jinxes(catalog_dir: Path | None) -> list[JinxDef]:
    """Load official jinx definitions."""
    jinxes: list[JinxDef] = []
    if not catalog_dir:
        return jinxes
    path = catalog_dir / "jinxes_zh.json"
    if not path.exists():
        return jinxes
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and item.get("role1") and item.get("role2"):
                jinxes.append(JinxDef.model_validate(item))
    return jinxes


def detect_jinxes(
    roles: list[RoleDef],
    jinx_catalog: list[JinxDef],
    role_names: dict[str, str] | None = None,
) -> list[JinxDef]:
    """Detect all jinxes triggered by the given script's role set."""
    if not jinx_catalog:
        return []
    in_script = {r.id for r in roles}
    names = role_names or {}
    for r in roles:
        names[r.id] = r.name
    matched: list[JinxDef] = []
    for j in jinx_catalog:
        if j.role1 in in_script and j.role2 in in_script:
            matched.append(
                JinxDef(
                    role1=j.role1,
                    role2=j.role2,
                    reason=j.reason,
                    role1_name=names.get(j.role1, j.role1),
                    role2_name=names.get(j.role2, j.role2),
                )
            )
    return matched


def parse_script_payload(
    raw: Any,
    fallback_id: str,
    role_library: dict[str, RoleDef] | None = None,
    jinx_catalog: list[JinxDef] | None = None,
) -> ScriptDefinition:
    """Parse either native ScriptDefinition JSON or official script tool list JSON."""
    if isinstance(raw, dict):
        script = ScriptDefinition.model_validate(raw)
        if jinx_catalog and not script.jinxes:
            script.jinxes = detect_jinxes(script.roles, jinx_catalog)
        return script

    if isinstance(raw, list):
        lib = role_library or {}
        meta_name = fallback_id
        meta_id = fallback_id
        roles: list[RoleDef] = []

        for item in raw:
            if isinstance(item, dict) and item.get("id") == "_meta":
                meta_name = str(item.get("name") or fallback_id)
                continue

            if isinstance(item, str):
                rid = _normalize_id(item)
                role_def = lib.get(rid)
                if role_def is None:
                    raise ValueError(f"未知角色 ID: {item}")
                roles.append(role_def)
            elif isinstance(item, dict):
                if "name" in item and "team" in item and "ability" in item:
                    fn_num = item.get("firstNight")
                    on_num = item.get("otherNight")
                    data = dict(item)
                    if isinstance(fn_num, (int, float)) and "first_night" not in data:
                        data["first_night"] = fn_num > 0
                        data["first_night_pos"] = int(fn_num)
                    if isinstance(on_num, (int, float)) and "other_night" not in data:
                        data["other_night"] = on_num > 0
                        data["other_night_pos"] = int(on_num)
                    if "firstNightReminder" in data and "first_night_reminder" not in data:
                        data["first_night_reminder"] = str(data.get("firstNightReminder") or "")
                    if "otherNightReminder" in data and "other_night_reminder" not in data:
                        data["other_night_reminder"] = str(data.get("otherNightReminder") or "")
                    cleaned = {k: v for k, v in data.items() if k in RoleDef.model_fields}
                    role_def = RoleDef.model_validate(cleaned)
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

        fn_roles = sorted(
            [r for r in roles if r.first_night],
            key=lambda r: (r.first_night_pos or 999),
        )
        on_roles = sorted(
            [r for r in roles if r.other_night],
            key=lambda r: (r.other_night_pos or 999),
        )
        first_order = [r.id for r in fn_roles]
        has_minion = any(r.team == "minion" for r in roles)
        has_demon = any(r.team == "demon" for r in roles)
        if has_demon and "__demon_info__" not in first_order:
            first_order.insert(0, "__demon_info__")
        if has_minion and "__minion_info__" not in first_order:
            first_order.insert(0, "__minion_info__")
        other_order = [r.id for r in on_roles]
        jinxes = detect_jinxes(roles, jinx_catalog or [])
        return ScriptDefinition(
            id=meta_id,
            name=meta_name,
            roles=roles,
            first_night_order=first_order,
            other_night_order=other_order,
            jinxes=jinxes,
        )

    raise ValueError("剧本 JSON 必须是对象或官方列表格式")


def load_all_scripts(
    scripts_dir: Path,
    custom_scripts_dir: Path | None = None,
    catalog_dir: Path | None = None,
) -> dict[str, ScriptDefinition]:
    """Load built-in and custom scripts from disk with catalog/jinx support."""
    scripts: dict[str, ScriptDefinition] = {}
    role_library: dict[str, RoleDef] = load_catalog_roles(catalog_dir)
    jinx_catalog: list[JinxDef] = load_catalog_jinxes(catalog_dir)

    if scripts_dir.exists():
        for path in sorted(scripts_dir.glob("*.json")):
            raw = json.loads(path.read_text(encoding="utf-8"))
            script = parse_script_payload(
                raw,
                fallback_id=path.stem,
                role_library=role_library,
                jinx_catalog=jinx_catalog,
            )
            script.builtin = True
            scripts[script.id] = script
            for role in script.roles:
                role_library[role.id] = role

    if custom_scripts_dir and custom_scripts_dir.exists():
        for path in sorted(custom_scripts_dir.glob("*.json")):
            raw = json.loads(path.read_text(encoding="utf-8"))
            script = parse_script_payload(
                raw,
                fallback_id=path.stem,
                role_library=role_library,
                jinx_catalog=jinx_catalog,
            )
            script.builtin = False
            scripts[script.id] = script
            for role in script.roles:
                role_library[role.id] = role

    return scripts


def load_script(
    script_id: str,
    scripts_dir: Path,
    custom_scripts_dir: Path | None = None,
    catalog_dir: Path | None = None,
) -> ScriptDefinition:
    """Load a single script by id."""
    scripts = load_all_scripts(scripts_dir, custom_scripts_dir, catalog_dir)
    if script_id not in scripts:
        raise KeyError(f"未找到剧本: {script_id}")
    return scripts[script_id]
