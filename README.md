> **2026-12 工程化升级（Phase 0–4 全部交付并通过 VM 实机联调）**：
> - **Phase 0（基线与 CI）**：清理旧版前端测试并全部迁至 `/api/v1`（36 文件 / 177 用例），新增四路 GitHub Actions CI（[ci.yml](.github/workflows/ci.yml)）。
> - **Phase 1（深度代码/PR 协作与安全护栏）**：扩展至 12 个只读 MCP 工具（`read_file_lines` / `grep_symbol` / `find_references` / `git_diff_summary` / `github_open_prs` / `github_pr_diff`），支持多步自主代码探索、行级引用 `file:...:L...-L...` 与间接提示词注入检测/脱敏（[PHASE1_CODE_PR_AGENT.md](docs/architecture/execution/PHASE1_CODE_PR_AGENT.md)）。
> - **Phase 2（Milvus v3 增量 RAG + 上下文工程 + 长期记忆）**：Markdown/代码结构化分块、Milvus v3 增量同步 + Okapi BM25 + RRF + Cross-Encoder 重排、Tokenizer 精确预算与 Observation Masking / 前缀缓存哈希、混合语义+时间衰减长期记忆（[PHASE2_RAG_CONTEXT_MEMORY.md](docs/architecture/execution/PHASE2_RAG_CONTEXT_MEMORY.md)）。
> - **Phase 3（流式体验 + 多模型分层路由 + 步骤级 Checkpoint）**：跨语言 v1 契约新增 `execution.output_delta.v1` 聚合流式事件与前端实时草稿渲染、角色分层路由（`fast`/`reasoning`）+ 429/5xx 退避重试与备用模型故障转移、MySQL Schema v6 `m7_step_checkpoint` 崩溃断点续跑（实测跳过前序步骤减少 75% 模型调用）（[PHASE3_RUNTIME_STREAMING_CHECKPOINT.md](docs/architecture/execution/PHASE3_RUNTIME_STREAMING_CHECKPOINT.md)）。
> - **Phase 4（OpenInference OTLP Tracing + EvalOps 回归门禁）**：W3C TraceContext + OpenInference 链路追踪（支持 Arize Phoenix / Langfuse OTLP/HTTP 与脱敏摘要）与 12 用例 5 维度 EvalOps 评测运行器及 CI 回归门禁（[PHASE4_TRACING_EVALOPS.md](docs/architecture/execution/PHASE4_TRACING_EVALOPS.md)）。离线验收均诚实标记为 `harness_verified_only`，真实付费模型 P3 语义质量可通过 `python -m devpilot_engine.evals.runner --provider deepseek|openai` 一键触发评测。

> 2026-11-17 迁移后最终联调通过：11组真实浏览器检查覆盖登录、知识上传检索、记忆版本、任务/报告/刷新、取消、删除和退出失效；SQL核对任务绑定新知识版本，报告实际引用新文档，5次mock调用、22条连续事件、额度交付完成。见[最终联调记录](docs/architecture/execution/FINAL_INTEGRATION_20261117.md)。GitHub写入保持关闭，没有新增付费模型调用。

> 2026-11-17 Java数据访问第二阶段完成并部署VM：原22个类的163处业务访问已全部迁入MyBatis-Plus Mapper，生产业务JdbcTemplate清零；17项定向检查、12个BFF响应对比、20组审批夹具及任务/SSE/Outbox/3MiB上传/会话删除链路通过，未新增付费模型调用或真实GitHub写入。见[第二批记录](docs/architecture/execution/MYBATIS_PHASE2_20261117.md)，前端API保持兼容。

> 2026-11-17 Java数据访问迁移第一阶段完成并部署VM：MyBatis-Plus3.5.18与JdbcTemplate共用事务，4个业务入口的18处访问已迁入Mapper；15项定向检查、12个BFF响应对比及3MiB上传/会话删除复验通过。余下18个类的145处访问留待第二阶段。见[迁移记录](docs/architecture/execution/MYBATIS_PHASE1_20261117.md)和[两阶段计划](docs/superpowers/plans/2026-11-17-mybatis-plus-migration.md)。

> 2026-11-16 新架构已完成 M6 后端：tenant/project配额预留与持久结算、GitHub Webhook验签去重/可信映射、作用域诊断已部署，13组真实服务门禁通过。见 [M6验收](docs/architecture/execution/M6_ACCEPTANCE.md)、[运行](deploy/m6/README.md)、[接口与前端交接](docs/architecture/M6_QUOTA_WEBHOOK_API.md)。手动/Webhook任务通过真实Agno离线模型执行，主环境Webhook和GitHub writer仍关闭，没有新增付费模型或真实GitHub写入。M4–M6前端适配/浏览器门禁保持独立对话，下一批M7部署恢复交付。M3一次真实模型只读任务成功（5/8次请求，逐请求Token用量不可用）。下文及旧 `backend/` 保留历史版本能力，P3冻结语义验收仍未通过。

> 2026-11-06后端当前进度为P4.3 Memory、Knowledge、受信任MCP只读管理三个资源子批次已交付。MCP相关83项回归及静态检查通过，前端独立对话接续资源浏览器验收。当前接口见 [MCP契约](docs/P43_MCP_API_CONTRACT.md)，证据见 [MCP记录](backend/docs/P43_MCP_EXECUTION.md)，下一后端计划可进入P4.4单机Compose准备。P3冻结质量状态为未通过，下文保留历史记录。

