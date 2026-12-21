from abc import ABC, abstractmethod

from botc_helper.models.room import Room


class StorageBackend(ABC):
    """Abstract persistence interface for room snapshots."""

    @abstractmethod
    def save_room(self, room: Room) -> None:
        """Persist a room snapshot."""

    @abstractmethod
    def load_room(self, code: str) -> Room | None:
        """Load a room snapshot by code, or return None if missing."""

    @abstractmethod
    def list_room_codes(self) -> list[str]:
        """List all persisted active room codes."""

    @abstractmethod
    def archive_room(self, room: Room) -> None:
        """Persist and move a room snapshot to archive, removing active copy."""

    @abstractmethod
    def delete_room(self, code: str) -> bool:
        """Delete an active room snapshot. Return True if it existed."""

    @abstractmethod
    def get_room_mtime(self, code: str) -> float | None:
        """Return last modification timestamp (epoch seconds) of an active room snapshot."""

    @abstractmethod
    def purge_expired_archives(
        self, max_age_seconds: float, now: float | None = None
    ) -> int:
        """Delete archived snapshots older than max_age_seconds. Return deleted count."""
