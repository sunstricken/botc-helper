import random

from fastapi.testclient import TestClient

from botc_helper.config import PROJECT_ROOT
from botc_helper.engine.rules import NightContext
from botc_helper.models.room import Room, Seat
from botc_helper.scripts import get_handler, load_script


def _st_act(client: TestClient, code: str, st_token: str, action: str, payload=None):
    r = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": action, "payload": payload or {}},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_builtin_three_scripts_and_catalog(client: TestClient):
    res = client.get("/api/v1/scripts")
    assert res.status_code == 200
    by_id = {s["id"]: s for s in res.json()["scripts"]}
    assert by_id["trouble_brewing"]["role_count"] == 22
    assert by_id["bad_moon_rising"]["role_count"] == 25
    assert by_id["sects_and_violets"]["role_count"] == 25
    assert all(by_id[k]["builtin"] for k in ("trouble_brewing", "bad_moon_rising", "sects_and_violets"))

    cat = client.get("/api/v1/catalog").json()
    assert len(cat["travellers"]) >= 10
    assert len(cat["fabled"]) >= 8
    assert len(cat["loric"]) >= 3


def test_custom_mixed_script_jinx_detection_and_delete(client: TestClient):
    mixed = [
        {"id": "_meta", "name": "相克混搭测试"},
        "alchemist",
        "spy",
        "fang_gu",
        "scarlet_woman",
        "clockmaker",
        "grandmother",
    ]
    up = client.post("/api/v1/scripts?script_id=jinx_mix", json=mixed)
    assert up.status_code == 200, up.text
    assert up.json()["jinx_count"] >= 2

    # Create room and inspect jinxes
    rm = client.post("/api/v1/rooms", json={"script_id": "jinx_mix"}).json()
    pub = client.get(f"/api/v1/rooms/{rm['code']}/public").json()
    jinx_pairs = {(j["role1"], j["role2"]) for j in pub["script"]["jinxes"]}
    assert ("alchemist", "spy") in jinx_pairs
    assert ("fang_gu", "scarlet_woman") in jinx_pairs
    # First night order starts with team info
    assert pub["script"]["first_night_order"][:2] == ["__minion_info__", "__demon_info__"]

    # Built-in script delete rejected; custom script delete allowed
    assert client.delete("/api/v1/scripts/bad_moon_rising").status_code == 400
    assert client.delete("/api/v1/scripts/jinx_mix").status_code == 200
    assert client.delete("/api/v1/scripts/jinx_mix").status_code == 404