> 2026-11-06后端当前进度为P4.3 Memory及Knowledge子批次完成，下一子批次为受信任MCP只读管理。Knowledge相关回归88项通过，恢复后4项定向复验及静态检查通过。前端由独立对话接续资源浏览器验收，P3冻结质量状态为未通过。当前结果见 [Knowledge记录](backend/docs/P43_KNOWLEDGE_EXECUTION.md) 和 [接口契约](docs/P43_KNOWLEDGE_API_CONTRACT.md)。下文保留各阶段历史进度。

> 2026-11-05，P4.2后端查询适配已交付，任务筛选与审批授权分页通过121项相关回归及静态检查。前端由另一对话接续治理与任务中心，P4.2整体验收待浏览器证据。既有P4.0/P4.1工程成果和单机Compose目标按阶段推进，P3冻结质量状态为未通过。当前入口见 [P4.2共同契约](docs/P42_BACKEND_FRONTEND_CONTRACT.md) 和 [后端记录](backend/docs/P42_EXECUTION.md)。

# DevPilot — 企业研发协作多智能体平台

> 2026-11-04 当前状态：**P2.0–P2.6 当前约定范围整体验收通过**。两套环境均 273 passed、1 skipped、1 warning；13 场景故障矩阵、P1 离线回归及真实 GitHub 审批写入/重启防重复闭环通过。见 [P2 整体验收](backend/docs/P2_ACCEPTANCE.md) 和 [P2.6 执行记录](backend/docs/P26_EXECUTION.md)。下方各 P2.2/P2.5 描述保留为历史快照；下一阶段为 P3 质量评估规划。

> 2026-11-04 追加：P2.3/P2.4 的受控 writer MCP、一次性操作账本、恢复 worker、取消/到期与只读核对已实现；P2.5 完成持久事件重连与治理审计，见 [P2.3/P2.4 执行记录](backend/docs/P23_P24_EXECUTION.md) 和 [P2.5 执行记录](backend/docs/P25_EXECUTION.md)。P2 整体仍未完成，下一批为 P2.6；尚未验收真实 GitHub 写入。

项目采用前后端分离目录：Python 后端在 `backend/`，Next.js 前端工作区在 `frontend/`，部署配置预留在 `deploy/`。后端开发文档位于 `backend/docs/`，前端开发文档位于 `frontend/docs/`，根目录 [docs](docs/README.md) 保存前后端契约、联调与进度同步信息。**下文所有 Python/uv 命令均在 `DevPilot/backend` 中执行**；从根目录先 `cd backend`。也可在根目录使用 `uv run --locked --directory backend ...`。原工程迁移记录见 [后端布局说明](backend/docs/BACKEND_LAYOUT_MIGRATION.md)。

基于 **Agno + AgentOS** 的研发分析 MVP：结合项目文档和仓库提交/Issue，生成带来源的优先问题报告。当前 P0、P1.1–P1.6 已交付，P1 整体验收通过（2026-11-04）；默认示例使用明确标记的离线 Mock 模型及仓库快照，配置仓库后通过 MCP 读取真实 GitHub。**文档向量检索、MCP 子进程通信、Agno Agent 工具调用和 SQLite 持久化均真实执行**。

在线模型按用户选择接入 DeepSeek Flash，模型 ID 为 `deepseek-flash`。已完成真实 GitHub＋DeepSeek 的只读分析与持久化联调；P0 的 HTTP/SSE 验证记录继续保留。各批次验证范围及限制见验收记录。

项目文档：[长期目标与验收基准](backend/docs/LONG_TERM_GOALS_AND_ACCEPTANCE.md) · [P0 验收记录](backend/docs/P0_ACCEPTANCE.md)。后续 P1–P4 建设以长期基准为准；当前运行方式见本文和 [后端 README](backend/README.md)。

本机启动前后端、首次环境准备和登录令牌步骤见[本地启动指南](docs/LOCAL_STARTUP.md)。

P1 文档：[设计草案](backend/docs/superpowers/specs/2026-11-03-p1-design.md) · [分批实施计划](backend/docs/superpowers/plans/2026-11-03-p1.md) · [执行与验收记录](backend/docs/P1_ACCEPTANCE.md) · [项目交接](backend/docs/SESSION_HANDOFF.md)。P1.1 实现记忆与续聊；P1.2 增加上下文管理；P1.3 增加真实只读工具；P1.4 增加计划/并行/有限复核；P1.5 增加任务追踪查询与业务 SSE；P1.6 完成统一验收与面试说明。最终主环境与独立虚拟环境均为 **122 passed、1 skipped、1 warning**；两套离线场景与 DeepSeek Flash＋真实 GitHub 总验收通过，强制反馈分支单独标为 controlled_mock。

P2 文档：[设计与任务划分](backend/docs/superpowers/specs/2026-11-04-p2-design.md) · [原生契约预检](backend/docs/P20_EXECUTION.md) · [P2.1/P2.2 联合执行记录](backend/docs/P21_P22_EXECUTION.md)。P2.0 已通过；当前已接入本地 Bearer 认证、项目角色、不可变动作快照和原生持久审批，最终门禁见联合执行记录。**批准仅进入 ready / PENDING，原生运行仍 PAUSED；尚无 GitHub 写入、恢复 worker 或取消系统。**

> 上一段是 P2.1/P2.2 阶段快照。当前 P2.3/P2.4 已增加受控 writer/恢复/取消，P2.5 已增加统一结果和持久 GET SSE；P2 整体未完成，下一批 P2.6，仍未验收真实 GitHub 写入。

