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
