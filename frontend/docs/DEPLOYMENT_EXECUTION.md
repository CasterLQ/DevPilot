# 第六项：部署准备执行记录

2026-11-07。按用户“推进6”执行，并按“服务器有 Docker，本机不急”保留服务器容器验收。使用 executing-plans、test-driven-development 和 verification-before-completion；计划见 [部署计划](superpowers/plans/2026-11-07-deployment-frontend.md)。

## 实现

独立 frontend/Dockerfile 与 deploy/docker/backend.Dockerfile，根 Compose 组合 API、Web、HTTPS edge 和可选 worker；API/worker 共享应用卷，Web 会话和 embedding 缓存独立持久化。只暴露 HTTPS，不新增后端产品 API。构建上下文排除真实环境、凭据、数据库、向量、依赖与本机产物。

Web 会话由加密 Cookie 升级为随机 ID、服务端 SQLite 加密 Bearer，Cookie 固定 8 小时，登录轮换、退出、后端401撤销。旧 Cookie 需重登。AUTH_SECRET 支持文件注入；生产 nonce CSP、固定窗口登录/敏感写限流、存储和后端健康就绪检查已经接入。此处是既有业务令牌登录，未实现密码注册或企业 SSO。

部署脚本提供不覆盖初始化、Compose 检查、协调停机备份与空卷恢复。恢复先验证全部成员，拒绝覆盖、越界、软链接及特殊文件；worker 默认关闭，不重放未知写入。操作和服务器验收见 [部署教程](../../deploy/README.md)。

## 验证证据

日志位于被忽略的 `artifacts/deployment-frontend/`，避免把测试凭据、私钥和运行数据库纳入版本库。

| 检查 | 本轮结果 |
|---|---|
| 前端单元/组件 | 35 文件、232 项通过；新增4项关键安全检查 |
| ESLint、TypeScript、生产构建 | 通过，分别保留 lint-final/typecheck-final/build-final 日志 |
| 归档安全与恢复边界 | 3 项通过；包括正常往返/非空拒绝、越界/链接拒绝、特殊文件备份反例 |
| Compose 全部 profiles 配置 | 官方独立 Compose v5.7.0 CLI，下载 SHA-256 匹配，`config --quiet` 通过；未连接 Engine |
| 本机生产 HTTPS 烟测 | standalone 两个真实进程共享会话库，真实隔离后端、Mock 模型和测试 TLS 代理；1 场景通过 |
| 既有工作台回归 | 1 场景通过，三轮持久任务、刷新、历史和重新登录 |

生产烟测验证 CSP nonce 与实际脚本执行、Secure/HttpOnly/Strict Cookie、真实 POST SSE、持久任务 GET、刷新，以及退出后第二前端进程重放旧 ID 得401；同时确认独立后端令牌仍有效。最终重跑通过日志为 production-verified.log。TLS 使用本机自签名测试证书，代理是专用 Node 测试传输，不是部署 Nginx 容器。凭据仅在隔离 fixture 中，teardown 删除 manifest；没有读取用户真实 .env。

初始全量检查暴露两个登录测试缺少 Next cookies 请求上下文，已改为 Node 环境/隔离会话库并显式模拟 cookies；另一个历史失败是侧栏测试仍断言旧 Dashboard 占位文案，已更新为实际授权范围提示，未改产品实现。会话核心测试先观察缺模块失败，再通过。独立审查提出特殊文件备份不可恢复问题，新增反例先失败，备份过滤复用恢复规则后3项通过。审查未保留其他重要问题。

生产构建重跑会清空 standalone 内手动复制的资源，曾导致本机烟测资源准备不完整；已由生产 Playwright 配置统一使用 Node cpSync 复制 static/public，避免 PowerShell Copy-Item 目录布局差异。服务器镜像的 COPY 明确包含两类资源。

## 复现入口

```powershell
# 在 frontend 运行常规门禁
pnpm test
pnpm lint
pnpm build
pnpm typecheck
# 生产浏览器夹具（Windows，本机 backend/.venv 和 embedding 缓存已就绪）
# 先生成 localhost 自签名证书，仅用于测试，再设置两个绝对文件路径。
$env:SMOKE_TLS_KEY = '绝对路径/key.pem'
$env:SMOKE_TLS_CERT = '绝对路径/cert.pem'
pnpm exec playwright test --config playwright.production.config.ts
```

从仓库根运行 `python -m unittest discover -s deploy/tests -v` 可复现归档边界检查。普通开发仍用 [启动教程](../../docs/LOCAL_STARTUP.md)。

## 决策和待验收

- 用户明确 Docker 延后服务器验收，因此不安装 Docker/WSL；本机 HTTPS/多进程结果不能证明 Linux 镜像、Nginx 或生产负载通过。
- 开始时保留原文件/hash；之后工作区已由其他操作形成 main/有效 HEAD。继续限定本批文件，不切共享分支、不暂存、不提交、不改 Python 业务；当前差异以实际 Git 状态为准。
- SQLite 会话针对同机进程，不支持多机 HA。未来扩容需更换共享存储；本轮不引入 Redis。
- 停写备份有停机窗口，secret/TLS 独立备份；真实容器卷恢复、真实模型、真实外部写入和生产上线尚未验收。没有未处理的次要审查项。

后续后端需求及聚合接口接收状态统一见 [共享同步](../../docs/DEPLOYMENT_FRONTEND_BACKEND_SYNC.md)。