P1 整体场景门禁：`uv run --locked python scripts/accept_p1.py --mode offline --output ../artifacts/p1-offline.json`；配置真实供应商后显式执行 `--mode live --output ../artifacts/p1-live.json`。每次创建唯一证据目录，串联跨进程记忆/项目隔离/更新删除、上下文压缩重建与超预算拒绝、真实 HTTP/SSE/MCP 和有限复核；清单关联来源文件与 SHA256，失败即停止并保留失败清单/脱敏诊断。live 模式中的强制缺口复核仍明确标为 controlled_mock，其他模型阶段必须为真实供应商，仓库必须为真实 GitHub。场景门禁不替代完整 pytest、ruff 与独立虚拟环境复现。

完整记忆矩阵也可单独执行：`uv run --locked python scripts/demo_p1_memory.py --provider mock --isolated --matrix --output ../artifacts/p1-memory-matrix.json`。它验证两个用户的相反偏好、同用户两项目的实际上下文事实、同名知识文档隔离/版本/删除、偏好更新和删除后续聊。当前实现和证据边界的面试说明见 [INTERVIEW_NOTES](INTERVIEW_NOTES.md)。

P1.5 HTTP/SSE 演示：`uv run --locked python scripts/accept_p15.py --mode mock --output ../artifacts/p15-http-mock-final.json`；真实 DeepSeek＋GitHub 使用 `--mode live --output ../artifacts/p15-http-live-final.json`。脚本在独立子进程、临时数据和临时 localhost 端口上运行真实 HTTP 服务，验证知识 JSON、仓库 SSE、任务查询、子工具事件、作用域拒绝与 SQLite 结果。不会启动长期驻留服务。

业务接口均要求 `Authorization: Bearer <本地访问令牌>`。`POST /devpilot/tasks` 接受 JSON message、project_id、可选 session_id 与 stream；兼容 user_id 必须与认证主体一致，省略时由服务端填写；JSON 返回 task_id/run_id/session_id、status、outcome、task_completed、content 与 events。`GET /devpilot/tasks/{task_id}?project_id=...` 先验证服务端任务绑定，再返回当前进度或持久化结果；运行中 status=RUNNING、content=null。历史 P0 无绑定记录不自动开放为任务查询。

`stream=true` 返回业务 SSE，含 task_started、上下文、模型阶段、工具子调用、计划、复核和最终 task_completed/task_failed，event_id 与数据库一致；终止事件的 result 包含同一查询视图（省略 events 以避免重复）。task_completed 事件表示执行结束，业务是否完成仍以 result.task_completed/outcome 为准。阶段异常终止发送 task_failed、status=ERROR，JSON 模式则返回 HTTP 500 和可查询的失败任务标识；无效输入/作用域在开始执行前拒绝。断开 SSE 后任务在当前进程继续，可用 X-Task-ID 响应头或首事件中的标识查询；不提供进程重启后的执行恢复或 Last-Event-ID 自动重放。

追踪中的 model_started/model_completed/model_failed 度量一次角色 Agent 调用（包含工具耗时），复用原生 metrics 与实际 model_id；不等于单个供应商 HTTP 请求计数。内部 MCP 调用单独保存 tool 事件；context_prepared 单独保存估算、manifest 与来源引用，usage 使用原生 provider/Agent metrics。并行阶段可能交叠，不应累加各层 duration 当作总耗时。SQLite 仅增量添加任务绑定与摘要事件表，完整报告继续来自原生运行存储；没有额外复制模型原始消息。

P1.4 演示：`uv run --locked python scripts/accept_p14.py --mode mock --output ../artifacts/p14-mock-final.json`（离线模型和仓库快照）；真实模型＋GitHub 使用 `--mode live --output ../artifacts/p14-live-final.json`。演示在临时目录验证纯记忆保存、知识路径跳过 Developer、仓库路径和无证据时明确返回不足，并核对持久化报告。

请求路径：纯偏好表达走 `memory_only`；知识任务走 Planner → Research → Reviewer；仓库任务走 Planner → 原生 Parallel（Research、Developer）→ 合并 → Reviewer。模型生成受约束 `TaskPlan`，服务端验证路由与动作/依赖白名单，不允许新权限。当前知识/仓库意图由有限规则约束，模糊目标沿用默认仓库分析。混合请求先保存有效偏好，再执行分析。模型提出有效证据缺口时最多补一轮本地知识查询，再审核一次；总 Reviewer 最多两次。未知引用、schema 或权限错误直接失败。

判断业务完成应使用 `outcome` 和 `task_completed`：`completed/true` 与 `insufficient_evidence/false`、`needs_clarification/false` 明确区分。框架正常返回或 SSE `WorkflowCompleted` 不能单独证明任务完成。报告保留 P0 issues/evidence/recommendation，增量包含 plan、route、review_rounds、supplemental_rounds、missing_evidence。trace 为确定性逻辑角色顺序，不表示并行分支的实际先后时间。

P1.3 真实联调：`uv run --locked python scripts/accept_p13.py --mode live --output ../artifacts/p13-github-live-final.json`。默认只读公开仓库 `agno-agi/agno`，可用 `--repository owner/repo` 指定受信任仓库。`--mode mock` 仅将模型改为离线替身，GitHub 查询仍是真实请求。演示使用临时工作区/知识库/SQLite，不修改用户项目数据；Windows 下由父进程在子进程结束后清理资源。

