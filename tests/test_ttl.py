import os
import time
from pathlib import Path

from botc_helper.config import Settings
from botc_helper.engine.manager import RoomManager
from botc_helper.models.room import Seat


def test_room_ttl_sweep_archives_idle_rooms(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        room_ttl_hours=1.0,
        lobby_ttl_minutes=60.0,
        ended_ttl_minutes=60.0,
        hard_idle_ttl_hours=12.0,
        memory_evict_minutes=0.0,
        rate_limit_enabled=False,
    )
    manager = RoomManager(settings)
    rt1, _ = manager.create_room()
    rt2, _ = manager.create_room()
    rt2.room.phase = "day"
    rt2.room.seats.append(Seat(seat_num=1, name="P1"))

    now = time.time()
    rt1.room.last_active = now - 4000  # > 1 hour idle
    rt2.room.last_active = now - 4000  # > 1 hour idle, active WS and in-progress

    archived = manager.sweep(now=now, active_codes={rt2.room.code})
    assert archived == [rt1.room.code]
    assert (settings.archive_dir / f"{rt1.room.code}.json").exists()
    assert not (settings.rooms_dir / f"{rt1.room.code}.json").exists()
    assert manager.get_room(rt1.room.code) is None
    assert manager.get_room(rt2.room.code) is not None


def test_tiered_ttl_and_force_close_hanging_ws(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        room_ttl_hours=12.0,
        lobby_ttl_minutes=30.0,
        ended_ttl_minutes=30.0,
        hard_idle_ttl_hours=12.0,
        memory_evict_minutes=15.0,
        archive_retention_days=7,
        rate_limit_enabled=False,
    )
    manager = RoomManager(settings)
    now = time.time()

    # Empty lobby with hanging WS expires at 30m
    rt_empty_lobby, _ = manager.create_room()
    rt_empty_lobby.room.last_active = now - 31 * 60

    # Ended room with hanging WS expires at 30m
    rt_ended, _ = manager.create_room()
    rt_ended.room.phase = "ended"
    rt_ended.room.last_active = now - 31 * 60

    # In-progress room with hanging WS survives 31m, expires at hard 12h
    rt_day_short, _ = manager.create_room()
    rt_day_short.room.phase = "day"
    rt_day_short.room.last_active = now - 31 * 60

    rt_day_hard, _ = manager.create_room()
    rt_day_hard.room.phase = "day"
    rt_day_hard.room.last_active = now - 13 * 3600

    # Disconnected active room idle 20m -> evicted from RAM, kept on disk
    rt_evict, _ = manager.create_room()
    rt_evict.room.phase = "day"
    rt_evict.room.last_active = now - 20 * 60

    connected = {
        rt_empty_lobby.room.code,
        rt_ended.room.code,
        rt_day_short.room.code,
        rt_day_hard.room.code,
    }
    res = manager.sweep_detailed(now=now, active_codes=connected)
    assert set(res.force_closed) == {
        rt_empty_lobby.room.code,
        rt_ended.room.code,
        rt_day_hard.room.code,
    }
    assert res.evicted_from_mem == [rt_evict.room.code]
    assert rt_evict.room.code not in manager._rooms
    assert (settings.rooms_dir / f"{rt_evict.room.code}.json").exists()
    assert manager.get_room(rt_day_short.room.code) is not None


def test_cold_sweep_does_not_load_fresh_rooms_and_purges_old_archives(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        room_ttl_hours=12.0,
        lobby_ttl_minutes=30.0,
        archive_retention_days=1,
        rate_limit_enabled=False,
    )
    m1 = RoomManager(settings)
    rt_fresh, _ = m1.create_room()
    rt_old, _ = m1.create_room()
    now = time.time()
    rt_old.room.last_active = now - 40 * 60
    m1.storage.save_room(rt_old.room)
    old_path = settings.rooms_dir / f"{rt_old.room.code}.json"
    os.utime(old_path, (now - 40 * 60, now - 40 * 60))

    # Create an expired archive file (> 1 day old)
    stale_archive = settings.archive_dir / "STALE1.json"
    stale_archive.write_text("{}", encoding="utf-8")
    os.utime(stale_archive, (now - 2 * 86400, now - 2 * 86400))

    # Fresh manager with empty memory
    m2 = RoomManager(settings)
    assert m2.in_memory_room_count() == 0
    res = m2.sweep_detailed(now=now, active_codes=set())
    assert rt_old.room.code in res.archived
    assert res.purged_archives == 1
    assert not stale_archive.exists()
    # Fresh cold room must NOT have been loaded into RAM
    assert m2.in_memory_room_count() == 0
    assert (settings.rooms_dir / f"{rt_fresh.room.code}.json").exists()
