import time
from pathlib import Path

from fastapi.testclient import TestClient

from botc_helper.config import Settings
from botc_helper.main import create_app
from botc_helper.models.script import RoleDef
from botc_helper.scripts.base import GenericRoleHandler, get_handler


def _setup_game(client: TestClient, roles: list[str], drunk_fake: str | None = None):
    res = client.post(
        "/api/v1/rooms",
        json={"script_id": "trouble_brewing", "vote_mode": "offline"},
    )
    code = res.json()["code"]
    st_token = res.json()["st_token"]
    players = []
    for i in range(1, len(roles) + 1):
        jr = client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"})
        players.append(jr.json())
    for idx, rid in enumerate(roles, start=1):
        client.post(
            f"/api/v1/rooms/{code}/actions",
            headers={"X-ST-Token": st_token},
            json={"action": "set_role", "payload": {"seat_num": idx, "role_id": rid}},
        )
    if drunk_fake:
        drunk_seat = roles.index("drunk") + 1
        client.post(
            f"/api/v1/rooms/{code}/actions",
            headers={"X-ST-Token": st_token},
            json={
                "action": "set_drunk_fake",
                "payload": {"seat_num": drunk_seat, "apparent_role_id": drunk_fake},
            },
        )
    client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "deal"},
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


def _player_state(client: TestClient, code: str, player_token: str):
    return client.get(
        f"/api/v1/rooms/{code}/state", headers={"X-Player-Token": player_token}
    ).json()


def test_first_night_vs_other_night_order_and_team_info(client: TestClient):
    # 6 players: NO minion/demon info on Night 1
    roles_6 = ["washerwoman", "empath", "soldier", "drunk", "poisoner", "imp"]
    code6, st6, _ = _setup_game(client, roles_6, drunk_fake="chef")
    _st_act(client, code6, st6, "start_night")
    q6 = _st_state(client, code6, st6)["night_queue"]
    ids6 = [s["role_id"] for s in q6]
    assert "__minion_info__" not in ids6
    assert "__demon_info__" not in ids6
    # Drunk (fake=chef) wakes in chef's slot with drunk highlight
    assert ids6 == ["poisoner", "washerwoman", "chef", "empath"]
    chef_step = next(s for s in q6 if s["role_id"] == "chef")
    assert any(h["type"] == "drunk" for h in chef_step["highlights"])

    # 7 players: HAS minion/demon info on Night 1
    roles_7 = ["washerwoman", "empath", "soldier", "mayor", "butler", "poisoner", "imp"]
    code7, st7, p7 = _setup_game(client, roles_7)
    _st_act(client, code7, st7, "start_night")
    q7 = _st_state(client, code7, st7)["night_queue"]
    ids7 = [s["role_id"] for s in q7]
    assert ids7[:2] == ["__minion_info__", "__demon_info__"]
    assert ids7[2:] == ["poisoner", "washerwoman", "empath", "butler"]

    # Send minion & demon info
    _st_act(client, code7, st7, "send_info", {"step_id": "__minion_info__"})
    _st_act(client, code7, st7, "send_info", {"step_id": "__demon_info__"})
    minion_view = _player_state(client, code7, p7[5]["player_token"])
    demon_view = _player_state(client, code7, p7[6]["player_token"])
    assert "恶魔是：7号" in minion_view["me"]["current_info"]["messages"][0]
    assert "你的爪牙：6号" in demon_view["me"]["current_info"]["messages"][0]

    # Dawn -> Day -> Night 2 skips first-night-only roles and team info
    _st_act(client, code7, st7, "start_dawn")
    _st_act(client, code7, st7, "set_pending_deaths", {"seats": [2]})  # empath dies
    # Before announce_dawn, board still sees seat 2 alive!
    board_dawn = client.get(f"/api/v1/rooms/{code7}/public").json()
    assert board_dawn["seats"][1]["alive"] is True

    _st_act(client, code7, st7, "announce_dawn")
    board_day = client.get(f"/api/v1/rooms/{code7}/public").json()
    assert board_day["seats"][1]["alive"] is False

    _st_act(client, code7, st7, "start_night")
    q7_n2 = _st_state(client, code7, st7)["night_queue"]
    ids7_n2 = [s["role_id"] for s in q7_n2]
    assert "__minion_info__" not in ids7_n2
    assert "washerwoman" not in ids7_n2
    assert "empath" not in ids7_n2  # dead seat skipped
    assert ids7_n2 == ["poisoner", "imp", "butler"]