正式运行时，在 `.env` 增加 `GITHUB_REPOSITORY=owner/repo`；留空继续使用带 Mock 标记的本地快照。`GITHUB_TOKEN` 可选，仅传入 MCP 服务端，用于权限或额度；模型不能修改仓库、API 主机或提交任意 URL。报告包含 `repository_mode`，真实查询失败会中止，不回退 Mock。工具每次接收 1–20 条上限，工作流读取最近 5 条提交和首批 5 条开放记录，过滤 PR 后的 Issue 可能不足 5 条。

P1.2 演示：`uv run --locked python scripts/demo_p12_context.py --mode mock`；显式真实模型验收使用 `--mode live --output ../artifacts/p12-context-live-final.json`。程序使用两个独立子进程和临时 SQLite 数据库，验证相关记忆选择、摘要、原生工具压缩、重建后的模型调用、删除后快照失效和超预算拒绝。

上下文配置：输入估算预算 `CONTEXT_TOKEN_BUDGET=12000`，在 `CONTEXT_COMPRESS_RATIO=0.8` 阈值摘要/裁剪；工具结果目标 `TOOL_RESULT_TOKEN_BUDGET=2000`；输出上限单独使用 `MODEL_MAX_OUTPUT_TOKENS=2048`；最多召回 `MEMORY_RECALL_LIMIT=5` 条。计数复用 Agno，本环境缺少 tiktoken 时采用其字符启发式估算；估算不保证等于供应商 Token 数或账单。实际模型输入在每个 provider 调用边界重新检查，无法放入的必要目标/约束会明确失败。

报告的 `context_manifest` 包含四角色的来源选择、裁剪动作、分类估算、快照 ID、实际调用预算检查及 provider usage。快照保存在同一 SQLite 的专用应用表，按用户/项目隔离，记忆变化时拒绝重用；不代表中断中的任务可恢复。

P1.1 演示：`uv run --locked python scripts/demo_p1_memory.py --provider mock --isolated`。使用真实配置联调时将 provider 改为 `live`；演示始终使用临时验收数据库。启动服务后可使用 `/devpilot/memories` 或兼容路径 `/capture`（POST，JSON：user_id、project_id、message）保存自然语言偏好；同一路径 GET 接受 user_id、project_id、可选 scope=user/project 过滤；`/{memory_id}`（PATCH/DELETE）修改/删除。用户全局偏好允许跨同用户项目，项目事实不跨项目；管理 API 不能删除任务情景。任务执行/续聊与流式方式见前述 P1.5。真实模型配置使用现有 `backend/.env`。

可选 `PROJECTS_FILE` 指向受信任的 JSON 项目列表，每项包含 project_id、workspace_root、knowledge_dir、vector_dir，可选 github_repository（`owner/repo`）；默认项目自动复用当前配置，额外项目 ID 不得重复，向量目录不能相同或互相包含。相对路径相对于配置文件目录解析。当前使用 localhost、本地访问令牌和项目角色；尚未接入外部 IAM 或生产部署。

为防止绕过业务记忆与隔离策略，原生 memory/session/trace 管理端点目前禁用；保留默认项目的原生运行接口和 SSE，执行表单仅接受 message/user_id/session_id/stream（URL 编码）。旧的 AgentOS 完整管理 UI 暂不作为业务界面。长期记忆、审批、上下文等状态以最新交接与分批验收记录为准，下文架构与 P0 记录保留其历史基线意义。

## 架构与实现

```mermaid
flowchart TD
    Client[REST / AgentOS UI] --> OS[AgentOS FastAPI Runtime]
    OS --> WF[Agno Workflow]
    WF --> P[Planner Agent]
    P --> Route[原生 Router / 受约束 TaskPlan]
    Route --> R[知识路径 Research Agent]
    Route --> Par[仓库路径 原生 Parallel]
    Par --> RR[Research Agent]
    Par --> D[Developer Agent]
    R --> Merge[检查作用域 / 合并证据]
    RR --> Merge
    D --> Merge
    Merge --> V[Reviewer Agent + 来源字段校验]
    V --> Supplement[证据缺口 / 最多一轮补检索]
    Supplement --> V
    V --> Report[结构化 Top 3 报告]
    R --> K[Agno Knowledge + LanceDB + FastEmbed]
    RR --> K
    D --> MCP[Agno MCPTools / stdio]
    MCP --> Server[独立 MCP SDK Server / 只读工作区]
    Server --> GitHub[固定 GitHub API / GET commits与issues]
    D --> Repo[未配置仓库时使用带标记 Mock 快照]
    WF --> DB[Agno SqliteDb / 会话与步骤结果]
```

- Planner 生成受约束 TaskPlan；服务端验证与执行注册路径，纯偏好请求可在受控捕获后提前返回。
- Research 通过 Agno 工具调用执行多语言本地向量与词面候选融合检索，保留来源、原文、内容 hash 与检索分数；词面 catalog 同样核验当前文件和缓存正文，不能用删除、改动或跨项目材料补命中。
- Developer 通过强制的 `collect_project_evidence` 收集真实 GitHub（或显式 Mock）及 MCP 文件摘要、搜索和读取结果；工具完成后停止该 Agent，证据直接取自工具结构化返回值。MCP 连接在退出步骤时关闭。
- Reviewer 输出结构化审核决定、问题、依据与建议；原生 Loop 最多两轮，缺口仅允许一次补检索。Pydantic 验证 schema 及最多三条，程序拒绝未知来源。引用合法性校验和模型 verdict 不等于完整事实一致性评估。
- Agent 内部最大工具调用数为 4，Developer 在一次收集调用后停止；每次 Agent 调用超时 120 秒，在线模型 HTTP 超时 45 秒、最多重试 1 次。显式禁用步骤重试并设置错误策略为 fail，关键步骤失败立即中止，错误运行持久化为 ERROR。
- Planner、Research、Reviewer 使用 Agno JSON 模式和 Pydantic 输出结构，应用端再次验证字段；Research 多次检索的片段按来源和正文去重累积，避免后一次覆盖前一次。
- 客户端会话 ID 按 user_id 生成内部 `dp-...` ID；响应返回实际 ID，续聊使用返回 ID。Agno 保存 Workflow 会话和步骤输出；新进程可重新读取。

