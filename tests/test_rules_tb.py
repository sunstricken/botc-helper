import random
from pathlib import Path

from fastapi.testclient import TestClient

from botc_helper.config import PROJECT_ROOT
from botc_helper.engine.night import apply_decision_for_step, build_night_queue
from botc_helper.engine.rules import NightContext, scarlet_woman_successor
from botc_helper.models.room import Reminder, Room, Seat
from botc_helper.scripts import GenericRoleHandler, get_handler, load_script


def _tb_script():
    return load_script("trouble_brewing", PROJECT_ROOT / "data" / "scripts")


def _make_room(roles: list[str], night_num: int = 1, red_herring_seat: int | None = None) -> Room:
    seats = [
        Seat(seat_num=i, name=f"玩家{i}", role_id=rid, original_role_id=rid)
        for i, rid in enumerate(roles, start=1)
    ]
    return Room(
        code="TEST01",
        st_token_hash="h",
        phase="night",
        night_num=night_num,
        seats=seats,
        red_herring_seat=red_herring_seat,
    )


def test_all_22_tb_roles_registered():
    script = _tb_script()
    assert len(script.roles) == 22
    for role in script.roles:
        h = get_handler(role)
        assert not isinstance(h, GenericRoleHandler), f"{role.id} fell back to GenericRoleHandler"


def test_drunk_and_poisoned_suggestions_and_cleanup(client: TestClient):
    script = _tb_script()
    room = _make_room(["drunk", "empath", "chef", "poisoner", "imp"], night_num=1)
    room.seats[0].apparent_role_id = "empath"
    ctx = NightContext(room=room, script=script, rng=random.Random(1))

    # Drunk thinking they are Empath: neighbor 2 is good, neighbor 5 is evil -> true=1, reliable=False
    drunk_sug = get_handler("empath").suggest_info(ctx, room.seats[0], [])
    assert drunk_sug.reliable is False
    assert drunk_sug.false_text is not None
    assert "1 名邪恶玩家" in drunk_sug.text
    assert "1 名邪恶玩家" not in drunk_sug.false_text

    # Poisoned Chef: poisoner (4) + imp (5) are adjacent evil -> 1 pair, reliable=False
    room.seats[2].reminders.append(
        Reminder(id="p1", role_id="poisoner", label="中毒", single_round=True, source_seat=4)
    )
    chef_sug = get_handler("chef").suggest_info(ctx, room.seats[2], [])
    assert chef_sug.reliable is False
    assert chef_sug.data["count"] == 1
    assert chef_sug.false_text is not None
    assert "1 对" not in chef_sug.false_text

    # Test single-round poison cleanup via API
    res = client.post("/api/v1/rooms", json={"script_id": "trouble_brewing"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    for i in range(1, 6):
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"})
    client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={
            "action": "add_reminder",
            "payload": {"seat_num": 1, "role_id": "poisoner", "label": "中毒", "single_round": True},
        },
    )
    st1 = client.get(f"/api/v1/rooms/{code}/state", headers={"X-ST-Token": st_token}).json()
    assert len(st1["single_round_reminders"]) == 1
    client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "clear_single_round_reminders"},
    )
    st2 = client.get(f"/api/v1/rooms/{code}/state", headers={"X-ST-Token": st_token}).json()
    assert len(st2["single_round_reminders"]) == 0


def test_monk_protection_poisoned_monk_and_soldier():
    script = _tb_script()
    room = _make_room(["monk", "soldier", "mayor", "poisoner", "imp"], night_num=2)
    ctx = NightContext(room=room, script=script)

    # Monk protects seat 3 (mayor)
    monk_eff = get_handler("monk").apply_decision(ctx, room.seats[0], [3])
    assert monk_eff.add_reminders == [(3, "monk", "被保护", True)]
    room.seats[2].reminders.append(
        Reminder(id="m1", role_id="monk", label="被保护", single_round=True, source_seat=1)
    )

    # Imp targets protected Mayor -> no death
    imp_eff1 = get_handler("imp").apply_decision(ctx, room.seats[4], [3])
    assert imp_eff1.pending_deaths == []
    assert any("受僧侣保护" in n for n in imp_eff1.notes)

    # If Monk is poisoned -> protection fails!
    room.seats[0].reminders.append(
        Reminder(id="p1", role_id="poisoner", label="中毒", single_round=True, source_seat=4)
    )
    imp_eff2 = get_handler("imp").apply_decision(ctx, room.seats[4], [3])
    assert imp_eff2.pending_deaths == [3]
    assert any("镇长" in n for n in imp_eff2.notes)

    # Imp targets Soldier -> immune
    imp_eff3 = get_handler("imp").apply_decision(ctx, room.seats[4], [2])
    assert imp_eff3.pending_deaths == []
    assert any("士兵" in n for n in imp_eff3.notes)


