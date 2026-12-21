from fastapi.testclient import TestClient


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


def test_concurrent_uniform_night_choice_does_not_clobber_current_step(client: TestClient):
    res = client.post("/api/v1/rooms", json={"script_id": "trouble_brewing"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    players = [
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"}).json()
        for i in range(1, 6)
    ]
    roles = ["fortune_teller", "soldier", "butler", "poisoner", "imp"]
    for idx, rid in enumerate(roles, start=1):
        _st_act(client, code, st_token, "set_role", {"seat_num": idx, "role_id": rid})
    _st_act(client, code, st_token, "deal")
    _st_act(client, code, st_token, "start_night")

    # Push prompts for poisoner (current), fortune_teller, and butler
    _st_act(client, code, st_token, "push_choose", {"step_id": "fortune_teller:1"})
    _st_act(client, code, st_token, "push_choose", {"step_id": "butler:3"})
    _st_act(client, code, st_token, "push_choose", {"step_id": "poisoner:4"})

    st0 = _st_state(client, code, st_token)
    assert st0["night_queue"][st0["night_cursor"]]["step_id"] == "poisoner:4"
    assert st0["night_queue"][1]["choice_count"] == 2
    assert st0["night_queue"][0]["choice_count"] == 1

    # Later step (fortune_teller) submits FIRST -> must NOT overwrite poisoner's night_step_state
    r_ft = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-Player-Token": players[0]["player_token"]},
        json={"action": "submit_choice", "payload": {"choices": [2, 5]}},
    )
    assert r_ft.status_code == 200, r_ft.text

    st1 = _st_state(client, code, st_token)
    assert st1["night_step_state"]["step_id"] == "poisoner:4"
    assert st1["night_step_state"]["submitted"] is False
    assert st1["night_step_state"]["choices"] == []
    # Fortune teller's own prompt DOES record its choices
    assert st1["seats"][0]["current_choose"]["submitted"] is True
    assert st1["seats"][0]["current_choose"]["choices"] == [2, 5]


def test_dreamer_cannot_target_traveller(client: TestClient):
    res = client.post("/api/v1/rooms", json={"script_id": "sects_and_violets"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    players = [
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"}).json()
        for i in range(1, 6)
    ]
    roles = ["dreamer", "clockmaker", "sweetheart", "witch", "fang_gu"]
    for idx, rid in enumerate(roles, start=1):
        _st_act(client, code, st_token, "set_role", {"seat_num": idx, "role_id": rid})
    _st_act(client, code, st_token, "add_traveller", {"name": "旅人", "role_id": "bureaucrat", "alignment": "good"})
    _st_act(client, code, st_token, "deal")
    _st_act(client, code, st_token, "start_night")
    _st_act(client, code, st_token, "push_choose", {"step_id": "dreamer:1"})

    p1 = client.get(
        f"/api/v1/rooms/{code}/state",
        headers={"X-Player-Token": players[0]["player_token"]},
    ).json()
    assert p1["me"]["current_choose"]["allow_traveller"] is False

    bad = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-Player-Token": players[0]["player_token"]},
        json={"action": "submit_choice", "payload": {"choices": [6]}},
    )
    assert bad.status_code == 400
    assert "旅行者" in bad.json()["detail"]


def test_poison_persists_across_clear_single_round_and_expires_at_dusk(client: TestClient):
    res = client.post("/api/v1/rooms", json={"script_id": "trouble_brewing"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    for i in range(1, 6):
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"})
    for idx, rid in enumerate(["washerwoman", "empath", "soldier", "poisoner", "imp"], start=1):
        _st_act(client, code, st_token, "set_role", {"seat_num": idx, "role_id": rid})
    _st_act(client, code, st_token, "deal")
    _st_act(client, code, st_token, "start_night")
    _st_act(client, code, st_token, "confirm_choice", {"step_id": "poisoner:4", "choices": [2]})
    _st_act(client, code, st_token, "send_info", {"step_id": "poisoner:4"})

    # Clearing single-round tokens must NOT remove Poisoner's dusk-expiring poison
    _st_act(client, code, st_token, "clear_single_round_reminders")
    st1 = _st_state(client, code, st_token)
    assert any(r["label"] == "中毒" for r in st1["seats"][1]["reminders"])

    # Still poisoned through dawn into Day 1
    _st_act(client, code, st_token, "start_dawn")
    _st_act(client, code, st_token, "announce_dawn")
    st_day = _st_state(client, code, st_token)
    assert any(r["label"] == "中毒" for r in st_day["seats"][1]["reminders"])

    # Cleared at dusk when Night 2 begins
    _st_act(client, code, st_token, "start_night")
    st_n2 = _st_state(client, code, st_token)
    assert not any(r["label"] == "中毒" for r in st_n2["seats"][1]["reminders"])


def test_traveller_excluded_from_deal_min_and_removed_on_reset(client: TestClient):
    res = client.post("/api/v1/rooms", json={"script_id": "trouble_brewing"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    for i in range(1, 5):
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"})
    for idx, rid in enumerate(["washerwoman", "empath", "poisoner", "imp"], start=1):
        _st_act(client, code, st_token, "set_role", {"seat_num": idx, "role_id": rid})
    _st_act(client, code, st_token, "add_traveller", {"name": "旅人", "role_id": "bureaucrat", "alignment": "good"})

    # 4 standard + 1 traveller = 5 seats total, deal must still reject!
    bad_deal = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "deal"},
    )
    assert bad_deal.status_code == 400
    assert "标准玩家" in bad_deal.json()["detail"]

    # Add 5th standard player (seat 6) -> now reset removes traveller and renumbers 1..5
    _st_act(client, code, st_token, "add_seat", {"name": "P5"})
    _st_act(client, code, st_token, "reset_game")
    st = _st_state(client, code, st_token)
    assert len(st["seats"]) == 5
    assert all(not s["is_traveller"] for s in st["seats"])
    assert [s["seat_num"] for s in st["seats"]] == [1, 2, 3, 4, 5]


def test_dawn_demon_death_triggers_scarlet_woman_takeover(client: TestClient):
    res = client.post("/api/v1/rooms", json={"script_id": "trouble_brewing"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    for i in range(1, 6):
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"})
    for idx, rid in enumerate(["washerwoman", "empath", "soldier", "scarlet_woman", "imp"], start=1):
        _st_act(client, code, st_token, "set_role", {"seat_num": idx, "role_id": rid})
    _st_act(client, code, st_token, "deal")
    _st_act(client, code, st_token, "start_night")
    _st_act(client, code, st_token, "start_dawn")
    _st_act(client, code, st_token, "set_pending_deaths", {"seats": [5]})
    _st_act(client, code, st_token, "announce_dawn")

    st = _st_state(client, code, st_token)
    assert st["seats"][4]["alive"] is False
    assert st["seats"][3]["role_id"] == "imp"
    assert st["seats"][3]["original_role_id"] == "scarlet_woman"
    assert st["win_suggestion"] is None
