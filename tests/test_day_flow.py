from fastapi.testclient import TestClient


def _setup_day_game(
    client: TestClient,
    roles: list[str],
    vote_mode: str = "offline",
    reveal_on_end: bool = True,
):
    res = client.post(
        "/api/v1/rooms",
        json={
            "script_id": "trouble_brewing",
            "vote_mode": vote_mode,
            "reveal_on_end": reveal_on_end,
        },
    )
    code, st_token = res.json()["code"], res.json()["st_token"]
    players = []
    for i in range(1, len(roles) + 1):
        players.append(
            client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"}).json()
        )
    for idx, rid in enumerate(roles, start=1):
        client.post(
            f"/api/v1/rooms/{code}/actions",
            headers={"X-ST-Token": st_token},
            json={"action": "set_role", "payload": {"seat_num": idx, "role_id": rid}},
        )
    client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "deal"},
    )
    client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "start_night"},
    )
    client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "start_dawn"},
    )
    client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "announce_dawn"},
    )
    return code, st_token, players


def _st_act(client: TestClient, code: str, st_token: str, action: str, payload=None):
    r = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": action, "payload": payload or {}},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _st_state(client: TestClient, code: str, st_token: str):
    return client.get(f"/api/v1/rooms/{code}/state", headers={"X-ST-Token": st_token}).json()


def test_offline_voting_tie_ghost_vote_and_execution(client: TestClient):
    roles = ["virgin", "slayer", "saint", "scarlet_woman", "imp"]
    code, st_token, players = _setup_day_game(client, roles, vote_mode="offline")

    # Seat 2 (slayer) nominates seat 3 (saint) -> 3 yes votes puts seat 3 on the block
    _st_act(client, code, st_token, "nominate", {"nominator": 2, "nominee": 3})
    _st_act(client, code, st_token, "record_vote", {"yes_seats": [1, 2, 3]})
    st = _st_state(client, code, st_token)
    assert st["on_the_block_seat"] == 3
    assert st["on_the_block_votes"] == 3

    # Seat 1 nominates seat 4 -> 3 yes votes ties and clears on_the_block
    _st_act(client, code, st_token, "nominate", {"nominator": 1, "nominee": 4})
    _st_act(client, code, st_token, "record_vote", {"yes_seats": [1, 4, 5]})
    st2 = _st_state(client, code, st_token)
    assert st2["on_the_block_seat"] is None

    # Nominate seat 3 again and get 4 votes, then execute Saint -> Evil win suggestion
    _st_act(client, code, st_token, "nominate", {"nominator": 4, "nominee": 3})
    _st_act(client, code, st_token, "record_vote", {"yes_seats": [1, 2, 4, 5]})
    _st_act(client, code, st_token, "execute")
    st3 = _st_state(client, code, st_token)
    assert st3["seats"][2]["alive"] is False
    assert st3["executed_today_seat"] == 3
    assert st3["win_suggestion"]["winner"] == "evil"

    # Dead seat 3 votes once (consumes ghost vote), second vote rejected
    _st_act(client, code, st_token, "nominate", {"nominator": 5, "nominee": 2})
    _st_act(client, code, st_token, "record_vote", {"yes_seats": [3]})
    st4 = _st_state(client, code, st_token)
    assert st4["seats"][2]["ghost_vote_used"] is True
    _st_act(client, code, st_token, "nominate", {"nominator": 2, "nominee": 5})
    bad_vote = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "record_vote", "payload": {"yes_seats": [3]}},
    )
    assert bad_vote.status_code == 400


def test_phone_voting_flow(client: TestClient):
    roles = ["washerwoman", "empath", "soldier", "poisoner", "imp"]
    code, st_token, players = _setup_day_game(client, roles, vote_mode="phone")
    _st_act(client, code, st_token, "nominate", {"nominator": 1, "nominee": 4})

    # Players cast votes; when all 5 vote, tally auto-closes
    for idx, vote_val in enumerate([True, True, True, False, False]):
        r = client.post(
            f"/api/v1/rooms/{code}/actions",
            headers={"X-Player-Token": players[idx]["player_token"]},
            json={"action": "cast_vote", "payload": {"vote": vote_val}},
        )
        assert r.status_code == 200

    board = client.get(f"/api/v1/rooms/{code}/public").json()
    assert board["on_the_block_seat"] == 4
    assert board["on_the_block_votes"] == 3


def test_virgin_and_slayer_and_scarlet_woman_and_log_export(client: TestClient):
    roles = ["virgin", "slayer", "mayor", "scarlet_woman", "imp"]
    code, st_token, players = _setup_day_game(client, roles, vote_mode="offline")

    # Slayer (2) nominates Virgin (1) -> Virgin triggers alert
    _st_act(client, code, st_token, "nominate", {"nominator": 2, "nominee": 1})
    st = _st_state(client, code, st_token)
    assert any("贞洁者触发" in a for a in st["day_alerts"])

    # Slayer (2) shoots Imp (5) -> hit alert, then kill_seat(5) triggers Scarlet Woman (4) takeover because 5 alive!
    _st_act(client, code, st_token, "slayer_shot", {"shooter": 2, "target": 5})
    st2 = _st_state(client, code, st_token)
    assert any("猎手命中" in a for a in st2["day_alerts"])
    _st_act(client, code, st_token, "kill_seat", {"seat_num": 5})
    st3 = _st_state(client, code, st_token)
    assert st3["seats"][3]["role_id"] == "imp"
    assert st3["seats"][3]["original_role_id"] == "scarlet_woman"

    # Now 4 alive; executing the new Imp (4) gives Good win suggestion!
    _st_act(client, code, st_token, "execute", {"seat_num": 4})
    st4 = _st_state(client, code, st_token)
    assert st4["win_suggestion"]["winner"] == "good"

    # Before end_game, log export requires ST token
    unauth_log = client.get(f"/api/v1/rooms/{code}/log?format=text")
    assert unauth_log.status_code == 401
    auth_log = client.get(
        f"/api/v1/rooms/{code}/log?format=text", headers={"X-ST-Token": st_token}
    )
    assert auth_log.status_code == 200
    assert "血染钟楼复盘日志" in auth_log.text

    # End game with reveal_on_end=True -> board & public log become accessible
    _st_act(
        client,
        code,
        st_token,
        "end_game",
        {"winner": "good", "reason": "恶魔被处决，善良阵营获胜"},
    )
    pub_log = client.get(f"/api/v1/rooms/{code}/log?format=json")
    assert pub_log.status_code == 200
    assert len(pub_log.json()["logs"]) > 0
    board_end = client.get(f"/api/v1/rooms/{code}/public").json()
    assert board_end["reveal"] is not None
    assert len(board_end["reveal"]["seats"]) == 5


def test_mayor_3_alive_no_execution_and_hide_on_end(client: TestClient):
    roles = ["mayor", "soldier", "empath", "poisoner", "imp"]
    code, st_token, players = _setup_day_game(
        client, roles, vote_mode="offline", reveal_on_end=False
    )
    _st_act(client, code, st_token, "kill_seat", {"seat_num": 3})
    _st_act(client, code, st_token, "kill_seat", {"seat_num": 4})
    st = _st_state(client, code, st_token)
    assert st["win_suggestion"] is not None
    assert "镇长胜利" in st["win_suggestion"]["reason"]

    _st_act(client, code, st_token, "end_game", {"winner": "good", "reason": "镇长胜利"})
    board_end = client.get(f"/api/v1/rooms/{code}/public").json()
    assert "reveal" not in board_end
