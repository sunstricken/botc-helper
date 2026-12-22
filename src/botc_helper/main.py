from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Query, Request, Response, WebSocket, status
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from botc_helper.config import Settings, get_settings
from botc_helper.engine.commands import Actor, CommandError, dispatch
from botc_helper.engine.manager import RoomManager, RoomRuntime
from botc_helper.engine.views import board_view, player_view, st_view
from botc_helper.models.script import RoleDef
from botc_helper.netutil import generate_qr_png, get_candidate_bases, resolve_base_url
from botc_helper.ratelimit import RateLimiter, get_client_ip
from botc_helper.scripts.base import parse_script_payload
from botc_helper.ws.endpoint import handle_websocket
from botc_helper.ws.hub import ConnectionHub


class CreateRoomRequest(BaseModel):
    script_id: str = "trouble_brewing"
    st_password: str | None = None
    vote_mode: Literal["offline", "phone"] = "offline"
    reveal_on_end: bool = True


class JoinRoomRequest(BaseModel):
    name: str
    seat_num: int | None = None


class StLoginRequest(BaseModel):
    password: str


class ActionRequest(BaseModel):
    action: str
    payload: dict[str, Any] = Field(default_factory=dict)


def _compute_asset_version(static_dir: Path) -> str:
    """Compute a short deterministic hash over all CSS/JS static assets."""
    digest = hashlib.sha256()
    if static_dir.exists():
        files = sorted(
            p
            for p in static_dir.rglob("*")
            if p.is_file() and p.suffix in (".css", ".js")
        )
        for p in files:
            rel = p.relative_to(static_dir).as_posix()
            digest.update(rel.encode("utf-8"))
            digest.update(p.read_bytes())
    return digest.hexdigest()[:10]


def _render_html(
    settings: Settings,
    filename: str,
    room_code: str = "",
    asset_version: str = "dev",
) -> HTMLResponse:
    path = settings.static_dir / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"页面不存在: {filename}")
    html = path.read_text(encoding="utf-8")
    html = html.replace("__BASE__", settings.app_root_path)
    html = html.replace("__ROOM_CODE__", room_code)
    html = html.replace("__ASSET_VER__", asset_version)
    return HTMLResponse(
        content=html,
        headers={"Cache-Control": "no-cache, must-revalidate"},
    )


async def _ttl_sweeper(
    manager: RoomManager, hub: ConnectionHub, interval_seconds: int
) -> None:
    interval = max(10, interval_seconds)
    try:
        while True:
            await asyncio.sleep(interval)
            res = await asyncio.to_thread(
                manager.sweep_detailed, None, hub.active_room_codes()
            )
            for code in res.force_closed:
                await hub.close_room(
                    code,
                    reason="房间因长时间无操作已自动销毁",
                    close_code=4010,
                )
    except asyncio.CancelledError:
        pass


