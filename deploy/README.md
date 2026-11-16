# DevPilot 单机服务器部署

2026-11-08，实际云部署已完成，网站 https://devpilot.lqtoday.top 。服务器专用overlay及ops多文件参数已实现，真实验收见 [云部署记录](../docs/CLOUD_DEPLOYMENT_EXECUTION.md)，登录、启动、续期及备份命令见 [运维手册](../docs/CLOUD_SERVER_OPERATIONS.md)。下面保留通用部署方式，云服务器必须同时指定base与server两份Compose。

更新于 2026-11-07。Next.js standalone、Python API 独立构建，Nginx 提供 HTTPS 同源入口，恢复 worker 默认关闭。以下命令在仓库根目录运行，需要 Docker Engine、Compose 插件和 Python 3.10+（运维脚本）。镜像内使用 Node 24、Python 3.13，以及锁定的 pnpm/uv 和依赖锁文件。

本机没有 Docker Engine，用户安排后续在服务器验收。配置校验、本机生产模式验证与实际镜像构建/容器启动分开记录，见 [执行记录](../frontend/docs/DEPLOYMENT_EXECUTION.md)。此文档不代表已上线。

## 首次配置

```sh
python3 deploy/manage.py init
```

只创建缺失文件，不覆盖既有值。编辑 `deploy/.env`，例如：

```dotenv
APP_ORIGIN=https://devpilot.example.com
HTTPS_BIND=0.0.0.0
HTTPS_PORT=443
MODEL_PROVIDER=deepseek
MODEL_ID=deepseek-flash
MODEL_BASE_URL=https://api.deepseek.com
SEED_DEMO_WORKSPACE=false
GITHUB_REPOSITORY=your-org/your-repo
```

域名需解析到服务器，防火墙开放 HTTPS。APP_ORIGIN 必须与浏览器实际访问的 HTTPS origin 完全一致，包括非标准端口。示例文件默认 `mock`、显式演示快照和 127.0.0.1:8443，仅用于演示。真实 provider 需要对应模型 ID、URL 和密钥；首次 embedding 下载可能较慢，模型缓存保存在独立卷。

将有效域名证书链和私钥分别放到 `deploy/tls/fullchain.pem`、`deploy/tls/privkey.pem` 并安排续期。续期替换文件后执行 `docker compose --env-file deploy/.env exec edge nginx -t`，通过再执行 `docker compose --env-file deploy/.env exec edge nginx -s reload`。正式浏览器验收需受信任证书。

以下文件只保存单个纯文本凭据，可有末尾换行，不能进入前端环境、镜像构建参数、Git 或截图：

| 文件 | 用途 |
|---|---|
| `deploy/secrets/auth_secret` | 初始化生成的 64 位十六进制随机值，用于加密 Web 会话 |
| `deploy/secrets/model_api_key` | 模型凭据，Mock 可留空 |
| `deploy/secrets/github_token` | 可选 GitHub 读取凭据 |
| `deploy/secrets/github_write_token` | 治理写入凭据，不启用写入时留空 |

Linux Compose 文件型 secret 保留宿主权限。backend/frontend 均使用 UID/GID 1000；以 root 初始化时新 secret 文件已归属到 1000。其他安装用户需核对 `ls -ln deploy/secrets`，必要时由管理员执行 `chown 1000:1000 deploy/secrets/*` 和 `chmod 600 deploy/secrets/*`。更新后重新创建相关容器，确保挂载和进程读取新值。AUTH_SECRET 更换会使所有旧 Web 会话失效，后端令牌不会因此撤销。

## 构建、启动与登录

```sh
python3 deploy/manage.py check
docker compose --env-file deploy/.env up -d --build --wait
docker compose --env-file deploy/.env ps
docker compose --env-file deploy/.env logs --tail 100 backend frontend edge
```

仅 edge 发布宿主端口。禁止另外暴露 3000/7777 或将外部服务接入受信任 Compose 网络。Nginx 覆盖 X-Real-IP/转发链，清理外来 Authorization，前端只使用服务端会话里的后端凭据。若前置 CDN/负载均衡器，先设计可信 IP 链，否则来源限流会把上游看作一个来源；不要直接信任浏览器转发头。