## 已验证技术版本

Python 3.13.9、uv 0.12.15、Agno 3.1.12、MCP SDK 2.3.0、FastEmbed 0.9.1、LanceDB 0.41.0、SQLAlchemy 2.1.6、OpenAI SDK 3.42.1。精确依赖在 `uv.lock`，使用 `uv sync --locked`。

当前 MCP SDK 2.x 已将旧 `FastMCP` 重命名为 `MCPServer`，项目按安装源码/签名使用 `mcp.server.mcpserver.MCPServer`；Agno MCPTools 通过其官方集成连接。未照搬旧版导入。

## Windows PowerShell 安装与启动

从本 README 所在目录执行 `cd backend` 后运行。需要 Python 3.13 和 uv；首次索引会从 Hugging Face 下载多语言向量模型，需要网络和磁盘缓存。后续复用缓存，不调用付费 embedding API。

```powershell
python --version
uv --version
uv sync --locked
Copy-Item .env.example .env  # 仅首次执行，已有 .env 时不要覆盖
uv run --locked python scripts/smoke_test.py
uv run --locked python scripts/ingest_knowledge.py
uv run --locked python -m devpilot.main
```

默认 `.env.example` 使用 `MODEL_PROVIDER=mock`，无需 API Key 即可启动。
服务只监听本机：`http://127.0.0.1:7777`；交互 API 文档：`http://127.0.0.1:7777/docs`；健康检查：`/health`；配置：`/config`。按 Ctrl+C 停止。

本交付工作区使用在线 DeepSeek `backend/.env`；需要离线演示时，可临时使用下面的覆盖：

```powershell
$env:MODEL_PROVIDER = "mock"
uv run --locked python -m devpilot.main
# 退出离线演示后移除覆盖，才能使用 .env 的 DeepSeek 配置
Remove-Item Env:MODEL_PROVIDER
```

## 配置

在 `backend/.env` 中配置在线 DeepSeek，只需填入自己的密钥：

```dotenv
MODEL_PROVIDER=deepseek
MODEL_ID=deepseek-flash
MODEL_BASE_URL=https://api.deepseek.com
MODEL_API_KEY=
```

项目使用 Agno `DeepSeek` 适配器。P0 显式关闭 thinking，以简化工具调用兼容性和响应时间；后续可单独评估 thinking 模式。也支持 `MODEL_PROVIDER=openai` 连接 OpenAI 兼容的 Chat Completions 接口，需匹配自己的模型 ID 和地址。选择在线供应商而未填 Key 会明确报错，不会自动切回 Mock。不要将密钥放进聊天、代码或日志。

| 配置 | 用途/默认行为 |
|---|---|
| MODEL_PROVIDER | mock / deepseek / openai，默认为 mock |
| MODEL_ID、MODEL_API_KEY | 在线模式必填 |
| MODEL_BASE_URL | DeepSeek 默认使用官方地址；openai 留空使用 SDK 默认 |
| DATABASE_URL | 留空使用 data/devpilot.db；P0 仅支持 sqlite:/// 路径 |
| WORKSPACE_ROOT | MCP 文件边界，默认 data/workspace |
| KNOWLEDGE_DIR | 导入目录，默认 data/knowledge；Markdown/TXT、单文件最大 64 KiB |
| VECTOR_DIR | 专用本地向量库，默认 data/vectors |
| EMBEDDING_MODEL / DIMENSIONS | 多语言 MiniLM / 384；更换模型必须匹配维度并重新索引 |
| RETRIEVAL_MIN_SCORE | 稠密余弦分数及词面相关性分数各自的最低阈值，默认 0.25；随后融合排序取前5。词面分数使用覆盖率与稀有词信号饱和度，不是余弦或正确概率；质量仍按冻结评估测量 |
| GITHUB_REPOSITORY | 默认项目允许查询的 owner/repo；空值使用显式 Mock |
| GITHUB_TOKEN | 可选，仅 MCP 服务端使用，不注入 Agent 上下文 |
| CONTEXT_TOKEN_BUDGET | 每次模型请求的输入估算预算，默认 12000 |
| APP_ENV / LOG_LEVEL | 模板预留；P0 使用框架默认日志设置 |

路径相对于项目根目录解析。导入脚本重建默认项目专用 `project_docs` 表，移除已删除文档与旧片段；运行期间不要并行重建索引。Knowledge 先过滤 Markdown/TXT，再最多索引 200 份符合路径/大小限制的文档；MCP 文件列表另有 200 项上限。知识记录包含项目、更新时间与内容 hash；报告的 `evidence` 使用 `knowledge:<project>:<path>:<hash前12位>`，`documents.source` 与 `evidence_catalog` 保留展示文件名和版本。升级后需重新索引，历史报告保留旧引用。五份示例文档是公开共享的项目资料，尚无私有用户知识上传功能。

