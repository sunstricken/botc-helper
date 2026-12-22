import time
from pathlib import Path

from fastapi.testclient import TestClient

from botc_helper.config import Settings
from botc_helper.engine.manager import RoomManager
from botc_helper.main import create_app
from botc_helper.ratelimit import RateLimiter


def test_rate_limiter_cleans_stale_and_enforces_cap():
    limiter = RateLimiter(enabled=True, max_buckets=5, stale_after_seconds=10.0)
    for i in range(10):
        limiter.check("test", f"10.0.0.{i}", capacity=5, refill_per_sec=1.0)
    assert limiter.bucket_count() <= 5

    # Manually age all buckets and verify cleanup drops them
    old = time.monotonic() - 20.0
    for b in limiter._buckets.values():
        b.last_ts = old
    removed = limiter.cleanup()
    assert removed > 0
    assert limiter.bucket_count() == 0


def test_max_rooms_reclaims_expired_before_rejecting(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        max_rooms=2,
        lobby_ttl_minutes=30.0,
        archive_retention_days=0,
        rate_limit_enabled=False,
    )
    app = create_app(settings)
    manager: RoomManager = app.state.manager
    with TestClient(app) as c:
        r1 = c.post("/api/v1/rooms", json={})
        r2 = c.post("/api/v1/rooms", json={})
        assert r1.status_code == 200 and r2.status_code == 200

        # Both active -> 3rd rejected
        r3 = c.post("/api/v1/rooms", json={})
        assert r3.status_code == 429

        # Expire room 1 -> 3rd succeeds after auto-reclaim
        rt1 = manager.get_room(r1.json()["code"])
        assert rt1 is not None
        rt1.room.last_active = time.time() - 31 * 60
        r4 = c.post("/api/v1/rooms", json={})
        assert r4.status_code == 200
        # archive_retention_days=0 deletes instead of archiving
        assert not (settings.archive_dir / f"{r1.json()['code']}.json").exists()
        assert not (settings.rooms_dir / f"{r1.json()['code']}.json").exists()


def test_versioned_static_cache_and_healthz_metrics(client: TestClient):
    hz = client.get("/healthz").json()
    assert hz["status"] == "ok"
    assert "release" in hz
    assert "in_memory_rooms" in hz
    assert "max_rooms" in hz
    assert "ws_connections" in hz
    assert "uptime_seconds" in hz

    html = client.get("/").text
    assert "?v=" in html
    marker = "/static/css/app.css?v="
    idx = html.index(marker)
    ver = html[idx + len(marker) : idx + len(marker) + 10]

    # Unversioned asset stays no-cache
    unv = client.get("/static/js/common.js")
    assert "no-cache" in unv.headers.get("cache-control", "")

    # Versioned asset gets long immutable cache
    ver_res = client.get(f"/static/js/common.js?v={ver}")
    assert ver_res.status_code == 200
    assert "max-age=86400" in ver_res.headers.get("cache-control", "")
    assert "immutable" in ver_res.headers.get("cache-control", "")

    wiki_res = client.get("/api/v1/wiki")
    assert wiki_res.status_code == 200
    assert "max-age=300" in wiki_res.headers.get("cache-control", "")


def test_ws_per_room_connection_limit(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        max_ws_per_room=2,
        rate_limit_enabled=False,
    )
    app = create_app(settings)
    with TestClient(app) as c:
        code = c.post("/api/v1/rooms", json={}).json()["code"]
        with c.websocket_connect(f"/ws/{code}") as ws1, c.websocket_connect(
            f"/ws/{code}"
        ) as ws2:
            ws1.send_json({"type": "auth", "role": "board"})
            ws2.send_json({"type": "auth", "role": "board"})
            assert ws1.receive_json()["type"] == "state"
            assert ws2.receive_json()["type"] == "state"

            with c.websocket_connect(f"/ws/{code}") as ws3:
                msg = ws3.receive_json()
                assert msg["type"] == "error"
                assert "上限" in msg["detail"]


def test_custom_script_limit(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        max_custom_scripts=1,
        rate_limit_enabled=False,
    )
    app = create_app(settings)
    base_script = {
        "name": "测试剧本",
        "roles": [
            {"id": "custom_a", "name": "甲", "team": "townsfolk", "ability": "a"},
            {"id": "custom_b", "name": "乙", "team": "townsfolk", "ability": "b"},
            {"id": "custom_c", "name": "丙", "team": "townsfolk", "ability": "c"},
            {"id": "poisoner", "name": "投毒者", "team": "minion", "ability": "d"},
            {"id": "imp", "name": "小恶魔", "team": "demon", "ability": "e"},
        ],
    }
    with TestClient(app) as c:
        r1 = c.post("/api/v1/scripts", json={**base_script, "id": "cs_one"})
        assert r1.status_code == 200
        # Updating existing custom script is still allowed
        r1_upd = c.post("/api/v1/scripts", json={**base_script, "id": "cs_one"})
        assert r1_upd.status_code == 200
        # Creating a second one hits cap
        r2 = c.post("/api/v1/scripts", json={**base_script, "id": "cs_two"})
        assert r2.status_code == 429
