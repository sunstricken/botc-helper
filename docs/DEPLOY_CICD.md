# GitHub Actions + GHCR 自动部署指南

本仓库采用与 `Stronghold-Protocol` 一致的 **GHCR 不可变镜像摘要 + 候选容器隔离探活 + 失败自动回滚** 部署流水线（[ci.yml](../.github/workflows/ci.yml)、[deploy.yml](../.github/workflows/deploy.yml)、[deploy.sh](../scripts/deploy/deploy.sh)），无需额外开通第三方镜像仓库：

1. 推送到 `main` 分支后，**CI** 自动运行全部 `pytest` 测试，构建 Docker 镜像并冒烟校验 `/healthz`（含 `release` 提交 SHA）与 `/api/v1/wiki`（72 角色百科打包完整性）；
2. **CI** 通过后，**Deploy** 自动构建 `linux/amd64` 镜像并推送至 GitHub 自带镜像仓库 **GHCR（`ghcr.io/<owner>/<repo>`）**；
3. 当 Repository Variable `DEPLOY_ENABLED=true` 时，自动通过严格校验主机指纹的 SSH 连上服务器，以临时凭据登录 GHCR 拉取精确摘要（`@sha256:...`），部署完立即清理临时目录与凭据；
4. 先启动无端口、隔离 `tmpfs` 的候选容器完成 `/healthz` 与 `/api/v1/wiki` 探活；探活失败绝不碰线上容器；探活通过后再优雅停止旧容器（`stop --time 15` 自动保存房间）、保留为 `botc-helper-previous` 并启动新容器；新容器异常时自动回滚回上一版。

---

## 第一步：创建公开 GitHub 仓库并推送

1. 登录 GitHub CLI（如未登录）：
   ```powershell
   gh auth login --hostname github.com --git-protocol https --web
   gh auth setup-git --hostname github.com
   ```
2. 创建公开仓库并推送代码：
   ```powershell
   gh repo create botc-helper --public --source=. --remote=origin --push
   ```

> 公开仓库推送前请务必确认无真实 `.env`、私钥、服务器 IP、口令或 `data/runtime/` 运行时数据进入 Git 历史。

---

## 第二步：准备服务器目录与 `.env`

SSH 登录目标服务器，创建持久化目录与私有环境变量文件（参考根目录 `.env.example`，不进 Git）：

```bash
mkdir -p /srv/botc-helper/runtime
chmod 700 /srv/botc-helper

cat > /srv/botc-helper/.env <<'EOF'
APP_HOST=0.0.0.0
APP_PORT=8000
APP_ROOT_PATH=
PUBLIC_BASE_URL=https://你的域名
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
EOF
chmod 600 /srv/botc-helper/.env
```

确认服务器已安装 Docker、`flock`（`util-linux`）与 Bash。

---

## 第三步：配置 GitHub Environment、Variables 与 Secrets

在仓库 **Settings** 中：

1. **Environments** → 新建 `production` 环境。
2. 在 **Actions → Variables**（Repository Variables，注意不要只写在 Environment 里）配置：

| Variable 名称 | 说明 | 默认/示例 |
| --- | --- | --- |
| `DEPLOY_ENABLED` | 验收通过后设为 `true`；其他值仅构建推送 GHCR 镜像 | `true` |
| `DEPLOY_HOST` | 服务器 IPv4 或主机名（不带协议与路径） | `<your-server-host>` |
| `DEPLOY_USER` | 有 Docker 权限的 SSH 登录用户 | `root` |
| `DEPLOY_PORT` | SSH 端口（可选） | `22` |
| `DEPLOY_PATH` | 服务器部署根目录（可选） | `/srv/botc-helper` |
| `DEPLOY_CONTAINER` | 正式容器名（可选） | `botc-helper` |
| `DEPLOY_PUBLIC_PORT` | 宿主机监听端口（可选） | `8000` |
| `DEPLOY_BIND_ADDRESS` | `127.0.0.1`（反代推荐）或 `0.0.0.0` | `127.0.0.1` |
| `DEPLOY_GHCR_MIRROR` | 可选：国内服务器 GHCR 镜像加速域名（仍校验原始 `@sha256` 摘要，失败自动回退直连）；留空则直连 `ghcr.io` | `ghcr.nju.edu.cn` |

3. 在 **Environments → production → Secrets** 中配置：

| Secret 名称 | 说明 |
| --- | --- |
| `DEPLOY_SSH_KEY` | 专用部署 SSH 私钥（对应公钥已加入服务器 `authorized_keys`） |
| `DEPLOY_KNOWN_HOSTS` | 经核对指纹的 SSH 主机公钥记录（非 22 端口使用 `[host]:port` 格式） |

也可以直接用 `gh` CLI 从本机文件写入（避免密钥出现在聊天或命令行参数里）：

```powershell
gh variable set DEPLOY_ENABLED --body "true" --repo <owner>/botc-helper
gh variable set DEPLOY_HOST --body "<your-server-host>" --repo <owner>/botc-helper
gh variable set DEPLOY_USER --body "root" --repo <owner>/botc-helper
Get-Content -Raw <部署私钥路径> | gh secret set DEPLOY_SSH_KEY --repo <owner>/botc-helper --env production
Get-Content -Raw <known_hosts路径> | gh secret set DEPLOY_KNOWN_HOSTS --repo <owner>/botc-helper --env production
```

---

## 第四步：日常发布与一键回滚

- **自动发布**：往 `main` 分支 `git push` 后，`CI` 成功会自动触发 `Deploy` 构建推送 GHCR 并上线。
- **手动发布 / 回滚**：GitHub 仓库 → **Actions** → **Deploy** → **Run workflow**（分支选 `main`）：
  - `deploy`：部署当前已通过 CI 的 `main` 提交；
  - `rollback`：使用服务器本地保留的 `botc-helper-previous` 镜像回滚（不依赖过期令牌，也不改动 Git 历史）。
- **服务器本地紧急回滚**：
  ```bash
  BOTC_DEPLOY_ROOT=/srv/botc-helper BOTC_CONTAINER_NAME=botc-helper \
    BOTC_PUBLIC_PORT=8000 BOTC_BIND_ADDRESS=127.0.0.1 \
    bash /path/to/deploy.sh rollback
  ```

---

## 后续待办规划

- **复盘记录独立留存**：当前主动解散房间会删除实时房间状态以释放内存与磁盘；待确定无登录态下的用户/场次识别方案后，再规划独立轻量复盘记录存储（与房间生命周期解耦）。
