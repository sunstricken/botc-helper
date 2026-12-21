import json
from pathlib import Path

from fastapi.testclient import TestClient

from botc_helper.config import PROJECT_ROOT


def test_wiki_pages_offline_and_portal_copy_cleaned(client: TestClient):
    for path in ("/wiki", "/wiki/role/imp", "/wiki/role/washerwoman"):
        res = client.get(path)
        assert res.status_code == 200, path
        assert "__BASE__" not in res.text
        assert "__ASSET_VER__" not in res.text
        assert "http://" not in res.text
        assert "https://" not in res.text

    portal = client.get("/").text
    assert "零外网离线" not in portal
    assert "降低场外" not in portal
    assert "面杀辅助器" not in portal
    assert "/wiki?tab=rules" in portal
    assert "/wiki?tab=scripts" in portal
    assert "/wiki?tab=roles" in portal
    assert "/wiki?tab=st" in portal

    board = client.get("/r/TEST01/board").text
    assert "无剧透" not in board

    play = client.get("/r/TEST01/play").text
    assert "本地座位笔记" not in play
    assert "仅保存在本机" not in play
    assert 'id="p-role-wiki-link"' in play

    st = client.get("/r/TEST01/st").text
    assert "防偷窥" not in st


def test_wiki_api_covers_all_72_official_script_roles_and_jinxes(client: TestClient):
    res = client.get("/api/v1/wiki")
    assert res.status_code == 200
    data = res.json()

    guides = data["guides"]
    assert "core_rules" in guides
    assert "glossary" in guides and len(guides["glossary"]) >= 8
    assert "faq" in guides and len(guides["faq"]) >= 8
    assert "scripts" in guides and len(guides["scripts"]) == 3
    assert "storyteller_guide" in guides

    by_id = {r["id"]: r for r in data["roles"]}

    # Verify all 72 roles across the 3 built-in scripts have full Wiki guides
    scripts_dir: Path = PROJECT_ROOT / "data" / "scripts"
    total_checked = 0
    for sid in ("trouble_brewing", "bad_moon_rising", "sects_and_violets"):
        raw = json.loads((scripts_dir / f"{sid}.json").read_text(encoding="utf-8"))
        for role in raw["roles"]:
            rid = role["id"]
            assert rid in by_id, f"missing role in /api/v1/wiki: {rid}"
            entry = by_id[rid]
            g = entry["guide"]
            assert g is not None, f"missing guide for {rid}"
            assert g.get("summary"), f"empty summary for {rid}"
            assert g.get("how_it_works"), f"empty how_it_works for {rid}"
            assert g.get("example"), f"empty example for {rid}"
            assert g.get("tips"), f"empty tips for {rid}"
            assert g.get("st_tips"), f"empty st_tips for {rid}"
            total_checked += 1
    assert total_checked == 72

    # Verify jinx enrichment on roles
    for jinx_role in ("spy", "fang_gu", "alchemist"):
        assert len(by_id[jinx_role]["jinxes"]) >= 1