def test_every_player_gets_choose_and_info_every_night(client: TestClient):
    roles = ["washerwoman", "soldier", "mayor", "poisoner", "imp"]
    code, st_token, players = _setup_game(client, roles)
    _st_act(client, code, st_token, "start_night")

    # Non-waking seats (soldier=2, mayor=3, imp=5 on night 1) get dummy choose immediately (delay=0)
    for idx in (1, 2, 4):
        pv = _player_state(client, code, players[idx]["player_token"])
        assert pv["me"]["current_choose"] is not None
        assert pv["me"]["current_choose"]["is_dummy"] is True
        r = client.post(
            f"/api/v1/rooms/{code}/actions",
            headers={"X-Player-Token": players[idx]["player_token"]},
            json={"action": "submit_choice", "payload": {"choices": [1]}},
        )
        assert r.status_code == 200
        pv_after = _player_state(client, code, players[idx]["player_token"])
        assert pv_after["me"]["current_info"] is not None
        assert "今晚你没有获得信息" in pv_after["me"]["current_info"]["messages"][0]

    # Waking seats (poisoner=4, washerwoman=1) get pushed by ST
    _st_act(client, code, st_token, "push_choose", {"step_id": "poisoner:4"})
    pv4 = _player_state(client, code, players[3]["player_token"])
    assert pv4["me"]["current_choose"]["is_dummy"] is False
    client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-Player-Token": players[3]["player_token"]},
        json={"action": "submit_choice", "payload": {"choices": [1]}},
    )
    _st_act(client, code, st_token, "confirm_choice", {"step_id": "poisoner:4"})
    _st_act(client, code, st_token, "send_info", {"step_id": "poisoner:4", "text": "今晚你没有获得信息。"})
    pv4_info = _player_state(client, code, players[3]["player_token"])
    assert pv4_info["me"]["current_info"] is not None

    # Info-only role (washerwoman=1) also receives dummy choose card when pushed
    _st_act(client, code, st_token, "push_choose", {"step_id": "washerwoman:1"})
    pv1 = _player_state(client, code, players[0]["player_token"])
    assert pv1["me"]["current_choose"] is not None
    client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-Player-Token": players[0]["player_token"]},
        json={"action": "submit_choice", "payload": {"choices": [2]}},
    )
    _st_act(client, code, st_token, "send_info", {"step_id": "washerwoman:1", "text": "1或2是士兵"})
    pv1_after = _player_state(client, code, players[0]["player_token"])
    assert pv1_after["me"]["current_info"]["messages"][0] == "1或2是士兵"


def test_generic_role_handler_fallback():
    custom_role = RoleDef(
        id="homebrew_oracle",
        name="自制先知",
        team="townsfolk",
        ability="每个夜晚得知一条提示。",
        first_night=True,
        other_night=True,
    )
    handler = get_handler(custom_role)
    assert isinstance(handler, GenericRoleHandler)


def test_delayed_dummy_tasks_cancelled_on_dawn(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        dummy_delay_min=0.05,
        dummy_delay_max=0.06,
        rate_limit_enabled=False,
    )
    app = create_app(settings)
    with TestClient(app) as c:
        roles = ["washerwoman", "soldier", "mayor", "poisoner", "imp"]
        code, st_token, players = _setup_game(c, roles)
        _st_act(c, code, st_token, "start_night")
        time.sleep(0.12)
        pv2 = _player_state(c, code, players[1]["player_token"])
        assert pv2["me"]["current_choose"] is not None
        _st_act(c, code, st_token, "start_dawn")
        pv2_dawn = _player_state(c, code, players[1]["player_token"])
        assert pv2_dawn["me"]["current_choose"] is None


def test_reroll_suggestion_and_undo(client: TestClient):
    # Undo on a brand-new room (empty stack) returns 400
    fresh = client.post("/api/v1/rooms", json={"script_id": "trouble_brewing"}).json()
    bad_undo = client.post(
        f"/api/v1/rooms/{fresh['code']}/actions",
        headers={"X-ST-Token": fresh["st_token"]},
        json={"action": "undo"},
    )
    assert bad_undo.status_code == 400

    roles = ["washerwoman", "empath", "soldier", "poisoner", "imp"]
    code, st_token, _ = _setup_game(client, roles)

    _st_act(client, code, st_token, "start_night")
    _st_act(client, code, st_token, "confirm_choice", {"step_id": "poisoner:4", "choices": [1]})
    _st_act(client, code, st_token, "send_info", {"step_id": "poisoner:4"})
    _st_act(client, code, st_token, "confirm_choice", {"step_id": "washerwoman:1"})
    st_before = _st_state(client, code, st_token)
    assert st_before["night_step_state"]["suggestion"] is not None
    _st_act(client, code, st_token, "reroll_suggestion", {"step_id": "washerwoman:1"})
    st_after = _st_state(client, code, st_token)
    assert st_after["night_step_state"]["suggestion"]["text"] != ""

    # Undo restores previous step state
    _st_act(client, code, st_token, "undo")
    st_undone = _st_state(client, code, st_token)
    assert st_undone["night_step_state"].get("confirmed") is not True
