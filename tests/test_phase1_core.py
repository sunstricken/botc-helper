import json
from pathlib import Path

from fastapi.testclient import TestClient

from botc_helper.config import Settings
from botc_helper.engine.setup import BASE_DISTRIBUTION, compute_expected_counts
from botc_helper.main import create_app


def _create_room_with_players(client: TestClient, count: int = 5, password: str | None = None):
    res = client.post(
        "/api/v1/rooms",
        json={
            "script_id": "trouble_brewing",
            "st_password": password,
            "vote_mode": "offline",
            "reveal_on_end": True,
        },
    )
    assert res.status_code == 200
    room_data = res.json()
    code = room_data["code"]
    st_token = room_data["st_token"]
    players = []
    for i in range(1, count + 1):
        jr = client.post(f"/api/v1/rooms/{code}/join", json={"name": f"玩家{i}"})
        assert jr.status_code == 200
        players.append(jr.json())
    return code, st_token, players


def test_healthz_and_qr(client: TestClient):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    code, _, _ = _create_room_with_players(client, count=5)
    qr = client.get(f"/api/v1/rooms/{code}/qr?target=play")
    assert qr.status_code == 200
    assert qr.headers["content-type"] == "image/png"
    assert qr.content.startswith(b"\x89PNG")


def test_auth_and_st_password_recovery(client: TestClient):
    code, st_token, players = _create_room_with_players(client, count=5, password="secret")

    # Wrong ST token on REST
    bad_rest = client.get(f"/api/v1/rooms/{code}/state", headers={"X-ST-Token": "wrong"})
    assert bad_rest.status_code == 401

    bad_act = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": "wrong"},
        json={"action": "auto_setup"},
    )
    assert bad_act.status_code == 401

    # Wrong ST token on WS
    with client.websocket_connect(f"/ws/{code}") as ws:
        ws.send_json({"type": "auth", "role": "st", "token": "wrong"})
        err = ws.receive_json()
        assert err["type"] == "error"

    # Correct ST password login issues a new working token
    login_res = client.post(f"/api/v1/rooms/{code}/st/login", json={"password": "secret"})
    assert login_res.status_code == 200
    new_token = login_res.json()["st_token"]
    assert new_token != st_token

    ok_state = client.get(f"/api/v1/rooms/{code}/state", headers={"X-ST-Token": new_token})
    assert ok_state.status_code == 200
    assert ok_state.json()["role"] == "st"

    # Wrong password returns 401
    bad_login = client.post(f"/api/v1/rooms/{code}/st/login", json={"password": "nope"})
    assert bad_login.status_code == 401


def test_multi_room_isolation(client: TestClient):
    code_a, st_a, _ = _create_room_with_players(client, count=5)
    code_b, st_b, _ = _create_room_with_players(client, count=5)

    with client.websocket_connect(f"/ws/{code_a}") as ws_a, client.websocket_connect(
        f"/ws/{code_b}"
    ) as ws_b:
        ws_a.send_json({"type": "auth", "role": "st", "token": st_a})
        ws_b.send_json({"type": "auth", "role": "st", "token": st_b})
        init_a = ws_a.receive_json()
        init_b = ws_b.receive_json()
        assert init_a["view"]["code"] == code_a
        assert init_b["view"]["code"] == code_b
        ver_b_before = init_b["version"]

        # Action on room A must not affect room B
        ws_a.send_json(
            {"type": "action", "action": "auto_setup", "payload": {"seed": 42}, "req_id": "1"}
        )
        # Receive state and ack on A
        msgs_a = [ws_a.receive_json(), ws_a.receive_json()]
        types_a = {m["type"] for m in msgs_a}
        assert types_a == {"state", "ack"}

        # Verify room B version unchanged via ping/pong
        ws_b.send_json({"type": "ping"})
        pong_b = ws_b.receive_json()
        assert pong_b["type"] == "pong"
        b_state = client.get(f"/api/v1/rooms/{code_b}/state", headers={"X-ST-Token": st_b}).json()
        assert b_state["version"] == ver_b_before
        assert b_state["seats"][0]["role_id"] is None


