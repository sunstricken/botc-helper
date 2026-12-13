from fastapi.testclient import TestClient


def test_custom_script_upload_and_generic_role_handler(client: TestClient):
    custom_script = {
        "id": "my_homebrew",
        "name": "自制测试剧本",
        "first_night_order": ["custom_seer"],
        "other_night_order": ["custom_seer", "imp"],
        "roles": [
            {
                "id": "custom_seer",
                "name": "自定义先知",
                "team": "townsfolk",
                "ability": "每晚得知一条说书人提示。",
                "first_night": True,
                "other_night": True,
                "first_night_reminder": "唤醒先知给出提示。",
                "other_night_reminder": "唤醒先知给出提示。",
            },
            {
                "id": "custom_citizen_a",
                "name": "市民甲",
                "team": "townsfolk",
                "ability": "无特殊能力。",
            },
            {
                "id": "custom_citizen_b",
                "name": "市民乙",
                "team": "townsfolk",
                "ability": "无特殊能力。",
            },
            {
                "id": "baron",
                "name": "男爵",
                "team": "minion",
                "ability": "+2外来者",
                "setup_modifier": {"outsider": 2, "townsfolk": -2},
            },
            {
                "id": "imp",
                "name": "小恶魔",
                "team": "demon",
                "ability": "每晚击杀一人",
                "first_night": False,
                "other_night": True,
            },
        ],
    }
    up = client.post("/api/v1/scripts", json=custom_script)
    assert up.status_code == 200
    assert up.json()["id"] == "my_homebrew"

    # Cannot overwrite built-in script
    bad_overwrite = client.post(
        "/api/v1/scripts",
        json={**custom_script, "id": "trouble_brewing"},
    )
    assert bad_overwrite.status_code == 400

    # Create room with custom script, deal, enter night, verify custom_seer wakes via GenericRoleHandler
    room_res = client.post("/api/v1/rooms", json={"script_id": "my_homebrew"})
    assert room_res.status_code == 200
    code, st_token = room_res.json()["code"], room_res.json()["st_token"]
    players = []
    for i, rid in enumerate(
        ["custom_seer", "custom_citizen_a", "custom_citizen_b", "baron", "imp"], start=1
    ):
        players.append(
            client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"}).json()
        )
        client.post(
            f"/api/v1/rooms/{code}/actions",
            headers={"X-ST-Token": st_token},
            json={"action": "set_role", "payload": {"seat_num": i, "role_id": rid}},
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
    st = client.get(
        f"/api/v1/rooms/{code}/state", headers={"X-ST-Token": st_token}
    ).json()
    assert [s["role_id"] for s in st["night_queue"]] == ["custom_seer"]

    client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "send_info", "payload": {"text": "自定义夜晚信息"}},
    )
    p1 = client.get(
        f"/api/v1/rooms/{code}/state",
        headers={"X-Player-Token": players[0]["player_token"]},
    ).json()
    assert p1["me"]["current_info"]["messages"][0] == "自定义夜晚信息"


def test_official_list_script_format(client: TestClient):
    official_list = [
        {"id": "_meta", "name": "精简官方格式"},
        "washerwoman",
        "empath",
        "soldier",
        "poisoner",
        "imp",
    ]
    res = client.post("/api/v1/scripts?script_id=mini_tb", json=official_list)
    assert res.status_code == 200
    assert res.json()["role_count"] == 5
