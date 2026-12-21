from pathlib import Path

from fastapi.testclient import TestClient

from botc_helper.config import Settings
from botc_helper.main import create_app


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


def test_undo_and_redo_flow(client: TestClient):
    res = client.post("/api/v1/rooms", json={"script_id": "trouble_brewing"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    _st_act(client, code, st_token, "add_seat", {"name": "A"})
    _st_act(client, code, st_token, "add_seat", {"name": "B"})
    st2 = _st_state(client, code, st_token)
    assert len(st2["seats"]) == 2
    assert st2["can_undo"] is True
    assert st2["can_redo"] is False

    _st_act(client, code, st_token, "undo")
    st_u = _st_state(client, code, st_token)
    assert len(st_u["seats"]) == 1
    assert st_u["can_redo"] is True

    _st_act(client, code, st_token, "redo")
    st_r = _st_state(client, code, st_token)
    assert len(st_r["seats"]) == 2
    assert st_r["can_redo"] is False

    # A new undoable action after undo clears redo stack
    _st_act(client, code, st_token, "undo")
    _st_act(client, code, st_token, "add_seat", {"name": "C"})
    st_new = _st_state(client, code, st_token)
    assert len(st_new["seats"]) == 2
    assert st_new["seats"][1]["name"] == "C"
    assert st_new["can_redo"] is False


def test_change_script_in_lobby_and_reject_after_deal(client: TestClient):
    res = client.post("/api/v1/rooms", json={"script_id": "trouble_brewing"})
    code, st_token = res.json()["code"], res.json()["st_token"]
    for i in range(1, 6):
        client.post(f"/api/v1/rooms/{code}/join", json={"name": f"P{i}"})
    _st_act(client, code, st_token, "set_role", {"seat_num": 1, "role_id": "washerwoman"})

    _st_act(client, code, st_token, "change_script", {"script_id": "bad_moon_rising"})
    st = _st_state(client, code, st_token)
    assert st["settings"]["script_id"] == "bad_moon_rising"
    assert st["script"]["name"] == "黯月初升"
    assert st["seats"][0]["role_id"] is None

    for idx, rid in enumerate(["grandmother", "sailor", "chambermaid", "godfather", "pukka"], start=1):
        _st_act(client, code, st_token, "set_role", {"seat_num": idx, "role_id": rid})
    _st_act(client, code, st_token, "deal")

    bad = client.post(
        f"/api/v1/rooms/{code}/actions",
        headers={"X-ST-Token": st_token},
        json={"action": "change_script", "payload": {"script_id": "trouble_brewing"}},
    )
    assert bad.status_code == 400


def test_netutil_respects_x_forwarded_proto(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        public_base_url="",
        trust_proxy_headers=True,
        rate_limit_enabled=False,
    )
    app = create_app(settings)
    with TestClient(app) as c:
        res = c.get(
            "/api/v1/net/candidates",
            headers={"Host": "weishuxieyi.top", "X-Forwarded-Proto": "https"},
        )
        assert res.status_code == 200
        candidates = res.json()["candidates"]
        assert any(u.startswith("https://weishuxieyi.top") for u in candidates)


def test_new_ui_elements_present(client: TestClient):
    st_html = client.get("/r/TEST01/st").text
    assert 'id="btn-redo"' in st_html
    assert 'id="btn-open-script"' in st_html
    assert 'id="script-sheet"' in st_html

    play_html = client.get("/r/TEST01/play").text
    assert 'id="p-notes-global"' in play_html

    portal_html = client.get("/").text
    assert 'id="join-error"' in portal_html
    assert 'id="recover-error"' in portal_html
