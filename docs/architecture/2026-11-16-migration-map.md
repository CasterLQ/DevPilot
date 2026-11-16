# 新架构迁移映射与能力保留清单

日期：2026-11-16。依据：旧版保存提交 `53ce8a8` 的源码；本表是目标映射，不表示文件已经移动或实现。

设计入口：[总体设计](../superpowers/specs/2026-11-16-control-plane-engine-design.md)。下文旧 Python 路径省略 `backend/src/devpilot/`，新 Python 路径省略 `devpilot-agent-engine/src/devpilot_engine/`，新 Java 模块省略 `devpilot-control-plane/src/main/java/com/devpilot/control/`。

## 1. Java 重建的业务模块

Java 按业务模块组织 `api/application/domain/infrastructure`，不建立独立的身份、审批、调度微服务。下表的类名用于确定模块边界，具体方法在对应批次计划冻结。

| 旧文件 | 当前职责 | 目标文件/模块 | 迁移要求 |
|---|---|---|---|
| `main.py` | AgentOS app、认证中间件、各业务 router 装配 | `ControlPlaneApplication.java`、`security/SecurityConfiguration.java`；Python `app.py` | 对外业务移 Java；引擎仅内部 API，不开放原生 AgentOS 管理面 |
| `auth/contracts.py`, `auth/service.py`, `auth/policy.py` | 本地身份、令牌摘要、项目角色、授权版本 | `identity/`、`project/` | 重建语义；tenant 进入所有边界；保留禁止自批、实时撤权和最小预览 |
| `projects.py` | 项目/路径/仓库受信任配置 | `project/ProjectConfigurationService.java`；Python `runtime/project_context.py` | Java 为配置权威；引擎受控解析 ID/版本，不接收任意客户端路径 |
| `api.py` 的任务与身份路由 | 任务提交、结果、事件、me | `task/TaskController.java`、`event/TaskStreamController.java`、`identity/MeController.java` | 提交转异步；task 不直接等于 native run；保留 outcome/task_completed |
| `api.py` 的 Memory 路由 | 捕获、列表、更新、删除与鉴权 | `resource/MemoryController.java`；Python `api/memory.py` | Java 鉴权，引擎持有内容权威；request_id 去重，不复制两份可变正文 |
| `product_api.py`, `product_queries.py` | 授权任务/会话列表与筛选分页 | `task/TaskQueryService.java`、`conversation/ConversationQueryService.java` | 从控制库报告/事件投影查询；会话归属、分页与时间窗口重新验证 |
| `insights_api.py`, `insights.py`, `insight_metrics.py` | Dashboard、观测聚合及覆盖口径 | `insight/InsightController.java`、`insight/InsightQueryService.java` | 迁移统计定义；未采集≠0，角色阶段≠provider请求，并行时长不求和 |
| `governance/api.py`, `governance/contracts.py` | 提案、审批、resume/cancel/reconcile 接口 | `governance/ActionController.java`、`governance/ApprovalController.java` | 新状态 DTO；保留 source/report/hash/version 的资格与可见性 |
| `governance/approvals.py` | 固定草案、原生审批交接、角色与版本校验 | `governance/ProposalService.java`、`governance/ApprovalService.java` | 删除对 Agno native approval 的业务依赖；MySQL 状态机为唯一真相 |
| `governance/store.py` | action/guard/operation 与 task/run 持久绑定 | `governance/OperationRepository.java`、`task/AttemptRepository.java` | Flyway 迁移、唯一索引、条件更新；不共享旧表与跨服务写权限 |
| `governance/execution.py` | worker claim、permit、consume、取消、结果账本 | `governance/DispatchPermitService.java`、`governance/OperationService.java` | 复核/消费/进入DISPATCHING在同一MySQL事务；核验撤权竞争顺序 |
| `governance/recovery.py`, `governance/worker.py` | 持久审批恢复、派发推进与unknown核对 | `governance/OperationDispatcher.java`、`governance/ReconciliationService.java` | 不重建 Agno 审批恢复；保留一次派发/只读核对；与分析 attempt 调度分离 |
| `governance/workflow.py` | Agno审批暂停与受控执行步骤 | Java治理状态机；无对应新Python运行文件 | 行为迁移后退役，不在两个服务各维持一套审批 |
| `github_writer.py`, `mcp_writer.py`, `governance/writer_client.py` | 独立writer MCP、真实POST/GET核对 | `integration/github/GitHubIssueWriter.java`、`GitHubIssueReconciler.java` | 受控writer改为Java内部适配器；保留固定主机、仓库、hash与禁POST自动重试 |
| `knowledge_api.py`, `knowledge_resources.py` 的业务部分 | 文档管理、索引job、授权和SQL | `resource/KnowledgeController.java`、`resource/IndexJobService.java` | 元数据Java权威，字节/索引计算Python；上传提交与异步索引具有幂等与失败状态 |
| `mcp_api.py`, `mcp_management.py` 的业务部分 | MCP服务配置、权限、检查历史、调用记录 | `resource/McpController.java`、`resource/McpConfigurationService.java` | 只管理受信任配置；真实发现与调用交给引擎；不开放任意远程地址 |
| `observability.py` 的 task/event SQL 与查询 | task/run映射、业务事件、统一终态 | `task/`、`event/`、`audit/` | 任务终态与可见终止事件同事务；原生run作为关联标识 |
| `cli.py` 的账号/角色命令 | 初始化与本地凭据管理 | `identity/IdentityAdminCommand.java` | 输出必要一次性凭据的受控入口，日志不保留令牌；不得复制旧有效凭据 |

