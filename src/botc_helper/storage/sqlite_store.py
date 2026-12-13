from botc_helper.models.room import Room
from botc_helper.storage.base import StorageBackend


class SqliteStorageBackend(StorageBackend):
    """Reserved SQLite storage backend interface."""

    def save_room(self, room: Room) -> None:
        raise NotImplementedError("SQLite storage backend is reserved for future use")

    def load_room(self, code: str) -> Room | None:
        raise NotImplementedError("SQLite storage backend is reserved for future use")

    def list_room_codes(self) -> list[str]:
        raise NotImplementedError("SQLite storage backend is reserved for future use")

    def archive_room(self, room: Room) -> None:
        raise NotImplementedError("SQLite storage backend is reserved for future use")
