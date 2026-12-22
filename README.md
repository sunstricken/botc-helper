# 血染钟楼（Blood on the Clocktower）面杀辅助器

面向**线下聚会面杀、手机竖屏优先、降低场外因素**的《血染钟楼》Web 辅助器。完全离线静态资源（无外网 CDN 依赖），同时支持本地局域网/手机热点秒开与公网 HTTPS/WSS 稳定部署。

## 核心特性

- **多房间严格隔离与四端入口**：
  - `/`：门户首页（创建房间、玩家入座、说书人密钥/口令恢复、大屏入口）。
  - `/r/{code}/st`：说书人魔典（独立密钥鉴权、可设恢复口令、动态夜晚队列、建议信息计算与覆写）。
  - `/r/{code}/play`：玩家竖屏端（扫码入座、本地 Token 断线回座、长按查看隐私卡、角色速查与本地笔记）。
  - `/r/{code}/board`：公共大屏（仅公开座位、生死、幽灵票与投票状态，绝不泄露身份或夜晚信息）。
- **防场外（Anti-Meta）设计**：
  - 入夜全员手机切为纯黑低对比界面。
  - **强一致夜晚交互**：无论当晚是否有能力（含死者），全员均会随机延迟收到统一格式的选人卡与信息卡（无技能者收到“今晚你没有获得信息”），并统一震动提示，消除操作时长与声音差异。
  - 身份卡与夜晚信息默认高斯模糊遮罩，需长按查看，松手自动隐藏。
- **完整覆盖三大官方剧本**（《暗流涌动》22 角色、《黯月初升》25 角色、《梦殒春宵》25 角色）+ **旅行者（Traveller，16–20 人扩展/中途入场）** + **传奇角色（Fabled）与奇遇角色（Loric）** + **灯神相克规则自动检测** + 支持上传自定义剧本 JSON（未编写专用处理器的角色自动回退 `GenericRoleHandler`）。
- **说书人辅助升级**：撤销/重做（Undo/Redo）、准备大厅自由切换剧本、剧本速查抽屉、疯子/提线木偶/酒鬼伪装身份管理、剧本自适应提示标记、隐私防偷窥遮罩。
- **双模式投票**：建房时可选「线下举手（说书人记录）」或「手机在线投票」。
- **终局揭晓开关**：建房时默认开启 `reveal_on_end`，游戏结束后向全员公开魔典与复盘日志（说书人可随时切换）。

---

## 本地局域网快速启动（面杀推荐）

1. **安装依赖**（需要 Python 3.12+ 与 [uv](https://docs.astral.sh/uv/)）：
   ```bash
   uv sync
   ```
2. **启动服务**：
   ```bash
   uv run botc-helper
   ```
   默认监听 `0.0.0.0:8000`。
3. **局域网与防火墙注意事项（Windows）**：
   - 确保说书人电脑/平板与玩家手机连接在同一 Wi-Fi 或同一手机热点下。
   - 首次在 Windows 上运行时，请在弹出的防火墙提示中允许 **专用网络/公用网络** 访问端口 `8000`（或手动放行 TCP 8000）。
   - 如果电脑安装了 Hyper-V、WSL、Docker 或 VPN 虚拟网卡，自动检测的局域网 IP 可能不是实际 Wi-Fi 地址。可在说书人端「二维码与日志」页的下拉框中切换正确的局域网 IP，再让玩家扫码。
4. **手机浏览器使用提示**：
   - 浏览器限制 `navigator.wakeLock`（屏幕常亮）仅在 **HTTPS** 或 `localhost` 下生效；在局域网 `http://192.168.x.x` 下不可用，请提醒玩家调长手机自动息屏时间（息屏重亮后 WebSocket 会自动重连回座）。
   - 微信内置浏览器可能清理 `localStorage` 或拦截局域网 IP 页面，建议扫码后点击右上角「在默认浏览器中打开」（Safari / Chrome）。

---

## 公网服务器与容器化部署

### 环境变量配置（`.env`）

复制 `.env.example` 为 `.env` 按需修改：

```env
APP_HOST=0.0.0.0
APP_PORT=8000
APP_ROOT_PATH=
PUBLIC_BASE_URL=https://botc.example.com
STORAGE_BACKEND=json
MAX_ROOMS=100
ROOM_TTL_HOURS=12
LOBBY_TTL_MINUTES=30
ENDED_TTL_MINUTES=30
HARD_IDLE_TTL_HOURS=12
MEMORY_EVICT_MINUTES=15
ARCHIVE_RETENTION_DAYS=7
SWEEP_INTERVAL_SECONDS=120
HEARTBEAT_SECONDS=25
WS_PONG_TIMEOUT_SECONDS=75
MAX_WS_PER_ROOM=60
MAX_WS_TOTAL=1000
MAX_CUSTOM_SCRIPTS=50
TRUST_PROXY_HEADERS=true
RATE_LIMIT_ENABLED=true
```

- 挂载在反向代理子路径时（例如 `https://example.com/botc`）：设置 `PUBLIC_BASE_URL=https://example.com` 和 `APP_ROOT_PATH=/botc`，并配置反向代理剥离 `/botc` 前缀（见 `deploy/nginx.conf` 与 `deploy/Caddyfile`）。Nginx 反代子路径需配置 `absolute_redirect off;` 与 `location = /botc { return 301 /botc/; }`，防止无尾斜杠访问时 HTTPS 降级为 HTTP 导致防息屏（`wakeLock`）失效。

### Docker 与 GitHub Actions 自动部署

```bash
docker build -t botc-helper .
docker run -d --name botc-helper \
  -p 8000:8000 \
  --env-file .env \
  -v botc_runtime:/app/data/runtime \
  botc-helper
```

线上 GitHub Actions + GHCR 不可变镜像自动构建发布、候选探活与一键回滚步骤详见 [docs/DEPLOY_CICD.md](docs/DEPLOY_CICD.md)。

### 架构与使用限制说明

- **必须单进程（`--workers 1`）运行**：当前房间实时状态与 WebSocket 连接池驻留于单进程内存中，并通过按房间独立 JSON 原子写盘持久化；不可直接开启多 worker。后续如需横向扩展至多实例，可在 `ConnectionHub` 与 `RoomManager` 之间接入 Redis Pub/Sub 并配合按 `room_code` 粘性路由。
- **分级 TTL 自动回收与主动解散**：后台任务默认每 2 分钟检查一次：空大厅与已结束对局闲置超过 `30 分钟`（`LOBBY_TTL_MINUTES` / `ENDED_TTL_MINUTES`）、进行中对局无连接闲置超过 `12 小时`（`ROOM_TTL_HOURS`）或即使挂机无业务操作超过 `12 小时`（`HARD_IDLE_TTL_HOURS`）将自动断开并归档（`ARCHIVE_RETENTION_DAYS` 控制保留天数，设为 `0` 直接删除）。无连接热房间超过 `15 分钟` 会驱逐内存并保留磁盘快照以节省 RAM。说书人也可在设置抽屉或终局界面主动解散房间，立即断开全端连接并删除房间数据（独立复盘留存规划纳入后续迭代）。
- **支持旅行者（Traveller）与流放投票**：标准玩家配比按官方 5–15 人计算，可额外加入旅行者扩展至最多 20 人（旅行者不计入邪恶 2 人存活胜负条件，流放不消耗幽灵票或今日处决名额）。
- **版权声明**：《血染钟楼（Blood on the Clocktower）》角色名称与能力文本版权归 The Pandemonium Institute 所有，本项目仅用于线下私人聚会辅助。

---

## 运行测试

```bash
uv sync --dev
uv run pytest -q
```
