import time
from typing import Any, Literal

from pydantic import BaseModel, Field

PhaseType = Literal["lobby", "setup", "night", "dawn", "day", "ended"]
VoteMode = Literal["offline", "phone"]


class Reminder(BaseModel):
    """Storyteller reminder token attached to a seat."""

    id: str
    role_id: str
    label: str
    single_round: bool = False
    source_seat: int | None = None
    expires: Literal["dawn", "dusk", "manual"] = "manual"


class ChoosePrompt(BaseModel):
    """Night selection card pushed to a player."""

    step_id: str
    text: str
    count: int = 1
    allow_self: bool = True
    allow_dead: bool = True
    allow_traveller: bool = True
    is_dummy: bool = False
    submitted: bool = False
    choices: list[int] = Field(default_factory=list)


class InfoCard(BaseModel):
    """Night or private information card delivered to a player."""

    id: str
    round_label: str
    messages: list[str] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)
    acknowledged: bool = False


class Seat(BaseModel):
    """Player seat in a room."""

    seat_num: int
    name: str
    player_token_hash: str | None = None
    bound: bool = False
    online: bool = False
    role_id: str | None = None
    apparent_role_id: str | None = None
    original_role_id: str | None = None
    alignment: Literal["good", "evil"] | None = None
    is_traveller: bool = False
    alive: bool = True
    ghost_vote_used: bool = False
    reminders: list[Reminder] = Field(default_factory=list)
    current_choose: ChoosePrompt | None = None
    current_info: InfoCard | None = None
    info_history: list[InfoCard] = Field(default_factory=list)


class LogEntry(BaseModel):
    """Chronological game log item."""

    id: str
    ts: float = Field(default_factory=time.time)
    round_label: str
    visibility: Literal["st", "public"] = "st"
    text: str
    data: dict[str, Any] = Field(default_factory=dict)


class RoomSettings(BaseModel):
    """Room configuration chosen at creation time."""

    script_id: str = "trouble_brewing"
    vote_mode: VoteMode = "offline"
    reveal_on_end: bool = True
    uniform_night_cards: bool = True


class Room(BaseModel):
    """Complete room state persisted as JSON."""

    code: str
    st_token_hash: str
    st_password_hash: str | None = None
    st_password_salt: str | None = None
    settings: RoomSettings = Field(default_factory=RoomSettings)
    version: int = 1
    created_at: float = Field(default_factory=time.time)
    last_active: float = Field(default_factory=time.time)
    seed: int | None = None

    phase: PhaseType = "lobby"
    day_num: int = 0
    night_num: int = 0
    seats: list[Seat] = Field(default_factory=list)
    bluffs: list[str] = Field(default_factory=list)
    red_herring_seat: int | None = None
    fabled_ids: list[str] = Field(default_factory=list)
    loric_ids: list[str] = Field(default_factory=list)
    setup_warnings: list[str] = Field(default_factory=list)

    # Night & Dawn tracking
    night_queue: list[dict[str, Any]] = Field(default_factory=list)
    night_cursor: int = 0
    night_step_state: dict[str, Any] = Field(default_factory=dict)
    pending_deaths: list[int] = Field(default_factory=list)
    pending_dawn_notes: list[str] = Field(default_factory=list)
    night_killed_seats: list[int] = Field(default_factory=list)
    dawn_deaths: list[int] = Field(default_factory=list)
    pending_sw_notify_seat: int | None = None

    # Day tracking
    executed_today_seat: int | None = None
    nominators_today: list[int] = Field(default_factory=list)
    nominees_today: list[int] = Field(default_factory=list)
    on_the_block_seat: int | None = None
    on_the_block_votes: int = 0
    tied_votes: int = 0
    active_nomination: dict[str, Any] | None = None
    active_exile: dict[str, Any] | None = None
    day_nominations_history: list[dict[str, Any]] = Field(default_factory=list)
    day_alerts: list[str] = Field(default_factory=list)
    timer_ends_at: float | None = None
    timer_label: str = ""

    # Endgame
    winner: Literal["good", "evil"] | None = None
    win_reason: str = ""
    win_suggestion: dict[str, Any] | None = None

    logs: list[LogEntry] = Field(default_factory=list)