def test_player_reconnect_and_unbind(client: TestClient):
    code, st_token, players = _create_room_with_players(client, count=5)
    p1 = players[0]

    # First connection
    with client.websocket_connect(f"/ws/{code}") as ws:
        ws.send_json({"type": "auth", "role": "player", "token": p1["player_token"]})
        msg = ws.receive_json()
        assert msg["type"] == "state"
        assert msg["view"]["me"]["seat_num"] == 1
        assert msg["view"]["me"]["name"] == "玩家1"

    # Reconnect with same token
    with client.websocket_connect(f"/ws/{code}") as ws:
        ws.send_json({"type": "auth", "role": "player", "token": p1["player_token"]})
        msg = ws.receive_json()
        assert msg["view"]["me"]["seat_num"] == 1

    # Unbind seat 1
    ub = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "unbind_seat", "payload": {"seat_num": 1}},
    )
    assert ub.status_code == 200

    # Old token rejected
    with client.websocket_connect(f"/ws/{code}") as ws:
        ws.send_json({"type": "auth", "role": "player", "token": p1["player_token"]})
        err = ws.receive_json()
        assert err["type"] == "error"

    # New player can reclaim unbound seat 1
    rejoin = client.post(f"/api/v1/rooms/{code}/join", json={"name": "新玩家1"})
    assert rejoin.status_code == 200
    assert rejoin.json()["seat_num"] == 1


def test_setup_distribution_and_baron_modifier(app):
    script = app.state.manager.get_script("trouble_brewing")
    for n, (t, o, m, d) in BASE_DISTRIBUTION.items():
        counts, notes = compute_expected_counts(n, ["imp"], script)
        assert counts == {"townsfolk": t, "outsider": o, "minion": m, "demon": d}
        assert notes == []

        counts_baron, notes_baron = compute_expected_counts(n, ["imp", "baron"], script)
        assert counts_baron == {
            "townsfolk": t - 2,
            "outsider": o + 2,
            "minion": m,
            "demon": d,
        }
        assert any("男爵" in note for note in notes_baron)


def test_drunk_and_board_no_leak(client: TestClient):
    code, st_token, players = _create_room_with_players(client, count=5)
    roles = ["washerwoman", "empath", "drunk", "poisoner", "imp"]
    for idx, rid in enumerate(roles, start=1):
        r = client.post(
            f"/api/v1/rooms/{code}/actions",
            headers={"X-ST-Token": st_token},
            json={"action": "set_role", "payload": {"seat_num": idx, "role_id": rid}},
        )
        assert r.status_code == 200

    client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={
            "action": "set_drunk_fake",
            "payload": {"seat_num": 3, "apparent_role_id": "chef"},
        },
    )
    client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "deal"},
    )

    # Drunk player's view must never contain "drunk" in me/seats (outside public script list)
    p3_state = client.get(
        f"/api/v1/rooms/{code}/state",
        headers={"X-Player-Token": players[2]["player_token"]},
    ).json()
    assert p3_state["me"]["assigned_role"]["id"] == "chef"
    assert p3_state["me"]["assigned_role"]["team"] == "townsfolk"
    me_and_seats = json.dumps({"me": p3_state["me"], "seats": p3_state["seats"]}, ensure_ascii=False)
    assert "drunk" not in me_and_seats
    assert "酒鬼" not in me_and_seats
    assert "imp" not in me_and_seats
    assert "poisoner" not in me_and_seats
    assert "washerwoman" not in me_and_seats

    # Board view must contain zero roles or reminders
    board_state = client.get(f"/api/v1/rooms/{code}/public").json()
    board_text = json.dumps({"seats": board_state["seats"]}, ensure_ascii=False)
    assert "role_id" not in board_text
    assert "role_name" not in board_text
    assert "reminders" not in board_text


