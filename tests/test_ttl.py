import time
from pathlib import Path

from botc_helper.config import Settings
from botc_helper.engine.manager import RoomManager


def test_room_ttl_sweep_archives_idle_rooms(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        room_ttl_hours=1.0,
        rate_limit_enabled=False,
    )
    manager = RoomManager(settings)
    rt1, _ = manager.create_room()
    rt2, _ = manager.create_room()

    now = time.time()
    rt1.room.last_active = now - 4000  # > 1 hour idle
    rt2.room.last_active = now - 4000  # > 1 hour idle, but pretend active WS

    archived = manager.sweep(now=now, active_codes={rt2.room.code})
    assert archived == [rt1.room.code]
    assert (settings.archive_dir / f"{rt1.room.code}.json").exists()
    assert not (settings.rooms_dir / f"{rt1.room.code}.json").exists()
    assert manager.get_room(rt1.room.code) is None
    assert manager.get_room(rt2.room.code) is not None