SSE 关闭缓冲/缓存，转发 HTTP/1.1，Nginx 读取空闲超时 300 秒。BFF 流式请求自身上限 180 秒，使用既有 GET 事件续读。断线或未知写入结果必须读取原任务，不能重复 POST。参见 [Nginx 代理设置](https://nginx.org/en/docs/http/ngx_http_proxy_module.html) 和 [Compose 健康依赖](https://docs.docker.com/compose/how-tos/startup-order/)。

`/api/health` 验证前端进程；`/api/ready` 验证会话密钥、会话库连接和后端健康响应。后端容器检查另验证数据目录可写。这些检查不代表模型供应商、MCP、embedding 和 GitHub 均已可用，需执行下方服务器验收。

没有默认账号。管理员使用既有 CLI 创建真实身份：

```sh
docker compose --env-file deploy/.env exec backend python -m devpilot.cli --db /data/devpilot.db create-user alice
docker compose --env-file deploy/.env exec backend python -m devpilot.cli --db /data/devpilot.db set-roles alice default developer
docker compose --env-file deploy/.env exec backend python -m devpilot.cli --db /data/devpilot.db issue-token alice --ttl-seconds 86400
```

将最后命令的令牌粘贴到 HTTPS 登录页，不要收集进日志或文档。审批人使用另一个身份分配 `approver`，申请人不能自审。Web 会话固定有效 8 小时，后端令牌更早失效时由 401 撤销 Web 会话。浏览器只持有随机 HttpOnly/Secure/SameSite=Strict ID，退出和轮换删除服务端记录。退出不撤销可独立使用的后端令牌；管理员应使用既有 CLI 撤销能力。

生产默认每来源 15 分钟 10 次登录、每身份每分钟 30 次业务写请求，使用 `WEB_LOGIN_LIMIT`/`WEB_WRITE_LIMIT` 调整。登录超限跳回提示页并附 Retry-After，业务写超限返回 429。计数和会话保存在 SQLite 卷，同机进程共享。跨主机扩容需要独立的共享会话/限流存储，不能通过网络文件系统共享 SQLite。

## 数据、worker 与备份恢复

| 卷 | 内容 |
|---|---|
| `app_data` | SQLite 账本/授权/任务/记忆，workspace、knowledge、vectors |
| `web_sessions` | 加密 Web 会话和限流记录 |
| `embedding_cache` | embedding 模型缓存 |

卷名以 COMPOSE_PROJECT_NAME 为前缀。不要对正式数据使用 `down -v`。默认 Compose 尚未暴露多项目 PROJECTS_FILE：迁移多项目时需另配 registry 挂载和持久路径，不能直接套用本例。

核对写凭据、审批授权和恢复策略后，才显式启用既有 worker：

```sh
docker compose --env-file deploy/.env --profile worker up -d worker
```

worker 可能推进已审批的真实外部写入。恢复后不要将 `dispatching`、`unknown` 当成未发送：先只读 reconcile，禁止重发 POST。

协调备份会停止 edge/frontend/backend/worker，归档三个卷并生成 SHA-256 校验文件，最后只启动原先运行的服务，期间有停机窗口：

```sh
python3 deploy/manage.py backup
```

归档保存在被 Git 忽略的 `deploy/backups`，包含用户私有资料和授权库，应加密离机保存并限制访问。secret/TLS 文件需要独立安全备份，恢复旧会话必须保留原 AUTH_SECRET。校验文件可发现损坏，不是防篡改签名。embedding 缓存可能很大，先确认磁盘空间。中途恢复失败后必须重新建立空目标，不能直接覆盖重试。

恢复要求无运行服务且三个目标卷均为空；脚本验证 SHA-256、路径和类型，拒绝覆盖、越界、归档内链接及特殊文件。备份时HF模型缓存的同卷内部普通文件链接展开成文件快照，越界或目录链接仍拒绝。先在隔离服务器或仓库副本演练，将 deploy/.env 的 COMPOSE_PROJECT_NAME 和端口改为独立值，保留对应 secret：

```sh
docker compose --env-file deploy/.env build backend
python3 deploy/manage.py restore /absolute/path/to/backup.tar.gz
docker compose --env-file deploy/.env up -d --wait
```

先核对身份、任务、审批和知识库，再考虑启用 worker。归档可能包含尚有效的会话；若不应恢复旧登录，启动前轮换 AUTH_SECRET。回滚需恢复匹配版本镜像和数据并验证数据库兼容性，不承诺任意版本降级。

## 服务器验收

1. 配置校验、两个镜像实际构建、容器健康、仅 HTTPS 暴露；记录镜像 ID 和版本。
2. 登录/退出/旧 ID 重放拒绝、Secure Cookie、CSP、双身份/项目隔离，以及重启后的会话和任务。
3. 实际执行任务边运行边显示 SSE，刷新和多轮历史可恢复；缺真实模型凭据时只记 Mock 联调。
4. 跨身份审批、拒绝、冲突、取消/恢复和 unknown 只读核对。真实 GitHub 写入需单独受控授权及结果证据。
5. Memory/Knowledge/MCP 的实际操作、索引和来源，embedding 缓存及目录权限。
6. 停写备份、隔离空卷恢复，逐项对照数据并保留校验值，确认 worker 默认关闭。

本机开发仍见 [前后端启动教程](../docs/LOCAL_STARTUP.md)。
