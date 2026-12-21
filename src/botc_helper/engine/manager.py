from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass, field

from typing import Any

from botc_helper.config import Settings
from botc_helper.engine.views import build_catalog_specials, build_public_script_dict
from botc_helper.models.room import Room, RoomSettings, Seat
from botc_helper.models.script import JinxDef, RoleDef, ScriptDefinition
from botc_helper.scripts.base import (
    load_all_scripts,
    load_catalog_jinxes,
    load_catalog_roles,
)
from botc_helper.storage import StorageBackend, create_storage

ROOM_CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def hash_token(token: str) -> str:
    """Compute SHA-256 hex digest of an access token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """Hash storyteller password with PBKDF2-HMAC-SHA256."""
    used_salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        used_salt.encode("utf-8"),
        100_000,
    )
    return dk.hex(), used_salt


@dataclass
class SweepResult:
    """Summary of a single TTL/eviction sweep pass."""

    archived: list[str] = field(default_factory=list)
    force_closed: list[str] = field(default_factory=list)
    evicted_from_mem: list[str] = field(default_factory=list)
    purged_archives: int = 0


@dataclass
class RoomRuntime:
    """In-memory runtime wrapper around a Room."""

    room: Room
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    tasks: list[asyncio.Task[None]] = field(default_factory=list)
    undo_stack: list[str] = field(default_factory=list)
    redo_stack: list[str] = field(default_factory=list)

    def add_task(self, task: asyncio.Task[None]) -> None:
        self.tasks.append(task)

        def _cleanup(done: asyncio.Task[None]) -> None:
            try:
                self.tasks.remove(done)
            except ValueError:
                pass

        task.add_done_callback(_cleanup)

    def has_pending_tasks(self) -> bool:
        return any(not task.done() for task in self.tasks)

    def cancel_tasks(self) -> None:
        for task in self.tasks:
            if not task.done():
                task.cancel()
        self.tasks.clear()


class RoomManager:
    """Manages active rooms, lazy loading, persistence, and TTL archiving."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.storage: StorageBackend = create_storage(settings)
        self.catalog_roles: dict[str, RoleDef] = {}
        self.catalog_jinxes: list[JinxDef] = []
        self.scripts: dict[str, ScriptDefinition] = {}
        self.catalog_specials_cache: dict[str, list[dict[str, Any]]] = {
            "travellers": [],
            "fabled": [],
            "loric": [],
        }
        self.script_public_cache: dict[str, dict[str, Any]] = {}
        self.script_full_cache: dict[str, dict[str, Any]] = {}
        self._rooms: dict[str, RoomRuntime] = {}
        self.reload_scripts()

    def reload_scripts(self) -> None:
        self.catalog_roles = load_catalog_roles(self.settings.catalog_dir)
        self.catalog_jinxes = load_catalog_jinxes(self.settings.catalog_dir)
        self.scripts = load_all_scripts(
            self.settings.scripts_dir,
            self.settings.custom_scripts_dir,
            self.settings.catalog_dir,
        )
        self.catalog_specials_cache = build_catalog_specials(self.catalog_roles)
        self.script_public_cache = {
            sid: build_public_script_dict(s) for sid, s in self.scripts.items()
        }
        self.script_full_cache = {
            sid: s.model_dump() for sid, s in self.scripts.items()
        }

    def get_script(self, script_id: str) -> ScriptDefinition:
        if script_id not in self.scripts:
            self.reload_scripts()
        if script_id not in self.scripts:
            raise KeyError(f"未找到剧本: {script_id}")
        return self.scripts[script_id]

    def get_script_public(self, script_id: str) -> dict[str, Any] | None:
        return self.script_public_cache.get(script_id)

    def get_script_full(self, script_id: str) -> dict[str, Any] | None:
        return self.script_full_cache.get(script_id)

    def active_room_count(self) -> int:
        codes = set(self._rooms.keys()) | set(self.storage.list_room_codes())
        return len(codes)

    def in_memory_room_count(self) -> int:
        return len(self._rooms)

    def _generate_room_code(self) -> str:
        existing = set(self._rooms.keys()) | set(self.storage.list_room_codes())
        for _ in range(50):
            code = "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(6))
            if code not in existing:
                return code
        raise RuntimeError("无法生成唯一房间码")

    def create_room(
        self,
        script_id: str = "trouble_brewing",
        st_password: str | None = None,
        vote_mode: str = "offline",
        reveal_on_end: bool = True,
        active_codes: set[str] | None = None,
    ) -> tuple[RoomRuntime, str]:
        """Create a new room and return (RoomRuntime, raw_st_token)."""
        if self.active_room_count() >= self.settings.max_rooms:
            self.sweep_detailed(active_codes=active_codes)
        if self.active_room_count() >= self.settings.max_rooms:
            raise OverflowError("当前活跃房间数已达上限")

        self.get_script(script_id)  # validate script exists
        code = self._generate_room_code()
        st_token = secrets.token_urlsafe(24)

        pw_hash: str | None = None
        pw_salt: str | None = None
        if st_password and st_password.strip():
            pw_hash, pw_salt = hash_password(st_password.strip())

        now = time.time()
        room = Room(
            code=code,
            st_token_hash=hash_token(st_token),
            st_password_hash=pw_hash,
            st_password_salt=pw_salt,
            settings=RoomSettings(
                script_id=script_id,
                vote_mode=vote_mode,  # type: ignore[arg-type]
                reveal_on_end=reveal_on_end,
            ),
            created_at=now,
            last_active=now,
        )
        rt = RoomRuntime(room=room)
        self._rooms[code] = rt
        self.storage.save_room(room)
        return rt, st_token

    def get_room(self, code: str) -> RoomRuntime | None:
        """Fetch an active room from memory or lazily load from storage."""
        norm = code.strip().upper()
        if norm in self._rooms:
            return self._rooms[norm]
        loaded = self.storage.load_room(norm)
        if loaded is None:
            return None
        # Reset transient online flags on cold load
        for seat in loaded.seats:
            seat.online = False
        rt = RoomRuntime(room=loaded)
        self._rooms[norm] = rt
        return rt

    def verify_st_token(self, room: Room, token: str | None) -> bool:
        if not token:
            return False
        return hmac.compare_digest(room.st_token_hash, hash_token(token))

    def verify_st_password(self, room: Room, password: str) -> bool:
        if not room.st_password_hash or not room.st_password_salt:
            return False
        digest, _ = hash_password(password, room.st_password_salt)
        return hmac.compare_digest(room.st_password_hash, digest)

    def issue_new_st_token(self, room: Room) -> str:
        """Issue and persist a new storyteller token after password recovery."""
        new_token = secrets.token_urlsafe(24)
        room.st_token_hash = hash_token(new_token)
        room.last_active = time.time()
        self.storage.save_room(room)
        return new_token

    def find_seat_by_token(self, room: Room, token: str | None) -> Seat | None:
        if not token:
            return None
        digest = hash_token(token)
        for seat in room.seats:
            if seat.bound and seat.player_token_hash:
                if hmac.compare_digest(seat.player_token_hash, digest):
                    return seat
        return None

    async def join_room(
        self, rt: RoomRuntime, name: str, seat_num: int | None = None
    ) -> tuple[Seat, str]:
        """Bind a player to an unbound seat or create a new seat in lobby."""
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("请输入昵称")
        if len(clean_name) > 24:
            clean_name = clean_name[:24]

        async with rt.lock:
            room = rt.room
            target: Seat | None = None

            if seat_num is not None:
                for seat in room.seats:
                    if seat.seat_num == seat_num:
                        if seat.bound:
                            raise ValueError("该座位已被占用")
                        target = seat
                        break
                if target is None:
                    raise ValueError("未找到指定座位")
                target.name = clean_name
            else:
                unbound = [s for s in room.seats if not s.bound]
                if unbound:
                    target = unbound[0]
                    target.name = clean_name
                elif room.phase == "lobby":
                    std_count = len([s for s in room.seats if not s.is_traveller])
                    if std_count >= 15:
                        raise ValueError("房间已满（最多 15 名标准玩家）")
                    target = Seat(seat_num=len(room.seats) + 1, name=clean_name)
                    room.seats.append(target)
                else:
                    raise ValueError("游戏已开始，当前没有空余座位，请联系说书人解绑座位")

            player_token = secrets.token_urlsafe(24)
            target.player_token_hash = hash_token(player_token)
            target.bound = True
            room.version += 1
            room.last_active = time.time()
            await asyncio.to_thread(self.storage.save_room, room)
            return target, player_token

    async def save_room_async(self, room: Room) -> None:
        await asyncio.to_thread(self.storage.save_room, room)

    def save_all(self) -> None:
        for rt in self._rooms.values():
            self.storage.save_room(rt.room)

    def dissolve_room(self, code: str) -> bool:
        """Immediately cancel tasks, remove from memory, and delete room snapshot."""
        norm = code.strip().upper()
        rt = self._rooms.pop(norm, None)
        if rt is not None:
            rt.cancel_tasks()
        deleted = self.storage.delete_room(norm)
        return rt is not None or deleted

    def _expire_room(self, room: Room) -> None:
        if self.settings.archive_retention_days > 0:
            self.storage.archive_room(room)
        else:
            self.storage.delete_room(room.code)

    def _idle_ttl_for_room(self, room: Room, connected: bool) -> float | None:
        """Return expiration TTL in seconds for a room given its phase and connection state."""
        active_ttl = self.settings.room_ttl_hours * 3600.0
        lobby_ttl = self.settings.lobby_ttl_minutes * 60.0
        ended_ttl = self.settings.ended_ttl_minutes * 60.0
        hard_ttl = self.settings.hard_idle_ttl_hours * 3600.0

        if not connected:
            if room.phase == "lobby":
                return min(lobby_ttl, active_ttl)
            if room.phase == "ended":
                return min(ended_ttl, active_ttl)
            return active_ttl

        # Connected (possibly hanging browser tab with zero business activity)
        if room.phase == "lobby" and len(room.seats) == 0:
            return min(lobby_ttl, hard_ttl)
        if room.phase == "ended":
            return min(ended_ttl, hard_ttl)
        return hard_ttl

    def sweep_detailed(
        self, now: float | None = None, active_codes: set[str] | None = None
    ) -> SweepResult:
        """Run tiered TTL cleanup, hard-idle force-closing, RAM eviction, and archive purge."""
        current = now if now is not None else time.time()
        connected = active_codes or set()
        result = SweepResult()
        evict_seconds = self.settings.memory_evict_minutes * 60.0

        # 1) Inspect in-memory rooms
        for code in list(self._rooms.keys()):
            rt = self._rooms[code]
            is_connected = code in connected
            idle = current - rt.room.last_active
            ttl = self._idle_ttl_for_room(rt.room, is_connected)

            if ttl is not None and idle >= ttl:
                rt.cancel_tasks()
                self._expire_room(rt.room)
                del self._rooms[code]
                if is_connected:
                    result.force_closed.append(code)
                else:
                    result.archived.append(code)
                continue

            if (
                not is_connected
                and evict_seconds > 0
                and idle >= evict_seconds
                and not rt.has_pending_tasks()
            ):
                self.storage.save_room(rt.room)
                del self._rooms[code]
                result.evicted_from_mem.append(code)

        # 2) Inspect cold rooms on disk without loading active ones into RAM
        min_possible_ttl = min(
            self.settings.lobby_ttl_minutes * 60.0,
            self.settings.ended_ttl_minutes * 60.0,
            self.settings.room_ttl_hours * 3600.0,
        )
        for code in self.storage.list_room_codes():
            if code in self._rooms or code in connected:
                continue
            mtime = self.storage.get_room_mtime(code)
            if mtime is not None and current - mtime < min_possible_ttl:
                continue
            loaded = self.storage.load_room(code)
            if loaded is None:
                continue
            ttl = self._idle_ttl_for_room(loaded, connected=False)
            if ttl is not None and current - loaded.last_active >= ttl:
                self._expire_room(loaded)
                result.archived.append(code)

        # 3) Purge expired archive files
        if self.settings.archive_retention_days > 0:
            result.purged_archives = self.storage.purge_expired_archives(
                self.settings.archive_retention_days * 86400.0,
                now=current,
            )

        return result

    def sweep(
        self, now: float | None = None, active_codes: set[str] | None = None
    ) -> list[str]:
        """Archive/delete expired rooms and return list of removed room codes."""
        res = self.sweep_detailed(now=now, active_codes=active_codes)
        return res.archived + res.force_closed