def _build_wiki_payload(cfg: Settings, manager: RoomManager) -> dict[str, Any]:
    guides_path = cfg.wiki_dir / "guides_zh.json"
    role_guides_path = cfg.wiki_dir / "role_guides_zh.json"
    guides = (
        json.loads(guides_path.read_text(encoding="utf-8"))
        if guides_path.exists()
        else {}
    )
    role_guides: dict[str, Any] = (
        json.loads(role_guides_path.read_text(encoding="utf-8"))
        if role_guides_path.exists()
        else {}
    )

    edition_names = {
        "trouble_brewing": "暗流涌动",
        "bad_moon_rising": "黯月初升",
        "sects_and_violets": "梦殒春宵",
        "experimental": "扩展角色",
        "traveller": "旅行者",
        "fabled": "传奇角色",
        "loric": "奇遇角色",
    }
    builtin_role_edition: dict[str, str] = {}
    role_objects: dict[str, RoleDef] = {}
    for ed_id in ("trouble_brewing", "bad_moon_rising", "sects_and_violets"):
        script_obj = manager.scripts.get(ed_id)
        if not script_obj:
            continue
        for r in script_obj.roles:
            role_objects[r.id] = r
            builtin_role_edition.setdefault(r.id, ed_id)
    for r in manager.catalog_roles.values():
        role_objects.setdefault(r.id, r)

    role_names = {rid: r.name for rid, r in role_objects.items()}
    enriched_jinxes = [
        {
            "role1": j.role1,
            "role2": j.role2,
            "role1_name": j.role1_name or role_names.get(j.role1, j.role1),
            "role2_name": j.role2_name or role_names.get(j.role2, j.role2),
            "reason": j.reason,
        }
        for j in manager.catalog_jinxes
    ]

    roles_out: list[dict[str, Any]] = []
    for r in role_objects.values():
        if r.id in builtin_role_edition:
            ed = builtin_role_edition[r.id]
        elif r.team == "traveller":
            ed = "traveller"
        elif r.team == "fabled":
            ed = "fabled"
        elif r.team == "loric":
            ed = "loric"
        else:
            ed = "experimental"
        related_jinxes = [
            j for j in enriched_jinxes if j["role1"] == r.id or j["role2"] == r.id
        ]
        roles_out.append(
            {
                **r.model_dump(),
                "edition": ed,
                "edition_name": edition_names.get(ed, ed),
                "guide": role_guides.get(r.id),
                "jinxes": related_jinxes,
            }
        )

    return {
        "guides": guides,
        "roles": roles_out,
        "jinxes": enriched_jinxes,
    }


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create configured FastAPI application instance."""
    cfg = settings or get_settings()
    manager = RoomManager(cfg)
    hub = ConnectionHub()
    limiter = RateLimiter(enabled=cfg.rate_limit_enabled)
    started_at = time.monotonic()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        sweeper = asyncio.create_task(
            _ttl_sweeper(manager, hub, cfg.sweep_interval_seconds)
        )
        try:
            yield
        finally:
            sweeper.cancel()
            for rt in list(manager._rooms.values()):
                rt.cancel_tasks()
            manager.save_all()

    app = FastAPI(
        title="血染钟楼面杀辅助器",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.manager = manager
    app.state.hub = hub

    cfg.static_dir.mkdir(parents=True, exist_ok=True)
    asset_version = _compute_asset_version(cfg.static_dir)

    html_cache: dict[str, str] = {}
    for html_name in ("portal.html", "wiki.html", "st.html", "play.html", "board.html"):
        html_path = cfg.static_dir / html_name
        if html_path.exists():
            tpl = html_path.read_text(encoding="utf-8")
            tpl = tpl.replace("__BASE__", cfg.app_root_path)
            tpl = tpl.replace("__ASSET_VER__", asset_version)
            html_cache[html_name] = tpl

    js_cache: dict[str, str] = {}
    js_dir = cfg.static_dir / "js"
    if js_dir.exists():
        for js_path in js_dir.glob("*.js"):
            if js_path.is_file():
                content = js_path.read_text(encoding="utf-8")
                js_cache[js_path.name] = re.sub(
                    r'(from\s+["\']\./[a-zA-Z0-9_.-]+\.js)(["\'])',
                    rf"\1?v={asset_version}\2",
                    content,
                )

    wiki_cache: dict[str, Any] = _build_wiki_payload(cfg, manager)

    def _render_cached_html(filename: str, room_code: str = "") -> HTMLResponse:
        tpl = html_cache.get(filename)
        if tpl is None:
            return _render_html(cfg, filename, room_code=room_code, asset_version=asset_version)
        return HTMLResponse(
            content=tpl.replace("__ROOM_CODE__", room_code),
            headers={"Cache-Control": "no-cache, must-revalidate"},
        )

    @app.get("/static/js/{filename}")
    async def serve_versioned_js(filename: str, request: Request) -> Response:
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+\.js", filename):
            raise HTTPException(status_code=404, detail="JS 文件不存在")
        cached = js_cache.get(filename)
        if cached is None:
            js_path = cfg.static_dir / "js" / filename
            if not js_path.exists() or not js_path.is_file():
                raise HTTPException(status_code=404, detail="JS 文件不存在")
            content = js_path.read_text(encoding="utf-8")
            cached = re.sub(
                r'(from\s+["\']\./[a-zA-Z0-9_.-]+\.js)(["\'])',
                rf"\1?v={asset_version}\2",
                content,
            )
            js_cache[filename] = cached
        is_versioned = request.query_params.get("v") == asset_version
        cache_hdr = (
            "public, max-age=86400, immutable"
            if is_versioned
            else "no-cache, must-revalidate"
        )
        return Response(
            content=cached,
            media_type="application/javascript; charset=utf-8",
            headers={"Cache-Control": cache_hdr},
        )

    app.mount("/static", StaticFiles(directory=str(cfg.static_dir)), name="static")

    @app.middleware("http")
    async def _static_no_cache_middleware(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/static/"):
            if request.query_params.get("v") == asset_version:
                response.headers["Cache-Control"] = "public, max-age=86400, immutable"
            else:
                response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response

    def _require_room(code: str) -> RoomRuntime:
        rt = manager.get_room(code)
        if rt is None:
            raise HTTPException(status_code=404, detail="房间不存在或已解散")
        return rt

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return {
            "status": "ok",
            "release": cfg.botc_release_sha,
            "rooms": manager.active_room_count(),
            "in_memory_rooms": manager.in_memory_room_count(),
            "max_rooms": cfg.max_rooms,
            "ws_connections": hub.total_connections(),
            "uptime_seconds": round(time.monotonic() - started_at, 1),
        }

    @app.get("/", response_class=HTMLResponse)
    async def page_portal() -> HTMLResponse:
        return _render_cached_html("portal.html")

    @app.get("/wiki", response_class=HTMLResponse)
    async def page_wiki() -> HTMLResponse:
        return _render_cached_html("wiki.html")

    @app.get("/wiki/role/{role_id}", response_class=HTMLResponse)
    async def page_wiki_role(role_id: str) -> HTMLResponse:
        return _render_cached_html("wiki.html")

    @app.get("/r/{code}/st", response_class=HTMLResponse)
    async def page_st(code: str) -> HTMLResponse:
        return _render_cached_html("st.html", room_code=code.strip().upper())

    @app.get("/r/{code}/play", response_class=HTMLResponse)
    async def page_play(code: str) -> HTMLResponse:
        return _render_cached_html("play.html", room_code=code.strip().upper())

    @app.get("/r/{code}/board", response_class=HTMLResponse)
    async def page_board(code: str) -> HTMLResponse:
        return _render_cached_html("board.html", room_code=code.strip().upper())

    @app.get("/api/v1/wiki")
    async def get_wiki(response: Response) -> dict[str, Any]:
        response.headers["Cache-Control"] = "public, max-age=300"
        return wiki_cache

    @app.get("/api/v1/catalog")
    async def get_catalog() -> dict[str, Any]:
        return manager.catalog_specials_cache

    @app.get("/api/v1/scripts")
    async def list_scripts() -> dict[str, Any]:
        return {
            "scripts": [
                {
                    "id": s.id,
                    "name": s.name,
                    "role_count": len(s.roles),
                    "builtin": s.builtin,
                    "jinx_count": len(s.jinxes),
                }
                for s in manager.scripts.values()
            ]
        }

    @app.delete("/api/v1/scripts/{script_id}")
    async def delete_script(script_id: str, request: Request) -> dict[str, Any]:
        ip = get_client_ip(request, cfg.trust_proxy_headers)
        limiter.check("delete_script", ip, capacity=10, refill_per_sec=10 / 60.0)
        if not re.fullmatch(r"[a-z0-9_-]{2,48}", script_id):
            raise HTTPException(status_code=400, detail="无效的剧本 ID")
        builtin_ids = (
            {p.stem for p in cfg.scripts_dir.glob("*.json")}
            if cfg.scripts_dir.exists()
            else set()
        )
        if script_id in builtin_ids:
            raise HTTPException(status_code=400, detail="内置剧本不可删除")
        target = cfg.custom_scripts_dir / f"{script_id}.json"
        if not target.exists():
            raise HTTPException(status_code=404, detail="未找到该自定义剧本")
        target.unlink()
        manager.reload_scripts()
        return {"ok": True, "deleted": script_id}

    @app.post("/api/v1/scripts")
    async def upload_script(
        request: Request,
        script_id: str | None = Query(default=None),
    ) -> dict[str, Any]:
        ip = get_client_ip(request, cfg.trust_proxy_headers)
        limiter.check("upload_script", ip, capacity=5, refill_per_sec=5 / 60.0)
        raw_bytes = await request.body()
        if len(raw_bytes) > 200 * 1024:
            raise HTTPException(status_code=413, detail="剧本 JSON 体积不能超过 200KB")
        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"无效的 JSON 格式: {exc}") from exc

        sid = script_id
        if isinstance(payload, dict) and payload.get("id"):
            sid = str(payload["id"])
        elif isinstance(payload, list):
            for item in payload:
                if isinstance(item, dict) and item.get("id") == "_meta" and item.get("script_id"):
                    sid = str(item["script_id"])
                    break

        if not sid or not re.fullmatch(r"[a-z0-9_-]{2,48}", sid):
            raise HTTPException(
                status_code=400,
                detail="剧本 id 必须只包含小写字母、数字、下划线或短横线（2-48字符）",
            )

        builtin_ids = {p.stem for p in cfg.scripts_dir.glob("*.json")} if cfg.scripts_dir.exists() else set()
        if sid in builtin_ids or sid == "trouble_brewing":
            raise HTTPException(status_code=400, detail="不能覆盖内置剧本")

        existing_custom = (
            list(cfg.custom_scripts_dir.glob("*.json"))
            if cfg.custom_scripts_dir.exists()
            else []
        )
        target = cfg.custom_scripts_dir / f"{sid}.json"
        if not target.exists() and len(existing_custom) >= cfg.max_custom_scripts:
            raise HTTPException(
                status_code=429,
                detail=f"自定义剧本数量已达上限（最多 {cfg.max_custom_scripts} 个）",
            )

        role_library: dict[str, RoleDef] = dict(manager.catalog_roles)
        for s in manager.scripts.values():
            for r in s.roles:
                role_library[r.id] = r

        try:
            script = parse_script_payload(
                payload,
                fallback_id=sid,
                role_library=role_library,
                jinx_catalog=manager.catalog_jinxes,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"剧本校验失败: {exc}") from exc

        cfg.custom_scripts_dir.mkdir(parents=True, exist_ok=True)
        target = cfg.custom_scripts_dir / f"{script.id}.json"
        target.write_text(script.model_dump_json(indent=2), encoding="utf-8")
        manager.reload_scripts()
        return {
            "id": script.id,
            "name": script.name,
            "role_count": len(script.roles),
            "jinx_count": len(script.jinxes),
        }

    @app.get("/api/v1/rooms/{code}/log")
    async def export_log(
        code: str,
        format: Literal["json", "text"] = Query(default="json"),
        x_st_token: str | None = Header(default=None, alias="X-ST-Token"),
    ) -> Any:
        rt = _require_room(code)
        room = rt.room
        is_public_end = room.phase == "ended" and room.settings.reveal_on_end
        if not is_public_end:
            if not manager.verify_st_token(room, x_st_token):
                raise HTTPException(status_code=401, detail="需要说书人密钥或游戏结束公开后方可导出日志")

        if format == "text":
            lines = [f"血染钟楼复盘日志 - 房间 {room.code}"]
            if room.winner:
                lines.append(f"终局：{room.win_reason}")
            lines.append("-" * 40)
            for entry in room.logs:
                lines.append(f"[{entry.round_label}] {entry.text}")
            return PlainTextResponse("\n".join(lines) + "\n")

        return {
            "code": room.code,
            "script_id": room.settings.script_id,
            "phase": room.phase,
            "winner": room.winner,
            "win_reason": room.win_reason,
            "logs": [entry.model_dump() for entry in room.logs],
        }

    @app.get("/api/v1/net/candidates")
    async def net_candidates(request: Request) -> dict[str, Any]:
        return {"candidates": get_candidate_bases(request, cfg)}

    @app.post("/api/v1/rooms")
    async def create_room(body: CreateRoomRequest, request: Request) -> dict[str, Any]:
        ip = get_client_ip(request, cfg.trust_proxy_headers)
        limiter.check("create_room", ip, capacity=10, refill_per_sec=10 / 60.0)
        try:
            rt, st_token = await asyncio.to_thread(
                manager.create_room,
                body.script_id,
                body.st_password,
                body.vote_mode,
                body.reveal_on_end,
                hub.active_room_codes(),
            )
        except OverflowError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        base = resolve_base_url(request, cfg)
        code = rt.room.code
        return {
            "code": code,
            "st_token": st_token,
            "st_url": f"{base}/r/{code}/st#token={st_token}",
            "play_url": f"{base}/r/{code}/play",
            "board_url": f"{base}/r/{code}/board",
        }

    @app.get("/api/v1/rooms/{code}/public")
    async def get_room_public(code: str) -> dict[str, Any]:
        rt = _require_room(code)
        script = manager.get_script(rt.room.settings.script_id)
        return board_view(
            rt.room,
            script,
            catalog_roles=manager.catalog_roles,
            script_public=manager.get_script_public(script.id),
        )

    @app.delete("/api/v1/rooms/{code}")
    async def dissolve_room_endpoint(
        code: str,
        x_st_token: str | None = Header(default=None, alias="X-ST-Token"),
    ) -> dict[str, Any]:
        rt = _require_room(code)
        if not manager.verify_st_token(rt.room, x_st_token):
            raise HTTPException(status_code=401, detail="无效的说书人密钥")
        room_code = rt.room.code
        async with rt.lock:
            await asyncio.to_thread(manager.dissolve_room, room_code)
        await hub.close_room(room_code, reason="说书人已解散房间", close_code=4010)
        return {"ok": True, "dissolved": True, "code": room_code}

    @app.post("/api/v1/rooms/{code}/join")
    async def join_room(
        code: str, body: JoinRoomRequest, request: Request
    ) -> dict[str, Any]:
        ip = get_client_ip(request, cfg.trust_proxy_headers)
        limiter.check("join_room", ip, capacity=30, refill_per_sec=30 / 60.0)
        rt = _require_room(code)
        try:
            seat, player_token = await manager.join_room(
                rt, body.name, seat_num=body.seat_num
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        script = manager.get_script(rt.room.settings.script_id)
        await hub.broadcast_room(
            rt,
            script,
            catalog_roles=manager.catalog_roles,
            script_public=manager.get_script_public(script.id),
            script_full=manager.get_script_full(script.id),
            catalog_specials=manager.catalog_specials_cache,
        )
        base = resolve_base_url(request, cfg)
        return {
            "code": rt.room.code,
            "seat_num": seat.seat_num,
            "name": seat.name,
            "player_token": player_token,
            "play_url": f"{base}/r/{rt.room.code}/play",
        }

    @app.post("/api/v1/rooms/{code}/st/login")
    async def st_login(
        code: str, body: StLoginRequest, request: Request
    ) -> dict[str, Any]:
        ip = get_client_ip(request, cfg.trust_proxy_headers)
        limiter.check("st_login", ip, capacity=10, refill_per_sec=10 / 60.0)
        rt = _require_room(code)
        pw_ok = await asyncio.to_thread(
            manager.verify_st_password, rt.room, body.password
        )
        if not pw_ok:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="说书人口令错误或该房间未设置口令",
            )
        async with rt.lock:
            st_token = await asyncio.to_thread(manager.issue_new_st_token, rt.room)
        base = resolve_base_url(request, cfg)
        return {
            "code": rt.room.code,
            "st_token": st_token,
            "st_url": f"{base}/r/{rt.room.code}/st#token={st_token}",
        }

    @app.get("/api/v1/rooms/{code}/state")
    async def get_room_state(
        code: str,
        x_st_token: str | None = Header(default=None, alias="X-ST-Token"),
        x_player_token: str | None = Header(default=None, alias="X-Player-Token"),
    ) -> dict[str, Any]:
        rt = _require_room(code)
        script = manager.get_script(rt.room.settings.script_id)
        if x_st_token is not None:
            if not manager.verify_st_token(rt.room, x_st_token):
                raise HTTPException(status_code=401, detail="无效的说书人密钥")
            return st_view(
                rt.room,
                script,
                can_undo=len(rt.undo_stack) > 0,
                can_redo=len(rt.redo_stack) > 0,
                catalog_roles=manager.catalog_roles,
                catalog_specials=manager.catalog_specials_cache,
                script_full=manager.get_script_full(script.id),
            )
        if x_player_token is not None:
            seat = manager.find_seat_by_token(rt.room, x_player_token)
            if seat is None:
                raise HTTPException(status_code=401, detail="无效的玩家会话")
            return player_view(
                rt.room,
                seat,
                script,
                catalog_roles=manager.catalog_roles,
                script_public=manager.get_script_public(script.id),
            )
        return board_view(
            rt.room,
            script,
            catalog_roles=manager.catalog_roles,
            script_public=manager.get_script_public(script.id),
        )

    @app.post("/api/v1/rooms/{code}/actions")
    async def post_action(
        code: str,
        body: ActionRequest,
        x_st_token: str | None = Header(default=None, alias="X-ST-Token"),
        x_player_token: str | None = Header(default=None, alias="X-Player-Token"),
    ) -> dict[str, Any]:
        rt = _require_room(code)
        actor: Actor
        if x_st_token:
            if not manager.verify_st_token(rt.room, x_st_token):
                raise HTTPException(status_code=401, detail="无效的说书人密钥")
            actor = Actor(role="st")
        elif x_player_token:
            seat = manager.find_seat_by_token(rt.room, x_player_token)
            if seat is None:
                raise HTTPException(status_code=401, detail="无效的玩家会话")
            actor = Actor(role="player", seat_num=seat.seat_num)
        else:
            raise HTTPException(status_code=401, detail="缺少身份凭证")

        try:
            res = await dispatch(manager, hub, rt, actor, body.action, body.payload)
            return {"ok": True, "result": res}
        except CommandError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v1/rooms/{code}/qr")
    async def get_qr(
        code: str,
        request: Request,
        target: Literal["play", "board"] = Query(default="play"),
        base: str | None = Query(default=None),
    ) -> Response:
        rt = _require_room(code)
        resolved_base = resolve_base_url(request, cfg, requested_base=base)
        target_url = f"{resolved_base}/r/{rt.room.code}/{target}"
        png = await asyncio.to_thread(generate_qr_png, target_url)
        return Response(
            content=png,
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @app.websocket("/ws/{code}")
    async def ws_room(websocket: WebSocket, code: str) -> None:
        await handle_websocket(websocket, code, manager, hub)

    return app


app = create_app()


def cli() -> None:
    """CLI entry point (`uv run botc-helper`)."""
    cfg = get_settings()
    uvicorn.run(
        "botc_helper.main:app",
        host=cfg.app_host,
        port=cfg.app_port,
        workers=1,
        proxy_headers=cfg.trust_proxy_headers,
        forwarded_allow_ips="*" if cfg.trust_proxy_headers else None,
    )