def test_alignment_decoupling_and_fabled_and_travellers(client: TestClient):
    rm = client.post("/api/v1/rooms", json={"script_id": "trouble_brewing"}).json()
    code, st_token = rm["code"], rm["st_token"]
    players = [
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"}).json()
        for i in range(1, 6)
    ]
    roles = ["empath", "soldier", "outsider_placeholder", "poisoner", "imp"]
    roles[2] = "recluse"
    for idx, rid in enumerate(roles, start=1):
        _st_act(client, code, st_token, "set_role", {"seat_num": idx, "role_id": rid})

    # Sentinel allows +/- 1 outsider on 5 players without warning
    _st_act(client, code, st_token, "toggle_fabled", {"role_id": "sentinel", "enabled": True})
    st_sent = client.get(f"/api/v1/rooms/{code}/state", headers={"X-ST-Token": st_token}).json()
    assert not any("阵营人数与推荐配比不一致" in w for w in st_sent["setup_warnings"])

    # Toymaker enables minion/demon info on 5-player game
    _st_act(client, code, st_token, "toggle_fabled", {"role_id": "toymaker", "enabled": True})
    _st_act(client, code, st_token, "set_alignment", {"seat_num": 2, "alignment": "evil"})
    _st_act(client, code, st_token, "deal")
    _st_act(client, code, st_token, "start_night")
    st_n = client.get(f"/api/v1/rooms/{code}/state", headers={"X-ST-Token": st_token}).json()
    assert "__minion_info__" in [s["role_id"] for s in st_n["night_queue"]]
    assert "__demon_info__" in [s["role_id"] for s in st_n["night_queue"]]

    # Add Traveller mid-game; public exposes role name but NOT alignment
    _st_act(client, code, st_token, "add_traveller", {"name": "阿旅", "role_id": "bureaucrat", "alignment": "evil"})
    pub = client.get(f"/api/v1/rooms/{code}/public").json()
    trav_pub = pub["seats"][5]
    assert trav_pub["is_traveller"] is True
    assert trav_pub["traveller_role_name"] == "官僚"
    assert "alignment" not in trav_pub

    # Advance to Day 1, exhaust dead player's ghost vote, then run exile vote
    _st_act(client, code, st_token, "start_dawn")
    _st_act(client, code, st_token, "announce_dawn")
    _st_act(client, code, st_token, "kill_seat", {"seat_num": 1})
    _st_act(client, code, st_token, "toggle_ghost_vote", {"seat_num": 1, "used": True})

    # Ferryman restores ghost votes
    _st_act(client, code, st_token, "toggle_fabled", {"role_id": "ferryman", "enabled": True})
    _st_act(client, code, st_token, "ferryman_restore_ghosts")
    st_f = client.get(f"/api/v1/rooms/{code}/state", headers={"X-ST-Token": st_token}).json()
    assert st_f["seats"][0]["ghost_vote_used"] is False

    # Exhaust ghost vote again and confirm dead player can still exile vote without spending it
    _st_act(client, code, st_token, "toggle_ghost_vote", {"seat_num": 1, "used": True})
    _st_act(client, code, st_token, "start_exile", {"seat_num": 6})
    _st_act(client, code, st_token, "cast_exile_vote", {"seat_num": 1, "vote": True})
    _st_act(client, code, st_token, "cast_exile_vote", {"seat_num": 2, "vote": True})
    _st_act(client, code, st_token, "cast_exile_vote", {"seat_num": 3, "vote": True})
    _st_act(client, code, st_token, "close_exile")
    st_ex = client.get(f"/api/v1/rooms/{code}/state", headers={"X-ST-Token": st_token}).json()
    assert st_ex["seats"][5]["alive"] is False
    assert st_ex["executed_today_seat"] is None

    # Remove traveller
    _st_act(client, code, st_token, "remove_traveller", {"seat_num": 6})
    assert len(client.get(f"/api/v1/rooms/{code}/public").json()["seats"]) == 5


def test_snv_core_handlers_and_alignment_override():
    snv = load_script("sects_and_violets", PROJECT_ROOT / "data" / "scripts")
    seats = [
        Seat(seat_num=1, name="P1", role_id="clockmaker"),
        Seat(seat_num=2, name="P2", role_id="oracle", alignment="evil"),
        Seat(seat_num=3, name="P3", role_id="flowergirl"),
        Seat(seat_num=4, name="P4", role_id="town_crier"),
        Seat(seat_num=5, name="P5", role_id="witch"),
        Seat(seat_num=6, name="P6", role_id="fang_gu"),
    ]
    seats[1].alive = False
    room = Room(
        code="SNV001",
        st_token_hash="h",
        phase="night",
        night_num=2,
        seats=seats,
        nominators_today=[5],
        day_nominations_history=[{"nominator": 5, "nominee": 3, "yes_seats": [6], "yes_count": 1, "threshold": 3, "passed": False}],
    )
    ctx = NightContext(room=room, script=snv, rng=random.Random(1))

    assert get_handler("clockmaker").suggest_info(ctx, seats[0], []).data["distance"] == 1
    assert get_handler("oracle").suggest_info(ctx, seats[1], []).data["count"] == 1
    assert get_handler("flowergirl").suggest_info(ctx, seats[2], []).data["voted"] is True
    assert get_handler("town_crier").suggest_info(ctx, seats[3], []).data["nominated"] is True
    assert get_handler("seamstress").suggest_info(ctx, seats[2], [2, 5]).data["same"] is True


def test_js_module_subimports_versioned(client: TestClient):
    res = client.get("/static/js/portal.js")
    assert res.status_code == 200
    assert "./common.js?v=" in res.text
    assert "./icons.js?v=" in res.text
