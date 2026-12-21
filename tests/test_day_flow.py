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

    # Duplicate nomination rejected by default
    dup_nom = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "nominate", "payload": {"nominator": 4, "nominee": 3}},
    )
    assert dup_nom.status_code == 400

    # Force-nominate seat 3 again and get 4 votes, then execute Saint -> Evil win suggestion
    _st_act(client, code, st_token, "nominate", {"nominator": 4, "nominee": 3, "force": True})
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
    _st_act(client, code, st_token, "nominate", {"nominator": 2, "nominee": 5, "force": True})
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
    # During day, Mayor win must NOT fire prematurely
    st_day = _st_state(client, code, st_token)
    assert st_day["win_suggestion"] is None

    # At dusk (attempting start_night without force), Mayor win suggestion fires and keeps phase=day
    _st_act(client, code, st_token, "start_night")
    st_dusk = _st_state(client, code, st_token)
    assert st_dusk["phase"] == "day"
    assert st_dusk["win_suggestion"] is not None
    assert "镇长胜利" in st_dusk["win_suggestion"]["reason"]

    _st_act(client, code, st_token, "end_game", {"winner": "good", "reason": "镇长胜利"})
    board_end = client.get(f"/api/v1/rooms/{code}/public").json()
    assert "reveal" not in board_end