def test_fortune_teller_red_herring_and_recluse():
    script = _tb_script()
    room = _make_room(
        ["fortune_teller", "washerwoman", "recluse", "poisoner", "imp"],
        night_num=1,
        red_herring_seat=2,
    )
    ctx = NightContext(room=room, script=script)
    ft = room.seats[0]

    # Pick red herring (2) and washerwoman/self (1) -> YES
    sug_rh = get_handler("fortune_teller").suggest_info(ctx, ft, [1, 2])
    assert sug_rh.data["result"] is True
    assert "有恶魔（是）" in sug_rh.text

    # Pick self (1) and recluse (3) -> default NO, can misregister YES
    sug_rec = get_handler("fortune_teller").suggest_info(ctx, ft, [1, 3])
    assert sug_rec.data["result"] is False
    assert sug_rec.can_misregister is True
    assert sug_rec.alt_text is not None and "是" in sug_rec.alt_text


def test_imp_starpass_and_no_duplicate_night_step():
    script = _tb_script()
    room = _make_room(
        ["washerwoman", "empath", "scarlet_woman", "baron", "imp"], night_num=2
    )
    queue = build_night_queue(room, script)
    imp_step = next(s for s in queue if s["role_id"] == "imp")
    assert imp_step["seat_num"] == 5

    # Imp kills self -> Scarlet Woman (seat 3) becomes Imp
    eff = apply_decision_for_step(room, script, imp_step, [5])
    assert room.pending_deaths == [5]
    assert room.seats[2].role_id == "imp"
    assert room.seats[2].original_role_id == "scarlet_woman"
    assert room.seats[2].current_info is not None
    assert "小恶魔" in room.seats[2].current_info.messages[0]
    assert len(eff.role_changes) == 1

    # Recomputing queue must NOT add a second imp step for seat 3 this night!
    new_queue = build_night_queue(room, script)
    imp_steps = [s for s in new_queue if s["role_id"] == "imp"]
    assert len(imp_steps) == 1
    assert imp_steps[0]["step_id"] == "imp:5"


def test_scarlet_woman_alive_threshold():
    script = _tb_script()
    room = _make_room(["washerwoman", "empath", "soldier", "scarlet_woman", "imp"])
    assert scarlet_woman_successor(room, script, alive_before=5) is room.seats[3]
    assert scarlet_woman_successor(room, script, alive_before=4) is None


def test_undertaker_and_ravenkeeper_dynamic_wake():
    script = _tb_script()
    # Night 1: Undertaker does NOT wake
    r1 = _make_room(["undertaker", "ravenkeeper", "soldier", "poisoner", "imp"], night_num=1)
    q1 = build_night_queue(r1, script)
    assert not any(s["role_id"] == "undertaker" for s in q1)

    # Night 2 with execution today: Undertaker wakes; Ravenkeeper wakes dynamically after Imp kills them
    r2 = _make_room(["undertaker", "ravenkeeper", "soldier", "poisoner", "imp"], night_num=2)
    r2.seats[2].alive = False
    r2.executed_today_seat = 3  # Soldier was executed today
    q2 = build_night_queue(r2, script)
    assert any(s["role_id"] == "undertaker" for s in q2)
    assert not any(s["role_id"] == "ravenkeeper" for s in q2)

    imp_step = next(s for s in q2 if s["role_id"] == "imp")
    apply_decision_for_step(r2, script, imp_step, [2])  # Kill Ravenkeeper (seat 2)
    q2_after = build_night_queue(r2, script)
    assert any(s["role_id"] == "ravenkeeper" and s["seat_num"] == 2 for s in q2_after)

    ctx2 = NightContext(room=r2, script=script)
    rk_sug = get_handler("ravenkeeper").suggest_info(ctx2, r2.seats[1], [5])
    assert "小恶魔" in rk_sug.text
    ut_sug = get_handler("undertaker").suggest_info(ctx2, r2.seats[0], [])
    assert "士兵" in ut_sug.text


def test_chef_and_empath_counting_with_dead_neighbors():
    script = _tb_script()
    # Circle: 1:chef(alive), 2:empath(alive), 3:soldier(DEAD), 4:poisoner(alive), 5:imp(alive), 6:baron(DEAD)
    room = _make_room(
        ["chef", "empath", "soldier", "poisoner", "imp", "baron"], night_num=2
    )
    room.seats[2].alive = False
    room.seats[5].alive = False
    ctx = NightContext(room=room, script=script)

    # Chef counts ALL seats in circle (4-5 and 5-6 -> 2 pairs!)
    chef_sug = get_handler("chef").suggest_info(ctx, room.seats[0], [])
    assert chef_sug.data["count"] == 2

    # Empath (seat 2) alive neighbors: left is seat 1 (chef, good), right skips dead seat 3 -> seat 4 (poisoner, evil) -> 1 evil
    empath_sug = get_handler("empath").suggest_info(ctx, room.seats[1], [])
    assert empath_sug.data["count"] == 1


