from pathlib import Path

from fastapi.testclient import TestClient

from botc_helper.config import Settings
from botc_helper.main import create_app


def test_rest_dissolve_room_closes_clients_and_frees_capacity(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        max_rooms=1,
        rate_limit_enabled=False,
    )
    app = create_app(settings)
    with TestClient(app) as c:
        created = c.post("/api/v1/rooms", json={}).json()
        code, st_token = created["code"], created["st_token"]
        p1 = c.post(f"/api/v1/rooms/{code}/join", json={"name": "张三"}).json()

        # Cannot create a second room while at max_rooms=1
        assert c.post("/api/v1/rooms", json={}).status_code == 429

        # Wrong/missing token rejected
        assert c.delete(f"/api/v1/rooms/{code}").status_code == 401
        assert (
            c.delete(f"/api/v1/rooms/{code}", headers={"X-ST-Token": "wrong"}).status_code
            == 401
        )
        assert (
            c.delete(
                f"/api/v1/rooms/{code}",
                headers={"X-ST-Token": p1["player_token"]},
            ).status_code
            == 401
        )

        # Connected player and board receive room_closed on dissolve
        with c.websocket_connect(f"/ws/{code}") as ws_b, c.websocket_connect(
            f"/ws/{code}"
        ) as ws_p:
            ws_b.send_json({"type": "auth", "role": "board"})
            assert ws_b.receive_json()["type"] == "state"
            ws_p.send_json({"type": "auth", "role": "player", "token": p1["player_token"]})
            assert ws_p.receive_json()["type"] == "state"

            del_res = c.delete(
                f"/api/v1/rooms/{code}", headers={"X-ST-Token": st_token}
            )
            assert del_res.status_code == 200
            assert del_res.json()["dissolved"] is True

            # Both sockets must receive room_closed event
            p_events = []
            for _ in range(5):
                msg = ws_p.receive_json()
                p_events.append(msg)
                if msg["type"] == "room_closed":
                    break
            assert any(m["type"] == "room_closed" for m in p_events)

            b_events = []
            for _ in range(5):
                msg = ws_b.receive_json()
                b_events.append(msg)
                if msg["type"] == "room_closed":
                    break
            assert any(m["type"] == "room_closed" for m in b_events)

        # Room is deleted from disk and returns 404
        assert not (settings.rooms_dir / f"{code}.json").exists()
        assert c.get(f"/api/v1/rooms/{code}/public").status_code == 404
        assert c.delete(f"/api/v1/rooms/{code}", headers={"X-ST-Token": st_token}).status_code == 404

        # Capacity freed immediately
        new_room = c.post("/api/v1/rooms", json={})
        assert new_room.status_code == 200


def test_ws_dissolve_room_and_player_forbidden(client: TestClient):
    created = client.post("/api/v1/rooms", json={}).json()
    code, st_token = created["code"], created["st_token"]
    p1 = client.post(f"/api/v1/rooms/{code}/join", json={"name": "李四"}).json()

    # Player cannot dissolve via action endpoint
    forbidden = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-Player-Token": p1["player_token"]},
        json={"action": "dissolve_room"},
    )
    assert forbidden.status_code == 400

    # Storyteller can dissolve via WS action
    with client.websocket_connect(f"/ws/{code}") as ws_st:
        ws_st.send_json({"type": "auth", "role": "st", "token": st_token})
        assert ws_st.receive_json()["type"] == "state"
        ws_st.send_json(
            {"type": "action", "action": "dissolve_room", "payload": {}, "req_id": "d1"}
        )
        m = ws_st.receive_json()
        assert m["type"] == "room_closed"

    assert client.get(f"/api/v1/rooms/{code}/public").status_code == 404


def test_dissolve_ui_elements_present(client: TestClient):
    st_html = client.get("/r/ROOM01/st").text
    assert 'id="dissolve-modal"' in st_html
    assert 'id="st-closed-card"' in st_html

    play_html = client.get("/r/ROOM01/play").text
    assert 'id="p-closed-card"' in play_html

    board_html = client.get("/r/ROOM01/board").text
    assert 'id="b-closed-card"' in board_html