## 2. Python 保留与解耦的执行模块

| 旧文件 | 目标文件/目录 | 保留与改造重点 |
|---|---|---|
| `workflow.py` | `workflow/analysis.py`、`runtime/execution.py` | 保留 Router/Parallel/Loop、工具必须执行、来源合并、有界审核；build_workflow 注入存储/授权/事件依赖，拆除 AuthService/TraceSink/SqliteDb 的构造耦合 |
| `agents.py`, `planning.py` | `workflow/agents.py`、`workflow/planning.py` | 保留计划schema、分支结果、补证上限和能力白名单；不扩大模型权限 |
| `review_guard.py`, `structured_output.py` | `workflow/review_guard.py`、`workflow/structured_output.py` | 保留条目来源守卫、有界更正与失败输出；不借架构迁移宣称修复语义问题 |
| `models.py`, `tool_policy.py` | `model/factory.py`、`model/tool_policy.py` | 保留供应商与受控替身；增加调用授权/租约/配额接口，不移除provider边界预算 |
| `context/contracts.py`, `context/model_guard.py` | `context/contracts.py`、`context/model_guard.py` | 保护块、估算、工具schema预算、压缩；估算与provider usage继续区分 |
| `context/manager.py` | `context/manager.py`、`storage/context_repository.py` | 算法保留；SQLite快照SQL改为引擎库repository；tenant和memory fingerprint进入索引/有效性 |
| `memory/policies.py`, `memory/service.py`, `memory/store.py` | `memory/`、`storage/agno_database.py` | 规则/模型抽取、相关性选择、版本删除保留；MySQLDb注入，owner散列加入tenant |
| `history.py` | `memory/history.py` | 保留目标续接和任务情景元数据；generation有效才能提交，旧偏好不得经历史重新注入 |
| `scope.py`, `contracts.py` | `runtime/scope.py`、`runtime/contracts.py` | 保留作用域模型；拆开业务DTO与引擎运行DTO；移除SQLite scope事实，引入tenant/execution/generation |
| `knowledge.py` | `knowledge/retrieval.py`、`knowledge/index_builder.py` | 保留Dense＋受文件hash约束词面候选；构建新generation后发布，避免原地drop/create当前索引 |
| `knowledge_control.py` | `knowledge/index_versions.py` | 本地FileLock只保护本地文件操作；全局发布资格由持久index_job/generation决定 |
| `knowledge_resources.py` 的文件/计算部分 | `knowledge/documents.py`、`api/knowledge.py` | 安全上传/删除/路径验证，内部请求去重，异步索引，不在HTTP请求内等待首次embedding下载 |
| `mcp_client.py`, `mcp_server.py`, `repository.py` | `tools/mcp_client.py`、`tools/mcp_server.py`、`tools/repository.py` | 真实stdio、schema校验、文件边界、固定GitHub GET主机、重定向/超时/限流语义保留 |
| `mcp_management.py` 的运行部分 | `tools/mcp_inspection.py`、`api/mcp.py` | 只在受信任配置下发现与检查工具，结构化回报Java，不直接写控制库 |
| `events.py`, `observability.py` 的事件/脱敏部分 | `events/contracts.py`、`events/recorder.py`、`events/redaction.py` | 复用事件内容/脱敏理念；存 engine_event/outbox，再由控制面投影；不读取Java业务表 |
| `config.py` | `config.py`、`storage/agno_database.py` | 区分引擎数据库与本地缓存路径；移除sqlite-only校验；调整旧parents目录推导；模型/只读凭据保留服务端 |
| `main.py` 的runtime装配 | `app.py`、`worker.py` | 内部health/ready/artifact/资源API与命令消费者；API和worker可用同镜像不同启动角色 |
| `evaluation/*` | `evaluation/` | 先保留评分器、冻结数据和artifact格式；适配注入/隔离存储与调用记录，不同时优化模型质量 |
| `acceptance.py` | `tests/support/` 或 `scripts/acceptance/` | 评估/演示辅助不暴露为服务功能；按实际引用拆出并保留明确Mock标签 |
| `cli.py` 的索引/演示部分 | `scripts/` | 按用途拆分；旧业务身份命令不进入引擎 |

