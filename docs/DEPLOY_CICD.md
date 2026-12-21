# GitHub Actions + 阿里云 ACR 自动部署指南

本仓库已内置完整的 CI/CD 流水线（[ci.yml](../.github/workflows/ci.yml) 与 [deploy.yml](../.github/workflows/deploy.yml)），推送到 `main` 分支后会自动完成：
1. 运行全部 `pytest` 单元测试；
2. 构建 Docker 镜像并启动临时容器探活 `/healthz` 与 `/api/v1/wiki`（校验 72 角色百科打包完整性）；
3. 推送镜像至阿里云容器镜像服务（ACR）；
4. SSH 登录你的国内阿里云服务器拉取新镜像、优雅重启容器（`stop_grace_period: 15s` 自动落盘房间数据）；
5. 轮询 `/healthz` 探活，若失败自动回滚到上一版本镜像。

---

## 第一步：创建 GitHub 仓库并推送代码

1. 在 GitHub 新建一个仓库（例如 `botc-helper`，公开或私有均可）。
2. 在本地项目根目录执行：
   ```bash
   git remote add origin https://github.com/<你的用户名>/botc-helper.git
   git push -u origin main
   ```

---

## 第二步：开通阿里云容器镜像服务（ACR 个人版）

1. 登录阿里云控制台 → 搜索 **容器镜像服务 ACR** → 开通 **个人版**（免费）。
2. 选择离你 ECS 最近的地域（例如杭州 `cn-hangzhou`、北京 `cn-beijing` 或上海 `cn-shanghai`）。
3. 创建 **命名空间**（例如 `your-ns`），并创建一个仓库 `botc-helper`（建议设为私有）。
4. 在「访问凭证」页面设置固定密码，记录以下 4 个值：
   - `ACR_REGISTRY`：例如 `registry.cn-hangzhou.aliyuncs.com`
   - `ACR_NAMESPACE`：你的命名空间名
   - `ACR_USERNAME`：你的阿里云账号用户名/邮箱
   - `ACR_PASSWORD`：刚设置的 ACR 固定密码

> 如需服务器走 VPC 内网拉取，可在确认 ECS 与 ACR 同地域后将 `ACR_REGISTRY` 换成 `registry-vpc.<region>.aliyuncs.com`（注意 GitHub Actions 在公网运行，推送端仍需公网域名）。

---

## 第三步：准备阿里云服务器目录与 `.env`

SSH 登录你的阿里云服务器：

```bash
# 1. 创建部署与持久化目录
sudo mkdir -p /srv/botc-helper/runtime
sudo chown -R $USER:$USER /srv/botc-helper

# 2. 创建线上 .env（参考仓库根目录 .env.example，密钥/域名仅存服务器，不进 Git）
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
```

确认服务器已安装 Docker 与 Docker Compose 插件（`docker compose version`）。

---

## 第四步：配置 GitHub Actions Secrets

进入 GitHub 仓库 → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**，添加以下 Secrets：

| Secret 名称 | 说明 | 示例 |
| --- | --- | --- |
| `ACR_REGISTRY` | 阿里云 ACR 登录地址 | `registry.cn-hangzhou.aliyuncs.com` |
| `ACR_NAMESPACE` | ACR 命名空间 | `my-botc` |
| `ACR_USERNAME` | ACR 登录用户名 | 阿里云账号/邮箱 |
| `ACR_PASSWORD` | ACR 固定密码 | `******` |
| `DEPLOY_HOST` | 阿里云服务器公网 IP | `47.xx.xx.xx` |
| `DEPLOY_PORT` | SSH 端口（可选，默认 `22`） | `22` |
| `DEPLOY_USER` | SSH 登录用户名 | `root` 或普通部署用户 |
| `DEPLOY_SSH_KEY` | 部署专用 SSH 私钥（对应公钥已写入服务器 `~/.ssh/authorized_keys`） | `-----BEGIN OPENSSH PRIVATE KEY-----...` |
| `DEPLOY_PATH` | 服务器部署路径（可选，默认 `/srv/botc-helper`） | `/srv/botc-helper` |

---

## 第五步：日常发布与一键回滚

- **自动发布**：往 `main` 分支 `git push` 后，`CI` 通过会自动触发 `Deploy to Aliyun`。
- **手动回滚**：进入 GitHub 仓库 → **Actions** → **Deploy to Aliyun** → **Run workflow**，在 `rollback_tag` 输入历史镜像标签（如 `sha-7697ffd`），会跳过构建直接拉取旧镜像重启并完成健康检查。
- **线上状态查看**：
  ```bash
  curl http://127.0.0.1:8000/healthz
  docker logs -f --tail 100 botc-helper
  ```

---

## 后续待办规划

- **复盘记录独立留存**：当前主动解散房间会删除实时房间状态以释放内存与磁盘；待确定无登录态下的用户/场次识别方案后，再规划独立轻量复盘记录存储（与房间生命周期解耦）。
