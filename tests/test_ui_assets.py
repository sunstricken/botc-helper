from pathlib import Path

from fastapi.testclient import TestClient

from botc_helper.config import Settings
from botc_helper.main import create_app

PAGES = [
    "/",
    "/wiki",
    "/r/TEST01/st",
    "/r/TEST01/play",
    "/r/TEST01/board",
]

ASSETS = [
    "/static/css/app.css",
    "/static/js/common.js",
    "/static/js/icons.js",
    "/static/js/circle.js",
    "/static/js/portal.js",
    "/static/js/wiki.js",
    "/static/js/st.js",
    "/static/js/play.js",
    "/static/js/board.js",
]


def test_all_pages_render_offline_without_placeholders(client: TestClient):
    for path in PAGES:
        res = client.get(path)
        assert res.status_code == 200, path
        html = res.text
        assert "__BASE__" not in html, path
        assert "__ROOM_CODE__" not in html, path
        assert "__ASSET_VER__" not in html, path
        assert "no-cache" in res.headers.get("cache-control", "")
        assert "window.BOTC" in html, path
        assert "http://" not in html, f"external http link in {path}"
        assert "https://" not in html, f"external https link in {path}"
        if "TEST01" in path:
            assert 'code: "TEST01"' in html


def test_all_static_assets_available_and_offline(client: TestClient):
    for path in ASSETS:
        res = client.get(path)
        assert res.status_code == 200, path
        assert "no-cache" in res.headers.get("cache-control", ""), path
        text = res.text
        assert "fonts.googleapis.com" not in text
        assert "cdn." not in text


def test_root_path_prefix_on_all_pages(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path,
        app_root_path="/botc",
        rate_limit_enabled=False,
    )
    app = create_app(settings)
    with TestClient(app) as c:
        for path in PAGES:
            res = c.get(path)
            assert res.status_code == 200, path
            assert 'base: "/botc"' in res.text
            assert "/botc/static/css/app.css" in res.text
            assert "__BASE__" not in res.text
        # Behind a prefix-stripping reverse proxy, backend receives unprefixed /static/...
        for asset in ASSETS:
            res = c.get(asset)
            assert res.status_code == 200, asset
