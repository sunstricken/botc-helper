from typing import Literal

from pydantic import BaseModel, Field

TeamType = Literal[
    "townsfolk", "outsider", "minion", "demon", "traveller", "fabled", "loric"
]


class JinxDef(BaseModel):
    """Official jinx rule between two roles on the same script."""

    role1: str
    role2: str
    reason: str
    role1_name: str = ""
    role2_name: str = ""


class RoleDef(BaseModel):
    """Role definition within a script."""

    id: str
    name: str
    team: TeamType
    ability: str
    first_night: bool = False
    other_night: bool = False
    first_night_pos: int = 0
    other_night_pos: int = 0
    first_night_reminder: str = ""
    other_night_reminder: str = ""
    reminders: list[str] = Field(default_factory=list)
    setup_modifier: dict[str, int] = Field(default_factory=dict)


class ScriptDefinition(BaseModel):
    """Script metadata, role definitions, night order, and jinxes."""

    id: str
    name: str
    roles: list[RoleDef]
    first_night_order: list[str] = Field(default_factory=list)
    other_night_order: list[str] = Field(default_factory=list)
    jinxes: list[JinxDef] = Field(default_factory=list)
    builtin: bool = False

    def get_role(self, role_id: str) -> RoleDef | None:
        """Find a role definition by its identifier."""
        for role in self.roles:
            if role.id == role_id:
                return role
        return None

    def roles_by_team(self, team: TeamType) -> list[RoleDef]:
        """Return all roles belonging to the given team."""
        return [role for role in self.roles if role.team == team]
