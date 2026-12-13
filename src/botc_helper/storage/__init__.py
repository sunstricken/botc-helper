from botc_helper.config import Settings
from botc_helper.storage.base import StorageBackend
from botc_helper.storage.json_store import JsonStorageBackend
from botc_helper.storage.sqlite_store import SqliteStorageBackend


def create_storage(settings: Settings) -> StorageBackend:
    """Instantiate configured storage backend."""
    backend = settings.storage_backend.lower().strip()
    if backend == "json":
        return JsonStorageBackend(settings.rooms_dir, settings.archive_dir)
    if backend == "sqlite":
        return SqliteStorageBackend()
    raise ValueError(f"Unsupported storage backend: {settings.storage_backend}")


__all__ = [
    "JsonStorageBackend",
    "SqliteStorageBackend",
    "StorageBackend",
    "create_storage",
]
