import os
import shutil
import time
import uuid
from pathlib import Path

from botc_helper.models.room import Room
from botc_helper.storage.base import StorageBackend


class JsonStorageBackend(StorageBackend):
    """Per-room atomic JSON snapshot storage."""

    def __init__(self, rooms_dir: Path, archive_dir: Path) -> None:
        self.rooms_dir = rooms_dir
        self.archive_dir = archive_dir
        self.rooms_dir.mkdir(parents=True, exist_ok=True)
        self.archive_dir.mkdir(parents=True, exist_ok=True)

    def _room_path(self, code: str) -> Path:
        return self.rooms_dir / f"{code}.json"

    def _atomic_write(self, target: Path, content: str) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.parent / f".{target.name}.{uuid.uuid4().hex}.tmp"
        try:
            tmp_path.write_text(content, encoding="utf-8")
            os.replace(tmp_path, target)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    def save_room(self, room: Room) -> None:
        payload = room.model_dump_json()
        self._atomic_write(self._room_path(room.code), payload)

    def load_room(self, code: str) -> Room | None:
        path = self._room_path(code)
        if not path.exists():
            return None
        return Room.model_validate_json(path.read_text(encoding="utf-8"))

    def list_room_codes(self) -> list[str]:
        if not self.rooms_dir.exists():
            return []
        return sorted(p.stem for p in self.rooms_dir.glob("*.json"))

    def archive_room(self, room: Room) -> None:
        self.save_room(room)
        src = self._room_path(room.code)
        dst = self.archive_dir / f"{room.code}.json"
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))

    def delete_room(self, code: str) -> bool:
        path = self._room_path(code)
        if not path.exists():
            return False
        path.unlink(missing_ok=True)
        return True

    def get_room_mtime(self, code: str) -> float | None:
        path = self._room_path(code)
        try:
            return path.stat().st_mtime
        except FileNotFoundError:
            return None

    def purge_expired_archives(
        self, max_age_seconds: float, now: float | None = None
    ) -> int:
        if max_age_seconds <= 0 or not self.archive_dir.exists():
            return 0
        current = now if now is not None else time.time()
        removed = 0
        for path in self.archive_dir.glob("*.json"):
            try:
                if current - path.stat().st_mtime >= max_age_seconds:
                    path.unlink(missing_ok=True)
                    removed += 1
            except FileNotFoundError:
                continue
        return removed
