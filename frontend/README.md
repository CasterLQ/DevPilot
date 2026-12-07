# DevPilot Frontend

2026-11-16，Java 控制面接入第四批已完成。新增 M5 治理动作/审批账本、M6 Token 配额及管理员诊断与 Webhook 投递统计，均调用真实 `/api/v1` API。类型检查、lint、定向合同测试和生产构建通过；第四批未做 VM 浏览器联调。详见 [第四批记录](docs/M4_BATCH4_EXECUTION.md) 与 [后端同步项](../docs/architecture/M4_FRONTEND_BACKEND_SYNC.md)。下文旧版云发布及各模块验收记录对应旧 Python 架构。

云部署已完成：https://devpilot.lqtoday.top 。登录令牌读取与服务器启动/备份命令见 [运维手册](../docs/CLOUD_SERVER_OPERATIONS.md)，真实验收边界见 [云部署记录](../docs/CLOUD_DEPLOYMENT_EXECUTION.md)。

前端内部设计和实施计划位于 `docs/`；前后端契约、联调和进度同步从 [项目共享 docs](../docs/README.md) 进入。

独立的 Next.js App Router + React + TypeScript 前端，通过同源 BFF 连接 Java 控制面。Python Agent 引擎由控制面调度。需求为工作区根目录 `DevPilot_Frontend_Codex_Spec.md`，参考图位于 `docs/picture_reference/`。

## 当前状态

2026-11-07，Dashboard单授权快照与跨任务观测聚合、覆盖/独立耗时/UTC趋势及筛选已接真实后端，见 [补全记录](docs/INSIGHTS_COMPLETION_EXECUTION.md)。当前核心页面包括工作台、任务/审批、Memory/Knowledge/MCP、Dashboard和单任务/跨任务观测。独立Dockerfiles、单机Compose、HTTPS/SSE、可撤销Web会话、限流及备份入口也已配置；服务器容器验收按用户安排后续进行，见 [部署教程](../deploy/README.md)。以下保留历史记录，以 [实施状态](docs/IMPLEMENTATION_STATUS.md) 为准。

2026-11-06，P4.2第二批已接工作台分析报告的提案入口、同键恢复和完整固定快照。GitHub模式且首项问题证据合法的已完成报告提供入口，已有提案优先读取。验证和恢复限制见 [第二批执行记录](docs/P42_BATCH2_EXECUTION.md)。下一批为审批与执行结果闭环。

2026-11-06，P4.2第一批契约与统一请求层已完成。MCP资源子批次已接真实清单、工具发现、主动检查与本人调用历史，支持角色/项目隔离、筛选分页及390px布局。当次测试和真实stdio联调范围见 [MCP前端执行记录](docs/P43_MCP_EXECUTION.md)，后端适配问题见 [MCP共享同步](../docs/P43_MCP_FRONTEND_SYNC.md)。

2026-11-05，**P4.1及B2/F0工作台工程范围验收通过**。服务器历史、搜索分页、刷新/重新登录恢复、继续多轮和授权拒绝清理已接真实后端+BFF。71项前端测试、11个Chromium场景、lint/build/typecheck通过。验收使用Mock与隔离夹具，P3冻结质量状态为未通过。详见 [P4.1执行记录](docs/P41_EXECUTION.md)。

后端 P2.0–P2.6 当前约定范围已整体验收通过，治理 writer/worker、恢复/取消/核对、持久 SSE 和审计可直接复用。B1 已完成类型与生命周期适配；下一批接续P4.2/B3治理与任务管理。见 [后续实施计划](docs/superpowers/plans/2026-11-04-frontend-p2-integration.md) 和 [API 契约](docs/API_INTEGRATION.md)。

当前工作台历史由服务器授权会话读取，支持GET事件补读、手动恢复与真实多轮续接。Zustand用于身份/项目UI状态，流协议沿用业务SSE。完整聚合、企业SSO及服务器部署验收分别推进，不能从既有核心页面推定全部产品门禁通过。

详见 [实施状态](docs/IMPLEMENTATION_STATUS.md)、[接口核查](docs/BACKEND_AUDIT.md)、[产品设计](docs/superpowers/specs/2026-11-04-frontend-design.md) 和 [实施计划](docs/superpowers/plans/2026-11-04-frontend-product.md)。