新增引擎边界：`messaging/consumer.py`、`messaging/outbox.py`、`storage/execution_repository.py`、`runtime/leases.py`、`runtime/authorization.py`、`api/artifacts.py`。这些是计划路径，本轮尚未创建。

## 3. 前端与部署映射

| 当前路径 | 目标处理 |
|---|---|
| `frontend/src/features/*`、components、styles | 尽量保留产品与主题；逐页适配新状态和服务，不重建一个简化演示UI |
| `frontend/src/services/*`, `types/*` | 从Java `/api/v1` 返回的任务/审批/资源DTO适配；运行结束与业务完成继续分开 |
| `frontend/src/app/api/proxy/[...path]/route.ts` | 上游改为Java；保留方法白名单、同源和响应边界；不绕过Java直连引擎 |
| `frontend/src/app/api/session/*`, `lib/server/session.ts` | 与Java会话交换/透传Cookie；不再保存一份独立权限事实 |
| `frontend/src/lib/server/web-session-store.ts`, `rate-limit.ts` | 退役node:sqlite会话/计数；迁入Java Spring Session Redis与统一限流，验证退出重放和跨实例会话 |
| `frontend/src/hooks/use-task-stream.ts`, `services/events.ts` | 使用Java持久event_id/游标；重连、跨任务拒绝、撤权、增量去重 |
| `frontend/tests/`, `e2e/`, `e2e-production/` | 复用有价值断言；替换fixture/API；保留Mock、真实后端、真实模型的证据分类 |
| 根 `docker-compose.yml`, `deploy/compose.server.yml` | M1新增规范入口 `deploy/docker-compose.yml`；旧入口在M7切换时退役/更新指引，避免同名project覆盖旧服务 |
| `deploy/docker/backend.Dockerfile`, `backend_entrypoint.py` | 改为独立Java/Python镜像与secret装载；Java独占GitHub写凭据 |
| `deploy/manage.py`, `release.py`, certificates/systemd/nginx | 保留允许清单、hash打包、TLS/续期/SSE反缓冲思路；路径/服务名/健康检查重新适配 |
| `deploy/docker/volume_archive.py` | SQLite卷归档机制不能照搬；改为两库协调备份＋文件版本清单＋恢复禁写门禁 |
| `docs/*`, `backend/docs/*`, `frontend/docs/*` | 历史验收保留日期/版本；新架构增加单一入口，不能把旧通过标记挪成新架构通过 |
| `backend/evals/p3_v1/` 与 `artifacts/` | 冻结集随引擎迁移；忽略的历史产物原位保留，不批量移动、上传或修改 |

## 4. 现有页面能力的验收归属

| 页面/流程 | 首次新架构可用批次 | 最终要求 |
|---|---|---|
| 登录、项目切换、角色显示 | M2基础、M4浏览器验收 | Cookie/退出重放/跨项目清缓存/连接撤权 |
| 工作台分析、报告、轨迹与续聊 | M3后端、M4浏览器 | 多轮目标/记忆/知识/来源、SSE断连恢复 |
| Task Center / Dashboard / Observability | M4 | 权限后筛选分页、真实汇总、usage缺失与并行耗时口径 |
| Memory / Knowledge / MCP | M4 | 内容版本、上传/删除/索引/检索、受信任工具检查和隔离 |
| 提案/审批/恢复/取消/核对 | M5 | 完整不可变预览，另一身份决定，unknown不盲重发 |
| Webhook | M6（新增） | 验签、投递去重、事件/action白名单、配置范围、回环防护 |

M2只证明消息与状态闭环，M3只证明引擎接入，均不得提前宣称现有产品能力全部迁移。

## 5. 需要优先消除的实际耦合

1. `workflow.py:181` 直接构造 SqliteDb、MemoryService、ContextManager、TraceSink，并在工具前查本地AuthService。先定义注入接口，再抽取执行代码。
2. `context/manager.py` 内置快照表DDL/SQL；换Agno数据库并不会自动迁移它。
3. `governance/execution.py:272` 将guard消费和operation派发置于一个事务；Java需要重建同等原子边界。
4. `knowledge.py` 当前重建先drop旧表；扩容前改成新版本构建和受控发布。
5. `frontend/src/lib/server/web-session-store.ts` 使用node:sqlite；必须纳入整套SQLite退出清单。
6. 历史API、原生run与业务task混合返回；跨服务协议必须区分task/execution/attempt，防止旧worker回写新任务状态。

## 6. 本轮边界

本表的目标路径是规划，尚未创建服务脚手架、变更数据库或执行线上迁移。后续每批记录实际改动、命令与结果、剩余限制及下一入口。