def test_dawn_round_label_not_day_zero(client: TestClient):
    roles = ["washerwoman", "empath", "soldier", "poisoner", "imp"]
    res = client.post("/api/v1/rooms", json={"script_id": "trouble_brewing"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    for i in range(1, 6):
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"})
    for idx, rid in enumerate(roles, start=1):
        _st_act(client, code, st_token, "set_role", {"seat_num": idx, "role_id": rid})
    _st_act(client, code, st_token, "deal")
    _st_act(client, code, st_token, "start_night")
    _st_act(client, code, st_token, "start_dawn")
    st = _st_state(client, code, st_token)
    dawn_logs = [l["round_label"] for l in st["logs"] if "黎明" in l["text"]]
    assert dawn_logs[-1] == "第 1 天·黎明"
    assert not any("第 0 天" in l["round_label"] for l in st["logs"])


def test_dead_virgin_and_alive_virgin_stops_vote(client: TestClient):
    roles = ["virgin", "slayer", "mayor", "poisoner", "imp"]
    code, st_token, _ = _setup_day_game(client, roles, vote_mode="phone")
    # Alive Virgin nominated by Townsfolk (Slayer) closes nomination immediately (no vote opened)
    _st_act(client, code, st_token, "nominate", {"nominator": 2, "nominee": 1})
    st = _st_state(client, code, st_token)
    assert st["active_nomination"]["open"] is False
    assert st["active_nomination"]["closed"] is True
    assert st["active_nomination"]["virgin_triggered_seat"] == 2
    assert any("贞洁者触发" in a for a in st["day_alerts"])

    # Dead Virgin must NOT trigger or consume ability
    roles2 = ["virgin", "slayer", "mayor", "poisoner", "imp"]
    code2, st2, _ = _setup_day_game(client, roles2, vote_mode="phone")
    _st_act(client, code2, st2, "kill_seat", {"seat_num": 1})
    _st_act(client, code2, st2, "nominate", {"nominator": 2, "nominee": 1})
    st_dead = _st_state(client, code2, st2)
    assert st_dead["active_nomination"]["open"] is True
    assert not any("贞洁者触发" in a for a in st_dead["day_alerts"])
    assert not any(r["label"] == "已用技能" for r in st_dead["seats"][0]["reminders"])


def test_non_slayer_and_dead_slayer_shot(client: TestClient):
    roles = ["soldier", "slayer", "mayor", "poisoner", "imp"]
    code, st_token, _ = _setup_day_game(client, roles, vote_mode="offline")

    # Non-slayer bluff shot must NOT attach 已用技能
    _st_act(client, code, st_token, "slayer_shot", {"shooter": 1, "target": 5})
    st = _st_state(client, code, st_token)
    assert not any(r["label"] == "已用技能" for r in st["seats"][0]["reminders"])

    # Dead Slayer shooting Imp must NOT hit
    _st_act(client, code, st_token, "kill_seat", {"seat_num": 2})
    _st_act(client, code, st_token, "slayer_shot", {"shooter": 2, "target": 5})
    st2 = _st_state(client, code, st_token)
    assert any("已死亡" in a for a in st2["day_alerts"])
    assert not any("猎手命中" in a for a in st2["day_alerts"])


def test_scarlet_woman_night_notification_and_poisoner_death_cleanup(client: TestClient):
    roles = ["washerwoman", "empath", "soldier", "scarlet_woman", "poisoner", "imp"]
    code, st_token, players = _setup_day_game(client, roles, vote_mode="offline")

    # Add poison token sourced by Poisoner (seat 5) on seat 2, then kill Poisoner
    # Setup via direct state helper: go night -> poison seat 2 -> dawn -> day -> execute seat 5
    _st_act(client, code, st_token, "start_night")
    _st_act(client, code, st_token, "confirm_choice", {"step_id": "poisoner:5", "choices": [2]})
    _st_act(client, code, st_token, "send_info", {"step_id": "poisoner:5"})
    _st_act(client, code, st_token, "start_dawn")
    _st_act(client, code, st_token, "announce_dawn")
    st_p = _st_state(client, code, st_token)
    assert any(r["label"] == "中毒" for r in st_p["seats"][1]["reminders"])

    _st_act(client, code, st_token, "kill_seat", {"seat_num": 5})
    st_p2 = _st_state(client, code, st_token)
    assert not any(r["label"] == "中毒" for r in st_p2["seats"][1]["reminders"])

    # Kill Imp (6) with 5 alive -> SW (4) becomes Imp, NOT notified in daytime, woken in next night
    _st_act(client, code, st_token, "kill_seat", {"seat_num": 6})
    st_sw = _st_state(client, code, st_token)
    assert st_sw["seats"][3]["role_id"] == "imp"
    sw_day_view = client.get(
        f"/api/v1/rooms/{code}/state",
        headers={"X-Player-Token": players[3]["player_token"]},
    ).json()
    assert sw_day_view["me"]["current_info"] is None

    _st_act(client, code, st_token, "start_night")
    st_n = _st_state(client, code, st_token)
    sw_step = next((s for s in st_n["night_queue"] if s["role_id"] == "scarlet_woman"), None)
    assert sw_step is not None
    assert sw_step["seat_num"] == 4
    _st_act(client, code, st_token, "send_info", {"step_id": sw_step["step_id"]})
    sw_night_view = client.get(
        f"/api/v1/rooms/{code}/state",
        headers={"X-Player-Token": players[3]["player_token"]},
    ).json()
    assert "红唇女郎" in sw_night_view["me"]["current_info"]["messages"][0]


def test_vote_order_proxy_vote_history_butler_and_timer(client: TestClient):
    roles = ["washerwoman", "butler", "soldier", "poisoner", "imp"]
    code, st_token, players = _setup_day_game(client, roles, vote_mode="phone")

    # Assign Butler (seat 2) master = seat 1
    _st_act(client, code, st_token, "add_reminder", {"seat_num": 2, "role_id": "custom", "label": "placeholder"})
    _st_act(client, code, st_token, "add_reminder", {"seat_num": 1, "role_id": "butler", "label": "主人"})

    # Check butler_master visibility
    st = _st_state(client, code, st_token)
    assert st["butler_master"] == {"butler_seat": 2, "master_seat": 1}
    p2 = client.get(f"/api/v1/rooms/{code}/state", headers={"X-Player-Token": players[1]["player_token"]}).json()
    p3 = client.get(f"/api/v1/rooms/{code}/state", headers={"X-Player-Token": players[2]["player_token"]}).json()
    assert p2["me"]["my_master_seat"] == 1
    assert p3["me"]["my_master_seat"] is None

    # Public script exposes night order
    pub = client.get(f"/api/v1/rooms/{code}/public").json()
    assert len(pub["script"]["first_night_order"]) > 0
    assert len(pub["script"]["other_night_order"]) > 0

    # Nominate seat 3 -> clockwise vote_order starts at seat 4, ends at seat 3
    _st_act(client, code, st_token, "nominate", {"nominator": 1, "nominee": 3})
    pub_nom = client.get(f"/api/v1/rooms/{code}/public").json()
    assert pub_nom["active_nomination"]["vote_order"] == [4, 5, 1, 2, 3]

    # ST proxy vote in phone mode
    _st_act(client, code, st_token, "cast_vote", {"seat_num": 1, "vote": True})
    _st_act(client, code, st_token, "cast_vote", {"seat_num": 4, "vote": True})
    _st_act(client, code, st_token, "cast_vote", {"seat_num": 5, "vote": True})
    _st_act(client, code, st_token, "close_vote")
    pub_after = client.get(f"/api/v1/rooms/{code}/public").json()
    assert len(pub_after["day_nominations_history"]) == 1
    assert pub_after["day_nominations_history"][0]["passed"] is True
    assert pub_after["day_nominations_history"][0]["yes_count"] == 3

    # Timer set and clear
    _st_act(client, code, st_token, "set_timer", {"seconds": 180, "label": "私聊讨论"})
    pub_t = client.get(f"/api/v1/rooms/{code}/public").json()
    assert pub_t["timer_ends_at"] is not None
    assert pub_t["timer_label"] == "私聊讨论"
    _st_act(client, code, st_token, "set_timer", {"seconds": 0})
    pub_t0 = client.get(f"/api/v1/rooms/{code}/public").json()
    assert pub_t0["timer_ends_at"] is None