## 本地身份与项目角色

身份管理仅通过本机 CLI。`--db` 必须指向服务使用的 SQLite 文件（省略时为 `data/devpilot.db`，不会自动读取自定义 DATABASE_URL）。新令牌只输出一次，数据库保存摘要；撤销使用 stderr 显示的 credential_id。

```powershell
uv run --locked python -m devpilot.cli create-user demo-user
uv run --locked python -m devpilot.cli set-roles demo-user default developer
$demoToken = (uv run --locked python -m devpilot.cli issue-token demo-user --ttl-seconds 86400).Trim()
$demoHeaders = @{ Authorization = "Bearer $demoToken" }
# 另一个审批主体需自行配置，不允许申请人自批
uv run --locked python -m devpilot.cli create-user reviewer
uv run --locked python -m devpilot.cli set-roles reviewer default approver
# 撤销角色：set-roles demo-user default（省略角色）；撤销令牌：revoke-token <credential_id>
# 禁用账号：set-active demo-user false
```

viewer 仅可读自己的任务/记忆；developer 可发起分析、管理自身记忆、提出动作及撤销自己的未执行审批；approver 可读本项目必要动作预览和作出审批，不因此获得他人的报告/记忆。HTTP 入口和每次工作流工具操作均重检当前资格。直接 Python/stdio CLI 属于受信任本机操作者接口，不是提供匿名访问的远程服务；它们不赋予模型 GitHub 写权限。

## 动作与审批（P2.2）

已完成且与项目配置仓库匹配的 `repo_analysis` 可作为源报告。`POST /devpilot/actions` 接受 `source_task_id` 和 `Idempotency-Key`，服务端生成第一项有证据问题的 Issue 草案；同键同内容复用，同键异内容返回 409。仓库、标题、正文、证据、风险、operation 标记、hash、版本和截止时间在批准前固化。

- `GET /devpilot/actions/{action_id}`、`GET /devpilot/approvals/{approval_id}`：读取必要预览。
- `GET /devpilot/approvals?project_id=default&limit=20&offset=0`：按权限列出审批。
- `POST /devpilot/approvals/{approval_id}/decision`：`{"decision":"approve","expected_version":1}`，也支持 reject；另一位当前有权限的审批人决定。
- `POST /devpilot/approvals/{approval_id}/revoke`：`{"expected_version":2}`，版本以最近预览为准。

预览中的 `action_version` 是不可变内容版本，`version` 是审批 guard 的并发版本。相同决定的重试可幂等返回；相反决定或陈旧的首次决定返回 409。批准只使 guard ready，task_completed 仍 false；拒绝/过期/撤销为 failed/false，native_status 仍反映真实原生状态。初始化中返回同一动作的未完成预览；初始化失败不会自动重新启动。期限在决定/修复时检查；自动扫描、原生继续与副作用执行属于后续 P2.3/P2.4。

```powershell
uv run --locked python scripts/accept_p2122.py --output ../artifacts/p2122-offline-resumed.json
uv run --locked python scripts/check_p2122_migration.py
```

进程验收使用明确标记的持久化合成分析报告、真实 Agno/SQLite 和 os._exit 故障窗口，无付费模型调用或 GitHub 写入。HTTP 与权限负例由 pytest 覆盖；已有 P1 总验收脚本已显式加入隔离测试身份。

## 三个可复制演示

P2 整体复现：从 backend 执行 `uv run --locked python scripts/accept_p2.py --mode offline --output ../artifacts/p2-offline.json`，运行独立 API/worker/MCP 和可计数 localhost GitHub fixture。真实测试仓库必须先 `--prepare-only`，操作人核对完整预览后，使用同一 action/hash 批准。CLI 不自动批准任意新动作；重启续跑始终复用原 operation。完整命令及证据边界见 [P2 整体验收](backend/docs/P2_ACCEPTANCE.md)。

### P2.3/P2.4 补充：执行与恢复

批准后，由服务 worker 消费不可重放的许可，原生 run 按已有 run/session/attempt 继续，POST 只有一次。配置 `backend/.env` 的独立 `GITHUB_WRITE_TOKEN` 后，才可向项目配置仓库派发；分析工具继续仅接收只读 `GITHUB_TOKEN`。本轮仅在合成 localhost GitHub 夹具验收，不要将只读演示仓库作为写入目标。

- `POST /devpilot/tasks/{task_id}/resume`：申请人触发安全检查和恢复，不接受外部 run/session 参数。
- `POST /devpilot/tasks/{task_id}/cancel`：返回 cancelled、cancel_requested、action_in_flight 或 already_completed；迟到取消不撤销已经创建的 Issue。
- `POST /devpilot/tasks/{task_id}/reconcile`：申请人或本项目审批人只读核对，JSON 为 `{}` 或 `{"issue_number":123}`；未唯一匹配则保留 unknown，不再次 POST。

```powershell
# 已配置写入目标和独立写令牌时执行；默认不会自动启动后台 worker
uv run --locked python -m devpilot.governance.worker --once
# 持续扫描（Ctrl+C 停止）；处理到期、终态和恢复
uv run --locked python -m devpilot.governance.worker --interval 10
# 隔离夹具验证：无真实 GitHub 写入
uv run --locked pytest -q tests/test_mcp_writer.py tests/test_recovery.py tests/test_recovery_process.py tests/test_recovery_api.py tests/test_operation_retry.py
```