def test_spy_grimoire_snapshot():
    script = _tb_script()
    room = _make_room(["washerwoman", "drunk", "soldier", "spy", "imp"], night_num=1)
    room.seats[1].apparent_role_id = "chef"
    ctx = NightContext(room=room, script=script)
    sug = get_handler("spy").suggest_info(ctx, room.seats[3], [])
    assert sug.grimoire_snapshot is not None
    assert len(sug.grimoire_snapshot) == 5
    assert "酒鬼" in sug.grimoire_snapshot[1]["role_name"]
    assert "alive" in sug.grimoire_snapshot[0]
    assert "ghost_vote_used" in sug.grimoire_snapshot[0]


def test_mayor_bounce_wakes_ravenkeeper(client: TestClient):
    res = client.post("/api/v1/rooms", json={"script_id": "trouble_brewing"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    roles = ["mayor", "ravenkeeper", "soldier", "poisoner", "imp"]
    for i in range(1, 6):
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"})
    for idx, rid in enumerate(roles, start=1):
        client.post(
            f"/api/v1/rooms/{code}/actions",
            headers={"X-ST-Token": st_token},
            json={"action": "set_role", "payload": {"seat_num": idx, "role_id": rid}},
        )
    client.post(f"/api/v1/rooms/{code}/actions", headers={"X-ST-Token": st_token}, json={"action": "deal"})
    # Fast-forward to Night 2
    for act in ("start_night", "start_dawn", "announce_dawn", "start_night"):
        client.post(f"/api/v1/rooms/{code}/actions", headers={"X-ST-Token": st_token}, json={"action": act})

    # Imp kills Mayor (1), bounced to Ravenkeeper (2)
    r = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "confirm_choice", "payload": {"step_id": "imp:5", "choices": [1], "bounce_target": 2}},
    )
    assert r.status_code == 200
    st = client.get(f"/api/v1/rooms/{code}/state", headers={"X-ST-Token": st_token}).json()
    assert st["pending_deaths"] == [2]
    assert any(s["role_id"] == "ravenkeeper" and s["seat_num"] == 2 for s in st["night_queue"])


def test_spy_no_leak_when_false_or_poisoned(client: TestClient):
    res = client.post("/api/v1/rooms", json={"script_id": "trouble_brewing"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    roles = ["washerwoman", "empath", "soldier", "spy", "imp"]
    players = [
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"}).json()
        for i in range(1, 6)
    ]
    for idx, rid in enumerate(roles, start=1):
        client.post(
            f"/api/v1/rooms/{code}/actions",
            headers={"X-ST-Token": st_token},
            json={"action": "set_role", "payload": {"seat_num": idx, "role_id": rid}},
        )
    client.post(f"/api/v1/rooms/{code}/actions", headers={"X-ST-Token": st_token}, json={"action": "deal"})
    client.post(f"/api/v1/rooms/{code}/actions", headers={"X-ST-Token": st_token}, json={"action": "start_night"})
    client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "add_reminder", "payload": {"seat_num": 4, "role_id": "poisoner", "label": "中毒", "single_round": True}},
    )
    client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "send_info", "payload": {"step_id": "spy:4", "use_false": True}},
    )
    pv = client.get(
        f"/api/v1/rooms/{code}/state",
        headers={"X-Player-Token": players[3]["player_token"]},
    ).json()
    assert "grimoire" not in pv["me"]["current_info"]["extra"]


def test_poisoned_monk_and_auto_setup_cleanup(client: TestClient):
    script = _tb_script()
    room = _make_room(["monk", "soldier", "mayor", "poisoner", "imp"], night_num=2)
    room.seats[0].reminders.append(
        Reminder(id="p1", role_id="poisoner", label="中毒", single_round=True, source_seat=4)
    )
    ctx = NightContext(room=room, script=script)
    eff = get_handler("monk").apply_decision(ctx, room.seats[0], [2])
    assert eff.add_reminders == []

    # auto_setup clears stale manual reminders
    from botc_helper.engine.setup import auto_setup

    auto_setup(room, script, seed=123)
    assert all(len(s.reminders) == 0 or all(r.label == "干扰项" for r in s.reminders) for s in room.seats)
    assert not any(r.label == "中毒" for s in room.seats for r in s.reminders)


def test_confirm_choice_empty_blocked(client: TestClient):
    res = client.post("/api/v1/rooms", json={"script_id": "trouble_brewing"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    roles = ["fortune_teller", "empath", "soldier", "poisoner", "imp"]
    for i in range(1, 6):
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"})
    for idx, rid in enumerate(roles, start=1):
        client.post(
            f"/api/v1/rooms/{code}/actions",
            headers={"X-ST-Token": st_token},
            json={"action": "set_role", "payload": {"seat_num": idx, "role_id": rid}},
        )
    client.post(f"/api/v1/rooms/{code}/actions", headers={"X-ST-Token": st_token}, json={"action": "deal"})
    client.post(f"/api/v1/rooms/{code}/actions", headers={"X-ST-Token": st_token}, json={"action": "start_night"})

    bad = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "confirm_choice", "payload": {"step_id": "fortune_teller:1"}},
    )
    assert bad.status_code == 400