## 本地开发

本轮使用 Node 24.18.0 / pnpm 11.25.0，依赖以 package.json、pnpm-lock.yaml 为准。

```powershell
Set-Location frontend
pnpm install --frozen-lockfile
Copy-Item .env.example .env.local
```

编辑 `.env.local`。Next.js 开发服务默认使用 development 环境。

```dotenv
BACKEND_INTERNAL_URL=http://127.0.0.1:38080
APP_ORIGIN=http://localhost:3000
CONTROL_SESSION_COOKIE=SESSION
WEB_RATE_LIMIT_DB=.data/rate-limits.db
```

连接现有虚拟机时，先在独立终端建立 Java 端口转发。

```powershell
ssh -N -L 38080:127.0.0.1:38080 lqtoday@192.168.88.128
```

Java 的本地 HTTP 联调需配置 `DEVPILOT_SECURE_COOKIE=false`，其初始化和凭据位置见 [M1 运行说明](../deploy/m1/README.md)。使用个人业务 Bearer 令牌在登录页换取 Java 会话，Cookie 为 HttpOnly。Cookie 变更请求自动获取 Java CSRF token。Java / Redis 管理登录状态，前端 SQLite 仅保留限流计数。

```powershell
pnpm dev
```

访问 `http://localhost:3000`。健康检查通过 `/api/ready` 查询 Java `/actuator/health/readiness`。

## 检查与构建

```powershell
pnpm exec next typegen
pnpm typecheck
pnpm lint
pnpm test
pnpm build
```

以下为旧 Python 架构的隔离浏览器测试命令，待对应模块迁移后再更新。首次先在 `backend/` 执行 `uv sync --locked`，再在 `frontend/` 执行：

```powershell
pnpm exec playwright install chromium
pnpm test:e2e -- workspace.spec.ts
```

测试自动在 `127.0.0.1:7791` 启动真实后端、`127.0.0.1:3100` 启动独立 BFF，端口被占用会停止而不复用未知服务。使用临时用户/数据库/向量库、明确 Mock 模型和测试专用持久事件夹具，不读取用户 `.env` 或运行外部写入。浏览器 trace 关闭以避免记录登录表单凭据，结果/截图位于 `test-results/`，运行日志见项目根 `artifacts/`。

`pnpm start` 启动生产构建；生产 Cookie 要求 HTTPS。尚无经过验收的 Compose 一键部署。请串行执行 build、typecheck 与 E2E，以免 Next 自动生成的路由类型互相覆盖。

## 代码组织与能力来源

- `src/app/`：页面、布局、登录及 BFF。
- `src/lib/server/`：Java 会话 Cookie 转发、业务代理白名单和限流计数。
- `src/services/`：任务请求、SSE adapter。
- `src/features/`：工作台、任务、审批、记忆。
- `src/components/`、`src/styles/`：共享 Shell、状态和样式。
- `src/types/`：手工维护的接口类型，尚未自动从 OpenAPI 生成。
- `tests/`：已有单元/组件测试。

Agent、模型、MCP、检索和运行持久化复用后端 Agno/AgentOS；身份、项目授权、任务事件及治理审批复用 DevPilot 业务 API。当前协议是业务 SSE，未启用 AG-UI，不向浏览器开放 AgentOS 原生管理接口。

## 旧版安全与功能边界记录

以下描述对应旧 Python 架构，当前会话实现以本文开头的 Java 接入说明为准。

业务令牌由服务端校验并加密封装到 HttpOnly Cookie，不存 localStorage；AUTH_SECRET、BACKEND_INTERNAL_URL 仅供服务端。Cookie 是有时限的加密令牌封装，退出清除 Cookie 不等于服务端撤销令牌。BFF 错误脱敏和任务跨用户浏览器拒绝已验证；生产可撤销会话、限流、CSP 和构建产物秘密扫描仍待 B8。

断开事件连接不等于取消后端任务；批准不等于外部工具执行成功。任务状态、业务完成与执行结果分别展示。自动 GET 重连已通过隔离后端+BFF测试；完整历史/真实在线模型和生产验收仍待后续。