未知状态自动核对一次后等待人工处理；默认核对最新一页最多 100 个 Issue，人工可指定编号。当前发布恢复使用本地 SQLite 和 60 秒 claim 租约；不是分布式调度器。完整 SSE 重连与跨接口状态整理属于 P2.5，真实仓库验收属于 P2.6。

> 上一段末尾保留 P2.3/P2.4 阶段时的后续事项快照。P2.5 已交付持久事件重连与跨接口状态整理；当前下一阶段为 P2.6。

**1. 研发分析：** 启动服务后在另一个 PowerShell 窗口运行：

```powershell
$body = @{
  message = "帮我分析仓库中最近的提交和未解决 Issue，结合项目技术文档，整理当前最值得优先处理的三个问题，并给出依据。"
  session_id = "demo-analysis"
  stream = "false"
}
$result = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:7777/workflows/devpilot-analysis/runs" -Headers $demoHeaders -Body $body
$result.content | ConvertTo-Json -Depth 12
```

原生 AgentOS API 使用表单字段 `message`，不是 JSON `input`。设置 `stream=true` 可查看 SSE 步骤事件；函数步骤内的 Agent 以完整结果返回，未实现逐 token 转发。AgentOS UI 可连接本机 Runtime；本项目没有定制前端。

输出结构：

```json
{
  "issues": [{"title":"调试日志泄漏 token","evidence":["mock:issue:102","knowledge:default:security.md:abcdef123456"],"recommendation":"移除敏感字段并测试日志脱敏"}],
  "mode":"mock",
  "repository_mode":"mock",
  "trace":["Planner","Research","Developer","Reviewer"],
  "tools":["search_project_knowledge","get_repository_snapshot","get_project_summary","search_project_files","read_project_file","collect_project_evidence"],
  "documents":[{"source":"security.md","evidence_id":"knowledge:default:security.md:abcdef123456","content":"原始文档片段","score":0.4}],
  "commits":[],
  "limitations":["离线 Mock 模型和 GitHub 快照"]
}
```

此处只展示一项以说明字段，hash 为示意；默认样例实际输出三项。在线模型内容可能变化，测试关注结构、来源和关键行为。Mock 排序来自 repo.json 中 severity；Mock 模型采用确定性模板，不具备真实规划推理能力。

**2. 会话持久化与隔离：**

```powershell
uv run --locked python scripts/demo.py session --output ../artifacts/session-demo.json
```

执行完整分析后创建新的 SQLite 适配器读取持久化结果，并断言另一 user_id 无法读取。此演示证明会话结果持久化；用户长期偏好和跨会话偏好召回见前述 P1.1 演示。

**3. MCP 搜索、读取和错误处理：**

```powershell
uv run --locked python scripts/demo.py mcp --output ../artifacts/mcp-demo.json
```

实际启动独立进程，发现六个工具，搜索 `retry`、读取 README.md，并展示越界读取被拒绝。独立 Server 命令：

```powershell
uv run --locked devpilot-mcp --workspace ./data/workspace
# 可选：只允许读取指定仓库；凭据使用该进程的 GITHUB_TOKEN 环境变量
uv run --locked devpilot-mcp --workspace ./data/workspace --repository agno-agi/agno
```

这是 stdio MCP Server，会等待 MCP Client 协议消息，不能当普通交互 shell 使用。Client 的完整连接参数见 `backend/src/devpilot/mcp_client.py`：使用当前 Python 可执行文件及独立 args 列表，兼容路径中的空格。也可配置外部 MCP Client 使用 `backend/.venv/Scripts/python.exe -m devpilot.mcp_server --workspace <绝对工作区路径>`。

## 验证

```powershell
uv sync --locked
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python scripts/smoke_test.py
# 服务运行时：使用前面配置的本地令牌；完成后 Remove-Item Env:DEVPILOT_ACCESS_TOKEN
$env:DEVPILOT_ACCESS_TOKEN = $demoToken
# 真实 HTTP 业务断言，写入 artifacts/http-demo.json
uv run --locked python scripts/http_smoke.py
# 验证指定端口，并要求确实使用 DeepSeek（会调用付费在线 API）
uv run --locked python scripts/http_smoke.py --base-url http://127.0.0.1:7777 --expected-mode deepseek --output ../artifacts/deepseek-http-demo.json
# 校验以上在线结果、SSE 结果及从 SQLite 新连接读取的两次运行
uv run --locked python scripts/check_live_evidence.py
```

测试无需真实模型密钥；本地集成测试使用真实多语言 embedding 模型，首次运行会下载。单元测试及 MCP 测试覆盖配置、越界/敏感扩展名/大小限制、检索来源/无关查询/重建索引、报告来源校验、工作流执行、相同客户端会话的用户隔离、流式分发和 API 业务结果。详细实际运行记录见 `backend/docs/P0_ACCEPTANCE.md`。

需要复现独立依赖环境时，可显式指定已安装的 Python 3.13 解释器。以下命令在已有开发环境的基础上创建另一个虚拟环境，复用 embedding 缓存；它不等于全新操作系统部署。保存/恢复环境变量，避免后续命令误用验收环境：

```powershell
$p1PreviousEnv = $env:UV_PROJECT_ENVIRONMENT
try {
  $env:UV_PROJECT_ENVIRONMENT = Join-Path (Get-Location) "../artifacts/layout-clean-venv"
  uv sync --locked --python .venv/Scripts/python.exe
  uv run --locked --python .venv/Scripts/python.exe pytest -q
  uv run --locked --python .venv/Scripts/python.exe ruff check .
  uv run --locked --python .venv/Scripts/python.exe ruff format --check .
  uv run --locked --python .venv/Scripts/python.exe python scripts/accept_p1.py --mode offline --output ../artifacts/p1-offline-clean.json
} finally {
  $env:UV_PROJECT_ENVIRONMENT = $p1PreviousEnv
}
```