def test_root_path_replacement(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        app_root_path="/botc",
        rate_limit_enabled=False,
    )
    app = create_app(settings)
    with TestClient(app) as c:
        res = c.get("/")
        assert res.status_code == 200
        assert 'base: "/botc"' in res.text
        assert "/botc/static/css/app.css" in res.text
        assert "__BASE__" not in res.text


def test_cold_reload_from_json(tmp_path: Path):
    s1 = Settings(data_dir=tmp_path, rate_limit_enabled=False)
    app1 = create_app(s1)
    with TestClient(app1) as c1:
        code, st_token, players = _create_room_with_players(c1, count=5)

    # Recreate app from scratch pointing to same data_dir
    s2 = Settings(data_dir=tmp_path, rate_limit_enabled=False)
    app2 = create_app(s2)
    with TestClient(app2) as c2:
        st_state = c2.get(
            f"/api/v1/rooms/{code}/state", headers={"X-ST-Token": st_token}
        )
        assert st_state.status_code == 200
        assert len(st_state.json()["seats"]) == 5


def test_reset_game_midgame_set_role_and_private_card(client: TestClient):
    code, st_token, players = _create_room_with_players(client, count=5)
    roles = ["washerwoman", "empath", "soldier", "poisoner", "imp"]
    for idx, rid in enumerate(roles, start=1):
        client.post(
            f"/api/v1/rooms/{code}/actions",
            headers={"X-ST-Token": st_token},
            json={"action": "set_role", "payload": {"seat_num": idx, "role_id": rid}},
        )
    client.post(f"/api/v1/rooms/{code}/actions", headers={"X-ST-Token": st_token}, json={"action": "deal"})
    client.post(f"/api/v1/rooms/{code}/actions", headers={"X-ST-Token": st_token}, json={"action": "start_night"})

    # Mid-game set_role works and refreshes night queue
    r_mid = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "set_role", "payload": {"seat_num": 3, "role_id": "chef"}},
    )
    assert r_mid.status_code == 200
    st = client.get(f"/api/v1/rooms/{code}/state", headers={"X-ST-Token": st_token}).json()
    assert any(s["role_id"] == "chef" and s["seat_num"] == 3 for s in st["night_queue"])

    # Send private card in daytime
    client.post(f"/api/v1/rooms/{code}/actions", headers={"X-ST-Token": st_token}, json={"action": "start_dawn"})
    client.post(f"/api/v1/rooms/{code}/actions", headers={"X-ST-Token": st_token}, json={"action": "announce_dawn"})
    r_card = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "send_private_card", "payload": {"seat_num": 1, "text": "你是：洗衣妇"}},
    )
    assert r_card.status_code == 200
    pv1 = client.get(
        f"/api/v1/rooms/{code}/state",
        headers={"X-Player-Token": players[0]["player_token"]},
    ).json()
    assert pv1["me"]["current_info"]["messages"] == ["你是：洗衣妇"]
    r_ack = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-Player-Token": players[0]["player_token"]},
        json={"action": "ack_info"},
    )
    assert r_ack.status_code == 200

    # Reset game preserves players & tokens and resets roles/phase
    r_reset = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "reset_game"},
    )
    assert r_reset.status_code == 200
    st_after = client.get(f"/api/v1/rooms/{code}/state", headers={"X-ST-Token": st_token}).json()
    assert st_after["phase"] == "lobby"
    assert len(st_after["seats"]) == 5
    assert all(s["bound"] and s["role_id"] is None and s["alive"] for s in st_after["seats"])
    pv1_after = client.get(
        f"/api/v1/rooms/{code}/state",
        headers={"X-Player-Token": players[0]["player_token"]},
    ).json()
    assert pv1_after["me"]["seat_num"] == 1
