import random

from fastapi.testclient import TestClient

from botc_helper.config import PROJECT_ROOT
from botc_helper.engine.rules import NightContext, check_win_suggestion
from botc_helper.models.room import Reminder, Room, Seat
from botc_helper.scripts import get_handler, load_script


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


def test_lunatic_perceived_demon_and_no_real_kill(client: TestClient):
    res = client.post("/api/v1/rooms", json={"script_id": "bad_moon_rising"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    players = [
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"}).json()
        for i in range(1, 6)
    ]
    roles = ["lunatic", "sailor", "grandmother", "godfather", "pukka"]
    for idx, rid in enumerate(roles, start=1):
        _st_act(client, code, st_token, "set_role", {"seat_num": idx, "role_id": rid})
    _st_act(client, code, st_token, "set_apparent_role", {"seat_num": 1, "apparent_role_id": "shabaloth"})
    _st_act(client, code, st_token, "deal")

    p1 = client.get(
        f"/api/v1/rooms/{code}/state",
        headers={"X-Player-Token": players[0]["player_token"]},
    ).json()
    # Lunatic sees apparent demon (Shabaloth), never "lunatic"
    assert p1["me"]["assigned_role"]["id"] == "shabaloth"
    assert p1["me"]["assigned_role"]["team"] == "demon"
    assert p1["me"]["alignment"] == "evil"

    _st_act(client, code, st_token, "start_night")
    _st_act(client, code, st_token, "start_dawn")
    _st_act(client, code, st_token, "announce_dawn")
    _st_act(client, code, st_token, "start_night")

    st_n2 = _st_state(client, code, st_token)
    lun_step = next(s for s in st_n2["night_queue"] if s["role_id"] == "lunatic")
    assert lun_step["choice_count"] == 2
    _st_act(client, code, st_token, "confirm_choice", {"step_id": lun_step["step_id"], "choices": [2, 3]})
    st_after = _st_state(client, code, st_token)
    # Lunatic picks do NOT cause real deaths
    assert st_after["pending_deaths"] == []
    assert any(r["label"] == "攻击" for r in st_after["seats"][1]["reminders"])


def test_marionette_isolation_and_vortox_rules(client: TestClient):
    mixed = [
        {"id": "_meta", "name": "木偶涡流测试"},
        "marionette",
        "clockmaker",
        "dreamer",
        "chef",
        "empath",
        "poisoner",
        "vortox",
    ]
    up = client.post("/api/v1/scripts?script_id=mar_vortox", json=mixed)
    assert up.status_code == 200, up.text

    res = client.post("/api/v1/rooms", json={"script_id": "mar_vortox"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    players = [
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"}).json()
        for i in range(1, 8)
    ]
    roles = ["vortox", "marionette", "clockmaker", "dreamer", "empath", "chef", "poisoner"]
    for idx, rid in enumerate(roles, start=1):
        _st_act(client, code, st_token, "set_role", {"seat_num": idx, "role_id": rid})
    _st_act(client, code, st_token, "set_apparent_role", {"seat_num": 2, "apparent_role_id": "chef"})
    _st_act(client, code, st_token, "deal")

    # Marionette sees fake good role, never real minion identity
    p2 = client.get(
        f"/api/v1/rooms/{code}/state",
        headers={"X-Player-Token": players[1]["player_token"]},
    ).json()
    assert p2["me"]["assigned_role"]["id"] == "chef"
    assert p2["me"]["alignment"] == "good"

    _st_act(client, code, st_token, "start_night")
    st_n = _st_state(client, code, st_token)
    minion_step = next(s for s in st_n["night_queue"] if s["kind"] == "minion_info")
    # Marionette is EXCLUDED from minion info
    assert 2 not in minion_step["seat_nums"]
    assert 7 in minion_step["seat_nums"]

    # Vortox active forces Townsfolk suggestion reliable=False
    cm_step = next(s for s in st_n["night_queue"] if s["role_id"] == "clockmaker")
    assert any("涡流" in h["text"] for h in cm_step["highlights"])
    _st_act(client, code, st_token, "confirm_choice", {"step_id": cm_step["step_id"]})
    st_cm = _st_state(client, code, st_token)
    assert st_cm["night_step_state"]["suggestion"]["reliable"] is False

    # Move to Day 1 and attempt Night 2 with no execution -> Vortox evil win suggestion!
    _st_act(client, code, st_token, "start_dawn")
    _st_act(client, code, st_token, "announce_dawn")
    _st_act(client, code, st_token, "start_night")
    st_dusk = _st_state(client, code, st_token)
    assert st_dusk["phase"] == "day"
    assert st_dusk["win_suggestion"]["winner"] == "evil"
    assert "涡流" in st_dusk["win_suggestion"]["reason"]

    client.delete("/api/v1/scripts/mar_vortox")


def test_zombuul_fake_death_and_evil_twin_win_blocking():
    bmr = load_script("bad_moon_rising", PROJECT_ROOT / "data" / "scripts")
    z_seat = Seat(
        seat_num=5,
        name="Z",
        role_id="zombuul",
        alive=False,
        reminders=[Reminder(id="z1", role_id="zombuul", label="假死")],
    )
    seats = [Seat(seat_num=i, name=f"P{i}", role_id="sailor") for i in range(1, 5)] + [z_seat]
    room = Room(code="ZMB001", st_token_hash="h", phase="day", day_num=2, seats=seats)
    # Fake-dead Zombuul still counts as living demon -> NO good win suggestion
    assert check_win_suggestion(room, bmr) is None

    snv = load_script("sects_and_violets", PROJECT_ROOT / "data" / "scripts")
    et_seats = [
        Seat(seat_num=1, name="P1", role_id="clockmaker", reminders=[Reminder(id="t1", role_id="evil_twin", label="双子")]),
        Seat(seat_num=2, name="P2", role_id="evil_twin"),
        Seat(seat_num=3, name="P3", role_id="dreamer"),
        Seat(seat_num=4, name="P4", role_id="oracle"),
        Seat(seat_num=5, name="P5", role_id="fang_gu", alive=False),
    ]
    et_room = Room(code="EVT001", st_token_hash="h", phase="day", day_num=2, seats=et_seats)
    # Good cannot win while Evil Twin pair is alive
    assert check_win_suggestion(et_room, snv) is None
    # Executing good twin hands evil the win
    et_room.executed_today_seat = 1
    win = check_win_suggestion(et_room, snv)
    assert win is not None and win["winner"] == "evil"


def test_witch_curse_and_fang_gu_single_jump(client: TestClient):
    res = client.post("/api/v1/rooms", json={"script_id": "sects_and_violets"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    for i in range(1, 6):
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"})
    roles = ["dreamer", "sweetheart", "klutz", "witch", "fang_gu"]
    for idx, rid in enumerate(roles, start=1):
        _st_act(client, code, st_token, "set_role", {"seat_num": idx, "role_id": rid})
    _st_act(client, code, st_token, "deal")
    _st_act(client, code, st_token, "start_night")
    _st_act(client, code, st_token, "confirm_choice", {"step_id": "witch:4", "choices": [1]})
    _st_act(client, code, st_token, "send_info", {"step_id": "witch:4"})
    _st_act(client, code, st_token, "start_dawn")
    _st_act(client, code, st_token, "announce_dawn")

    # Seat 1 is cursed -> nominating triggers witch_cursed_seat
    _st_act(client, code, st_token, "nominate", {"nominator": 1, "nominee": 2})
    st_day = _st_state(client, code, st_token)
    assert st_day["active_nomination"]["witch_cursed_seat"] == 1
    assert any("女巫诅咒触发" in a for a in st_day["day_alerts"])

    # Night 2: Fang Gu jumps to Outsider (2) ONCE -> seat 2 becomes evil fang_gu with 已转化
    _st_act(client, code, st_token, "start_night")
    _st_act(client, code, st_token, "confirm_choice", {"step_id": "fang_gu:5", "choices": [2]})
    st_fg = _st_state(client, code, st_token)
    assert st_fg["seats"][1]["role_id"] == "fang_gu"
    assert st_fg["seats"][1]["alignment"] == "evil"
    assert any(r["label"] == "已转化" for r in st_fg["seats"][1]["reminders"])
    assert 5 in st_fg["pending_deaths"]

    # Night 3: Second Outsider (3) killed normally, NO second jump
    _st_act(client, code, st_token, "start_dawn")
    _st_act(client, code, st_token, "announce_dawn")
    _st_act(client, code, st_token, "start_night")
    _st_act(client, code, st_token, "confirm_choice", {"step_id": "fang_gu:2", "choices": [3]})
    st_fg2 = _st_state(client, code, st_token)
    assert st_fg2["seats"][2]["role_id"] == "klutz"
    assert 3 in st_fg2["pending_deaths"]


def test_chambermaid_uses_actual_queue_and_clockmaker_counts_traveller():
    bmr = load_script("bad_moon_rising", PROJECT_ROOT / "data" / "scripts")
    seats = [
        Seat(seat_num=1, name="P1", role_id="chambermaid"),
        Seat(seat_num=2, name="P2", role_id="sailor"),
        Seat(seat_num=3, name="P3", role_id="grandmother", alive=False),
        Seat(seat_num=4, name="P4", role_id="godfather"),
        Seat(seat_num=5, name="P5", role_id="pukka"),
    ]
    room = Room(
        code="CHM001",
        st_token_hash="h",
        phase="night",
        night_num=1,
        seats=seats,
        night_queue=[
            {"step_id": "sailor:2", "kind": "role", "role_id": "sailor", "seat_num": 2},
            {"step_id": "chambermaid:1", "kind": "role", "role_id": "chambermaid", "seat_num": 1},
        ],
    )
    ctx = NightContext(room=room, script=bmr, rng=random.Random(1))
    # Seat 3 (grandmother) is NOT in night_queue -> only seat 2 counts (1)
    assert get_handler("chambermaid").suggest_info(ctx, seats[0], [2, 3]).data["count"] == 1

    snv = load_script("sects_and_violets", PROJECT_ROOT / "data" / "scripts")
    cm_seats = [
        Seat(seat_num=1, name="P1", role_id="clockmaker"),
        Seat(seat_num=2, name="P2", role_id="fang_gu"),
        Seat(seat_num=3, name="T", role_id="bureaucrat", is_traveller=True, alignment="evil"),
        Seat(seat_num=4, name="P4", role_id="witch"),
        Seat(seat_num=5, name="P5", role_id="dreamer"),
    ]
    cm_room = Room(code="CLK001", st_token_hash="h", phase="night", night_num=1, seats=cm_seats)
    cm_ctx = NightContext(room=cm_room, script=snv, rng=random.Random(1))
    # Traveller sits between Demon (2) and Minion (4) -> distance is 2 (traveller counts as step, not minion)
    assert get_handler("clockmaker").suggest_info(cm_ctx, cm_seats[0], []).data["distance"] == 2