若没有现有 `.venv`，将 `--python` 后的路径替换为自己已安装的 Python 3.13 可执行文件。P1 的实际复现版本、失败记录、场景清单和未交付边界见最新 [P1 验收记录](backend/docs/P1_ACCEPTANCE.md)。

## 项目结构

```text
DevPilot/
├── backend/
│   ├── src/devpilot/     Python 包（保留现有模块边界与 import）
│   ├── tests/            后端回归及原生契约测试
│   ├── scripts/          索引、演示、进程故障与验收脚本
│   ├── data/             示例知识/工作区及本地 DB、向量库
│   ├── docs/             后端目标、设计、实施、验收与交接
│   ├── pyproject.toml
│   ├── uv.lock
│   ├── .env.example
│   └── README.md
├── frontend/             独立前端目录，尚未初始化 Next.js
│   ├── src/              app/components/features/services 等现有目录
│   ├── public/
│   ├── tests/
│   └── docs/
├── deploy/               nginx/ 与 docker/ 预留，尚无部署实现
├── docs/                 前后端契约、联调与进度同步
├── artifacts/            本地验收产物/备份，Git 忽略
├── .gitignore
├── INTERVIEW_NOTES.md
└── README.md
```

保留 `backend/src/devpilot`，不机械改成 `backend/app`：`api.py` 为业务 API，`agents.py` 为 Agent 定义，`workflow.py`/`planning.py` 承担协作编排，`memory/`、`context/`、`knowledge.py`、`mcp_client.py`/`mcp_server.py`、`governance/`、`auth/` 各自保留职责。Next.js 的 package.json/pnpm-lock.yaml 和根目录 docker-compose.yml 在对应阶段有真实实现时再加入。

## 安全边界与已知限制

- 默认只监听 localhost，业务请求使用本地 Bearer 认证及项目角色；user_id 不再是身份来源。原生管理/继续接口保持关闭。外部 IAM、TLS、反向代理和生产部署仍未验收。
- 文件工具拒绝绝对路径、`..`、隐藏目录/文件、工作区外解析路径、非允许扩展名及超大文件；不提供 shell 或写工具。配置工作区应只包含可以交给模型的材料；扩展名限制不等于敏感内容识别。
- 路径校验防止正常使用中的链接逃逸；不承诺防御本机其他进程恶意并发替换文件产生的竞态。
- 仅有公开共享示例知识库，没有用户私有上传入口；会话按 user_id 隔离。
- 当前来源校验只保证引用存在于本次证据集合；已验证示例场景的真实模型联调，仍不代表完整语义事实评估或生产质量验收。Research 若没有调用必需检索工具，会明确失败。
- Agno 3.1.12 生成 OpenAPI 时有重复 `get_config` operation ID 警告，已记录为上游问题；当前执行接口不受影响。
- P1.6 已完成当前范围的整体验收；P2.1/P2.2 增加本地身份/角色和持久审批。真实授权写入、worker 中断恢复、外部 IAM、Docker、系统性质量评估和定制前端属于后续阶段。业务追踪不是生产日志平台，也未启用进程全局原始消息 span 收集。

## 开源复用与 API 依据

Agno/AgentOS 提供 Agent 执行、工具调度、Workflow、Knowledge、SQLite 会话和 REST Runtime；MCP 协议实现复用官方 SDK；本地向量存储和 embedding 分别复用 LanceDB 和 FastEmbed。项目二次开发包括研发分析角色/证据流、只读文件边界、来源字段校验、会话命名空间、演示数据、测试和复现文档，没有自行实现通用 Agent Runtime、MCP 协议或 RAG 框架。

- [Agno / Apache-2.0](https://github.com/agno-agi/agno)、[AgentOS Runtime](https://docs.agno.com/agent-os/overview)、[AgentOS MCP](https://docs.agno.com/agent-os/mcp/mcp)
- [Agno Workflow](https://docs.agno.com/workflows/workflow-patterns/step-based-workflow)、[LanceDB 集成](https://docs.agno.com/knowledge/vector-stores/lancedb/overview)
- [官方 MCP Python SDK / MIT](https://github.com/modelcontextprotocol/python-sdk)
- [FastEmbed / Apache-2.0](https://github.com/qdrant/fastembed)、[LanceDB](https://github.com/lancedb/lancedb)、[SQLAlchemy / MIT](https://github.com/sqlalchemy/sqlalchemy)
- [DeepSeek 官方模型名与接口配置](https://api-docs.deepseek.com/quick_start/agent_integrations/)

许可证以对应锁定版本随包的 LICENSE/NOTICE 为准；本地向量模型也有其独立模型许可。本项目未替用户指定自有代码的发布许可证。


## 后端资源进度（2026-11-06）

P4.3 Memory后端子批次已交付，搜索分页、持久CRUD和写前授权复核通过81项相关回归及静态检查。后端下一资源为Knowledge，前端由独立对话接续。字段及证据见 [Memory契约](docs/P43_MEMORY_API_CONTRACT.md) 和 [执行记录](backend/docs/P43_MEMORY_EXECUTION.md)。P4.3整体及P3质量状态按各自阶段证据管理。
