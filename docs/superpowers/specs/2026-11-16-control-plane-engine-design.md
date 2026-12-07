# DevPilot Java 控制面与 Python 执行面设计

日期：2026-11-16（Asia/Shanghai）。状态：用户已授权执行M0，技术预检见 `docs/architecture/execution/M0_ACCEPTANCE.md`；M1及产品代码改造尚未开始。

## 1. 目标与决策来源

用户已确定：采用 Spring Boot 业务控制面、FastAPI + Agno 智能体执行面、RabbitMQ；旧架构推送 GitHub 保存，新分支直接建设新架构。本设计依据当前源码与验收记录独立规划，不照搬外部草案。

目标是保持已有业务能力和安全边界，建立独立部署、可靠异步执行和可替换执行节点的基础。生产就绪是一组待验收结果，不是新目录结构或组件数量的属性。

- 旧版提交：`53ce8a841c6187434c627ef75acfd55c0d3b1d55`，位于 `origin/main`。
- 旧版标签：`legacy/python-architecture-20261116`。
- 新版分支：`feat/java-control-plane-python-engine`，在同一工作目录开发，不另建长期双轨产品。
- 保存前的 95 项工作区改动已纳入旧版提交；基线说明见 `docs/LEGACY_BASELINE_20261116.md`。
- 当前读取的关键实现：`main.py`、`workflow.py`、`auth/*`、`governance/*`、`observability.py`、`context/*`、`memory/*`、`knowledge*.py`、`mcp_management.py`、`frontend/src/lib/server/*`，路径均相对 `backend/src/devpilot/`（前端除外）。

## 2. 当前状态与必须保留的资产

现有 Python 不是一个没有边界的单进程脚本。API、恢复 worker、stdio MCP/writer 已有进程边界；主要耦合在共享 SQLite、业务授权、原生运行映射与同一 Python 代码体系。

| 资产 | 当前实现与后续要求 |
|---|---|
| 分析执行 | Planner、Research/Developer 并行取证、合并、Reviewer、有界补证、EvidenceVerifier；优先抽取复用，不重写提示词与检索策略 |
| 记忆与上下文 | 用户偏好、项目事实、任务情景、快照指纹、请求边界 BudgetGuard；需要独立存储接口，不是删除 SQLite import 即完成 |
| 工具 | stdio MCP、路径/schema/仓库/凭据白名单；保持服务端约束，不开放模型自选地址或 Shell |
| 治理 | 固定动作快照、独立审批身份、一次性许可、操作账本、unknown 核对、撤权与取消检查；以行为迁移 Java，不搬 Agno 审批表格式 |
| 产品 | 工作台、任务/会话、审批、Memory、Knowledge、MCP、Dashboard、Observability、设置；保留现有前端，替换 BFF 上游与 DTO |
| 前端状态 | `web-session-store.ts` 也使用 SQLite；移除后端 SQLite 仍不能称整套产品完成迁移 |
| 知识索引 | LanceDB + FastEmbed + 受 hash 约束的词面融合；当前 reindex drop/create 整表并依赖本机 FileLock，需要独立解决扩容与发布 |
| 评估与历史 | 冻结集、评分器、人工 revision、P2 故障矩阵、P4 浏览器场景；保留证据，适配运行入口 |

P2 历史通过不自动转移到新版。36 × 3 = 108 次合成运行，24 × 3 = 72 次适用检索运行；54/72 → 66/72 仅为历史首次检索 Hit@5。P3 冻结语义验收仍未通过；真实治理夹具写入与云端模型只读联调分别验证。

## 3. 方案比较与选择

| 方案 | 得失 | 本次处理 |
|---|---|---|
| Java 只代理旧 Python 业务 API | 交付快，但审批、业务状态仍在 Python，不满足目标 | 不采用为最终架构 |
| 两个核心服务；Java 模块化业务应用，Python 保留执行算法 | 边界明确，可逐条业务闭环验证，基础设施可控 | 采用；符合用户直接建设新架构的选择 |
| 身份、调度、审批、资源、通知分别独立微服务 | 增加部署与一致性负担，当前规模缺少收益证据 | 本轮不采用 |

工程阶段内允许旧源码暂时并存作为抽取参考；最终运行路径不依赖旧业务 API，不维持两套可写业务真相。

## 4. 范围与非目标

本轮架构建设覆盖现有核心产品能力、最小租户隔离、前端改接、任务可靠执行、审批写入、资源管理、备份恢复及验收工具。

新能力 Webhook 在手动触发链路稳定后加入。首版最小租户模型为 tenant → project → membership，默认初始化一个 tenant，所有鉴权/唯一约束预留并使用 tenant_id；用户偏好改为 tenant + user 范围。不是完整 SaaS 计费、组织管理或企业 SSO。

本轮不加入 Spring Cloud Gateway、服务注册中心、Kubernetes、XA/Seata、通用工作流平台、另一套 Agent 编排框架；不承诺任意 Agent 步骤断点续跑、GitHub exactly-once、自动语义质量达标。首个部署验收为单机多容器；跨机器共享索引和高可用另设门禁。

## 5. 目标结构与技术选择

```text
DevPilot/
  devpilot-control-plane/      # 单个 Spring Boot 应用，按业务模块组织
  devpilot-agent-engine/       # FastAPI 内部 API + 消息消费者/执行 worker
  frontend/                   # 复用现有 Next.js 产品
  contracts/v1/               # JSON Schema、脱敏示例、跨语言契约测试样本
  deploy/                     # 新 Compose、镜像、运维与恢复工具
  tests/acceptance/            # 跨服务故障、隔离与浏览器验收
  docs/architecture/          # 当前架构、ADR、状态机和接口契约
  docs/superpowers/           # 设计与分批计划
```

旧 `backend/` 在引擎抽取与评估入口迁移完成后退出运行配置；旧验收文档保留历史标识，旧实现通过 Git 标签查阅。当前不移动或删除旧目录。

| 技术 | 规划选择与理由 |
|---|---|
| Java | Java 21；本机已实测 21.0.11，Maven 3.9.16 |
| Spring Boot | 建议 4.1.x，官网当前稳定页为 4.1.2；新项目不受旧 Java 依赖约束。M0 核验 Security/AMQP/Session/Flyway 兼容后锁定补丁；若兼容失败，形成 ADR 后选受支持稳定系列 |
| Java 数据访问 | 2026-11-17更新：MyBatis-Plus3.5.18 Boot4 starter及自定义Mapper/XML，具名数据库投影；共用Spring事务和Hikari数据源，Flyway版本化迁移。复合主键、锁与状态竞争保留显式SQL。两阶段替换过程见[迁移计划](../plans/2026-11-17-mybatis-plus-migration.md)，本行替代最初Spring JDBC业务访问选型 |
| Python | 首批保留 Python 3.13、Agno 3.1.12；以现有 uv.lock 为基线，仅增量加入 MySQL/MQ/Redis 驱动和明确直接依赖，不主动升级已锁定框架；先改变存储与依赖注入 |
| MySQL | 8.4 LTS；一个实例两个数据库 `devpilot_control` / `devpilot_engine`，独立账号和迁移，不跨库共享写表 |
| Redis | 会话、限流、缓存、配额预留；M0 锁定受支持稳定版本/镜像摘要。不能作为唯一业务状态或事件存储 |
| RabbitMQ | 建议 4.4.x；M0 锁定补丁/摘要，命令与事件分别建持久队列。首个单节点不宣称 broker HA |
| 前端/检索 | 先保留现有 Next.js/React 锁文件、LanceDB/FastEmbed 和 embedding 模型，减少无关变量 |

本机 Docker 命令当前不可用。M0 必须确定可运行 Docker 的隔离集成环境；可用专用测试宿主机，不直接替换现有公网部署。

## 6. 服务、数据与权限归属

Java 对外提供 `/api/v1`；Python 仅提供认证的 `/internal/v1`，不向公网开放 AgentOS 原生管理接口。BFF 只承担同源、安全 Cookie 转发、协议适配，不再维护独立身份事实。

```mermaid
flowchart LR
    Browser[现有 Next.js 产品/BFF] --> Java[Java 控制面]
    Java --> ControlDB[(MySQL 控制库)]
    Java --> Redis[(Redis 会话/配额/缓存)]
    Java -->|Outbox 命令| MQ[RabbitMQ]
    MQ --> Engine[Python Agent 引擎]
    Engine --> EngineDB[(MySQL 引擎库)]
    Engine --> Files[(受控文件/版本化 LanceDB)]
    Engine -->|持久结果/事件| MQ
    MQ --> Java
    Engine -->|内部授权检查| Java
    Java -->|已批准动作唯一写入者| GitHub[GitHub]
    Engine -->|受限只读 MCP| GitHub
```

| 能力 | Java 控制面 | Python 执行面 |
|---|---|---|
| 身份与项目 | 用户、凭据摘要、租户/成员/角色、授权版本、仓库与工具配置 | 验证服务身份与执行授权；不得相信外部传入 user/project |
| 任务 | 受理、幂等、并发准入、attempt 调度、取消、业务状态、查询 | 持久接管指定 execution，执行租约、模型/工具编排、事件 |
| 报告 | 保存已验证接收的不可变报告、来源摘要与可见性 | 生成报告、原始证据、运行追踪、受控 artifact |
| 治理 | 动作快照、审批、许可消费、GitHub writer、核对与审计 | 只生成分析；无 GitHub 写凭据、无第二套审批真相 |
| 记忆与上下文 | 管理 API 鉴权、资源归属、可审计管理操作 | tenant + user/project 隔离的记忆、情景、快照与 provider guard |
| Knowledge/MCP | 文档元数据、资源权限、索引任务、受信任 MCP 配置 | 文本/embedding/索引计算、受限查询、真实只读 stdio 调用 |
| 观测 | 用户可见事件、任务聚合、SSE、业务审计 | 原生 usage/阶段指标、模型调用与执行追踪 |

控制库表族：`tenant/user/credential/project/membership/auth_version`、`analysis_task/task_attempt/report/session_turn`、`action_proposal/approval_decision/operation_ledger/operation_result`、`audit_event/task_event`、`outbox_event/inbox_message/webhook_delivery`、`document/index_job/index_version/mcp_config`。首版登录延续本地访问令牌语义，由 Java 签发/校验并只保存摘要；不顺手增加未定义的密码系统。

引擎库表族：Agno 原生 session/run/memory 表、`execution_job/execution_lease`、`engine_inbox/engine_outbox/engine_event`、`context_snapshot/model_call_usage/quota_reservation`、资源请求去重记录。Agno `MySQLDb` 已在本机 3.1.12 安装包确认可导入且具有 session/run/memory 表配置；未连接真实 MySQL，须 M0 实测。

Memory 的内容与版本以引擎库为准，Java 不另存一份可变记忆正文。Java 在每次资源请求及流式读取时校验权限；引擎在模型/工具调用前通过受认证的控制面授权检查确认当前执行、取消与授权版本，控制面不可用时不开始新的调用。已经发出的 provider 请求无法撤回。

新 Web 会话由 Java Spring Security + Spring Session Redis 管理，BFF 转发同源 Cookie 并保留 Origin/CSRF 防护；删去 Next.js SQLite 会话/限流事实。Redis 不可用时新认证/新模型准入失败关闭，已发请求的结果仍需持久化。

## 7. 业务状态机与完成语义

三类对象独立，不把分析结束等同于批准，更不等同于 GitHub 已写入。

| 对象 | 主要状态 |
|---|---|
| 分析任务 lifecycle | `QUEUED → DISPATCHED → RUNNING → SUCCEEDED / FAILED / CANCELLED`；运行中取消先 `CANCEL_REQUESTED` |
| 分析 outcome | `completed / insufficient_evidence / needs_clarification / execution_error`；`SUCCEEDED` 仅表示一次执行正常结束，只有 completed 才 task_completed=true |
| 执行 attempt | `CREATED / ACCEPTED / RUNNING / SUCCEEDED / FAILED / LOST / CANCELLED`，绑定不可复用 execution_id、attempt_no 与 generation |
| 写入提案 | `PENDING_APPROVAL / APPROVED / REJECTED / REVOKED / EXPIRED / CANCELLED`，批准绑定确切快照/hash/version |
| 外部 operation | `PREPARED → DISPATCHING → SUCCEEDED / UNKNOWN / FAILED`；UNKNOWN 可核对成功或保持待核对，不自动回 PREPARED |

用户主动从有资格的报告提出写入草案；不自动把每个报告送审。Java 拒绝不足证据报告的写入提案（延续当前源报告资格检查），批准后仍非完成。

新 attempt 的创建属于 Java；同一 attempt 的引擎 worker 接管属于 Python。首版对模型执行中失联的任务标记 LOST，不承诺从任意步骤恢复；显式重跑产生新 attempt。旧 worker 结果必须经过 generation/lease 校验，不能覆盖新 attempt 或向长期记忆提交过期结果；已发生的模型费用如实保留。

`generation` 是 Java 分配的任务执行授权代次，`lease_epoch` 是引擎库分配的worker占有代次，二者不能互相替代。未开始的 ACCEPTED/QUEUED job 可在租约到期后换worker继续同一execution；已进入 RUNNING 的job若租约失效，则条件更新为LOST并报告，不能由新worker自动重新执行模型。CAS竞争确定 finish 与 LOST 谁先成功，失败方只保留诊断/usage。取消也按条件更新决定先后：取消先于最终提交则不再发布业务成功，已经完成的任务不被迟到取消改写。

## 8. 消息协议与可靠执行

协议文件在 M1 生成，本节固定必须具有的语义；字段全用 snake_case，时间为 UTC RFC3339，ID 为字符串，不将 Java long 当成浏览器安全整数。

统一 envelope：`schema_version, message_id, message_type, occurred_at, trace_id, tenant_id, project_id, task_id, execution_id, attempt_no, generation, payload`。事件另有单 execution 内递增 `sequence`，并记录 `lease_epoch`（接管前事件为0）；字段约束、大小及未知版本拒绝样例纳入 JSON Schema。

`analysis.requested.v1` 的 payload 包括 `requested_by, session_id, goal, repository_ref, project_config_version, knowledge_version, deadline_at, context_budget, output_budget`。消息不携带真实密钥、任意 URL、绝对工作目录或模型自授权限。执行授权使用绑定 execution/作用域/期限的 opaque grant 引用，需在线复核，不能单凭长期有效签名授权。

事件族：`execution.accepted/started/heartbeat/stage_changed/context_prepared/tool_completed/usage_reported/report_ready/finished/failed/cancelled`。`report_ready` 包含 `artifact_id, sha256, size_bytes, content_type`，Java 只从已配置引擎内部 artifact API 获取并校验大小/hash/归属，再保存报告；不请求消息内任意地址。完整 schema 的正式 type 值与样例由 M1 冻结。

可靠链路：

1. Java 在同一事务中写任务/attempt/Outbox；发布器使用 publisher confirms 和不可路由检测，失败保留待发送记录。
2. Python 收到命令后先在引擎库写 inbox 与 execution_job，唯一约束去重；持久接管成功才 ACK。相同 execution_id 即使使用新 message_id 也不新增job，不同payload/hash或作用域则拒绝并审计。ACK 不表示模型执行完成。
3. 引擎本地 worker 使用数据库执行租约领取 execution_job；租约代次贯穿结果和记忆提交。Java 管业务 attempt，不再同时抢占引擎 worker 的同一租约。
4. 引擎应用层执行状态/最终结果与 engine_outbox 在同一引擎事务提交。Agno 原生 session/run 使用SDK自己的事务，先持久并读回核验，再提交应用终态；不能声称两个SDK调用天然属于同一事务。原生run已保存而应用终态未提交的窗口要核对/记录，不能盲重跑模型。Java 消费后在同一控制库事务内去重、校验 attempt/generation、写事件/业务状态，再 ACK。
5. 消息至少一次处理：重复 message_id 不重复应用；终态不被迟到 started 覆盖。sequence 缺口可由内部事件查询按 execution 补取；超时缺口报警并标记覆盖不全，不制造缺失事件。
6. 未被接管的 Outbox 可重投同一 execution；已 ACCEPTED/RUNNING 的任务不能因 RPC/MQ 超时自动创建新的 attempt。

命令示例（示意ID，无真实凭据；正式schema在M1冻结）：

```json
{
  "schema_version": "1.0",
  "message_id": "msg-demo-001",
  "message_type": "analysis.requested.v1",
  "occurred_at": "2026-11-16T02:00:00Z",
  "trace_id": "trace-demo-001",
  "tenant_id": "tenant-demo",
  "project_id": "project-demo",
  "task_id": "task-demo-001",
  "execution_id": "execution-demo-001",
  "attempt_no": 1,
  "generation": 1,
  "payload": {
    "requested_by": "user-demo",
    "session_id": "session-demo",
    "goal": "结合项目规范分析近期 Issue 的风险",
    "repository_ref": "repo-config-demo",
    "project_config_version": 1,
    "knowledge_version": "index-demo-001",
    "execution_grant_ref": "grant-reference-demo",
    "deadline_at": "2026-11-16T02:10:00Z",
    "context_budget": 12000,
    "output_budget": 2048
  }
}
```

正常结束但证据不足的事件示例：

```json
{
  "schema_version": "1.0",
  "message_id": "msg-demo-002",
  "message_type": "execution.finished.v1",
  "occurred_at": "2026-11-16T02:02:00Z",
  "trace_id": "trace-demo-001",
  "tenant_id": "tenant-demo",
  "project_id": "project-demo",
  "task_id": "task-demo-001",
  "execution_id": "execution-demo-001",
  "attempt_no": 1,
  "generation": 1,
  "lease_epoch": 1,
  "sequence": 8,
  "payload": {
    "outcome": "insufficient_evidence",
    "task_completed": false,
    "report_ref": {
      "artifact_id": "artifact-demo-001",
      "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
      "size_bytes": 1024,
      "content_type": "application/json"
    }
  }
}
```

示例hash为占位值，不能作为完整性验证的成功样例。推送SSE的event_id由Java持久事件产生，与MQ message_id分别管理。无须另建一套Redis Pub/Sub必需协议；若后续加入通知，仅传task_id/最新持久序号，正文仍从授权存储补取。

暂定 `devpilot.commands` / `devpilot.events` topic exchange；按 analysis、index、cancel 等 routing key 隔离消费能力，并配置有限延迟重试与死信队列。可靠控制事件单独限流，日志/大段文本不得挤占终态交付。

## 9. SSE 与可观测性

Java `GET /api/v1/tasks/{task_id}/stream` 先授权，再读取持久 `task_event`。控制面按 task 分配单调递增 task_sequence，以 opaque event_id 支持 Last-Event-ID；校验游标所属任务与可见范围。连接期间持续检查权限，跨实例重连不依赖某个进程内 emitter。

首版不依赖 Redis Pub/Sub 传输关键事件；可用短间隔数据库增量读取唤醒 SSE，后续 Pub/Sub 只用于降低通知延迟。报告增量可分段合并后持久化，最终报告可重取；不逐 Token 写数据库。展示角色阶段、工具事件、引用与可展示输出，不承诺导出模型内部推理。

provider usage、角色阶段次数与 HTTP 请求数分别计量；并行耗时不相加当总耗时。缺失 usage 显示未采集，不填零。审计分别记录用户、审批人、调度器和 writer。先建立关联 ID、结构化脱敏日志和关键计数，不先建设通用日志平台。

## 10. 安全写入与故障恢复

Java 是唯一 GitHub 写入者，仅允许服务端配置的官方主机/仓库/动作。原 Python writer 不再在新版部署启用。

- 提案保留源 task/execution/report hash、规范化标题/正文、仓库、operation 标记和内容 hash；最终 POST 使用同一不可变内容。hash 规则由 Java 单一权威生成并提供跨语言中文/换行测试样例。
- 批准人与申请人不同；审批使用 expected_version，并在派发事务中锁定/复核授权版本、审批有效期、取消、快照 hash 与操作状态。撤权路径修改同一授权版本，以定义并发先后关系。
- 在同一个 MySQL 事务中消费一次性许可，并将 PREPARED 改为 DISPATCHING；仅成功的执行者允许发出一次 POST。Redis 锁与 MQ ACK 不替代该事务。
- HTTP 客户端、中间件、重试器和代理均不得自动重试创建 Issue POST。明确请求未派发的失败可恢复推进；消费后即使可能尚未真正发网络，也不自动重发。
- 响应丢失、超时或本地落库前崩溃进入 UNKNOWN/待核对。只读 GET 以 operation 标记、仓库、标题和全文唯一匹配验证成功；查不到不证明不存在；保留受限搜索与人工核对入口。
- 派发前取消阻止写入；派发后取消只记录 late_cancel/in_flight，不能承诺撤回远端对象。错误的“重复创建后关闭”不是本设计的补偿方式。
- 备份恢复后默认锁住全部外部写入口；恢复的待执行/未知 operation 先核对，不自动重放历史已批准动作。账本回退可能遗失远端已发生事实，恢复门禁必须独立验收。

## 11. 记忆、知识、MCP 与存储拓扑

引擎可替换不等于所有存储消失。MySQL 保存原生会话/记忆/快照/执行状态；文件与 LanceDB 为受控数据卷，模型缓存可重建。

首个验收使用一个 Docker 宿主机上的共享文件卷，分析节点可水平增加为同机多个 worker；索引任务只由具备 indexer 能力的节点执行。新索引写入独立 generation 目录，完成后由 Java 以 index_job/版本条件更新发布；分析固定读取一个已发布不可变版本。过期 indexer 不得发布，清理等待无引用/保留期。

不允许多个 worker 对当前同一 LanceDB 表并发 drop/create。删除/更新文档先更新有效内容版本和失效标记；工具读取与返回前重检，旧版本或已删除片段不再用于新调用，必要时拒绝任务并要求重建索引，不能为“可重现”继续泄露已撤销资料。

首版不宣称跨宿主机索引共享已完成。未来多机需增加对象存储/索引下载缓存或合适的检索服务，单独验证 LanceDB 文件、只读并发、版本发布和恢复；不把 NFS 挂载视为自动正确。

原 Memory/MCP 管理 UI 继续保留。Java 授权后调用引擎内部资源接口，修改请求具有幂等 request_id；知识上传与索引任务异步化，及时返回 job_id，处理现有冷 embedding 下载超出 BFF 普通请求时限的问题。MCP 工具发现/调用仍在 Python，Java 保存受信任配置与授权元数据。

## 12. Token 配额与资源控制

Python 保留当前请求边界预算及工具结果压缩；不以 Redis 窗口替代 ContextManager/BudgetGuard。

Java 管 tenant/project 并发与任务准入；Python 在每次 provider 调用前申请 Redis 原子配额预留，使用稳定 model_call_id，执行后以真实 usage 结算，usage/预留记录持久化引擎库用于去重和重建。配额估算与真实账单分列，usage 缺失时保留未知预留并告警，不假设消耗为零。

Redis 故障时停止新增配额准入；已发出的调用仍可返回并持久化，恢复后结算。限额、预留期限、unknown 回收规则由 M6 的专项契约确定并测故障，首个异步闭环不把精确费用控制列为已完成。

## 13. 数据、前端与上线策略

首版使用新数据库/新卷启动，初始化明确身份与项目；不自动导入本机或云端历史，不复用旧有效审批。旧系统的数据/凭据/索引保持原位。若需历史导入，后续制作只读导出、tenant 映射、hash 核验和演练报告；禁止将旧 PREPARED/APPROVED 直接变成新版可执行动作。

前端保留页面、报告展示和交互。改造 services/types、BFF、身份/session、SSE reconnect、资源管理与仪表盘。已有 UI 不等于接口兼容；新 `/api/v1` 与旧 `/devpilot` 的映射明确放在适配层，最终移除旧后端依赖。

新 Compose 包含 frontend、control-plane、agent-engine API/worker（同镜像不同角色）、MySQL、Redis、RabbitMQ、edge；索引 worker 为同引擎镜像能力角色。数据服务不默认暴露公网，持久卷/独立账号/secret 明确声明。备份涵盖两个 MySQL 库、资源/索引版本清单与独立安全保存的 secret/TLS；Redis 会话可失效重建，RabbitMQ/Outbox 的重复交付须由账本承受。

当前公网旧版不在本轮规划操作中更新。新版在隔离环境通过工程、故障、浏览器门禁后再形成具体上线/切换方案；代码 tag 回退与数据库降级严格区分。

## 14. 分阶段路线和退出条件

| 批次 | 可演示交付 | 必须通过的门禁 |
|---|---|---|
| M0 技术预检 | 版本锁定、隔离环境、Agno MySQL/记忆/快照预检、LanceDB 版本目录可行性 | 真实依赖启动与进程重建读取；失败则先修订设计，不假定兼容 |
| M1 契约与基础 | schema/example、Flyway/引擎迁移、服务身份、租户项目授权、新 Compose | 空库启动、非法/跨租户消息拒绝、数据库账号无越界写权 |
| M2 最小异步闭环 | Java 提交 → Outbox/MQ → Python 受控替身 → 结果 → Java 查询/SSE | 重投去重、接管 ACK、结果去重、断连补取；不调用真实模型/外部写入 |
| M3 真实 Agent 抽取 | 现有 Workflow、记忆、上下文、只读 MCP、报告与证据接入 | 核心路由/并行/预算/作用域回归；隔离离线场景；显式授权后真实模型只读验证 |
| M4 前端与资源完整 | 工作台/任务/会话/Memory/Knowledge/MCP/观测改接 | 现有主要页面浏览器闭环、索引版本与删除失效、会话/权限/游标隔离 |
| M5 Java 治理写入 | 固定提案、审批、派发、核对、撤权/取消、审计 | 重建 P2 13 场景及跨服务新增窗口；远端 fixture 持久计数；真实写入另做具体预览审批 |
| M6 配额、Webhook、故障完善 | 配额预留结算、Webhook 验签/重投去重、租约与DLQ运维 | 并发预算、Redis故障、签名负例、重复/乱序/旧执行者迟到、模型失联的真实边界 |
| M7 新架构交付 | Linux独立部署、备份恢复、压测基线、运维手册、切换预案 | 恢复默认禁写、跨容器重建、公开端口/凭据隔离、资源与并发实测；不冒充多机HA |

M0–M2 是最先详细化的实现范围；后续批次保持目标、接口边界、验收清晰，在前一批退出后展开具体代码任务。总体不报未经测量的天数或并发提升。

## 15. 质量与故障验收

工程、业务语义、真实集成、生产运行四类记录分开。优先有意义的边界测试：

- MySQL提交成功但MQ未投递；broker确认丢失；引擎接管后进程退出；模型完成但最终事件尚未发送；Java落库后ACK丢失。
- 同一execution重复投递、不同消息ID重复结果、事件乱序/缺口、旧generation迟到；不能重复执行或回退终态。
- 用户撤权/取消与派发竞争；租户/项目/用户记忆隔离；SSE跨任务游标、退出和连接中撤权。
- 固定内容被篡改、自批、审批过期、两个writer、POST响应丢失、未知远端暂不可见、数据库结果落库前退出；保留最多一次POST/禁止类零POST。
- 索引重建中查询、过期indexer、文档删除、memory更新删除后的快照失效；不能读取其他项目旧文件。
- Redis重启/丢缓存/配额结算重复，持久usage与未知预留不丢失；恢复备份后不盲重发外部操作。

P3 冻结材料和旧artifact保持不变；新架构接入评估需要记录新代码/配置/hash/调用预算。迁移期间不把不同代码版本最好成绩拼接，不将运行时模型核查替代人工签注。

## 16. 来源与仍需验证的事项

本地证据：`backend/docs/P2_ACCEPTANCE.md`、`backend/docs/P33_EXECUTION.md`、`docs/PROJECT_OVERVIEW.md`、`docs/CLOUD_DEPLOYMENT_EXECUTION.md`、`docs/P4_NEXT_HANDOFF.md`，以及迁移映射中的当前源码。本轮未重跑旧版完整回归。

外部文档于 2026-11-16 查询：

- [Spring Boot 系统要求](https://docs.spring.io/spring-boot/system-requirements.html)：当前稳定页 4.1.2，最低 Java 17；Java 21 是本设计选择。
- [MySQL 版本模型](https://dev.mysql.com/doc/refman/8.4/en/mysql-releases.html)：选择 8.4 LTS，具体补丁由 M0 固定。
- [Agno MySQL](https://docs.agno.com/database/providers/mysql/overview)：MySQLDb 支持会话与记忆等；不替代当前锁定版本的真实数据库预检。
- [RabbitMQ 发布周期](https://www.rabbitmq.com/release-information)、[可靠性](https://www.rabbitmq.com/docs/reliability)：确认/重投仍需要应用幂等。
- [Redis Pub/Sub](https://redis.io/docs/latest/develop/interact/pubsub/)：不能提供断线事件回放。

待 M0 解决的是依赖兼容与运行环境，不是重新选择 RabbitMQ 或推迟仓库保存。部署资源规模、跨机器拓扑和真实模型/写入调用必须基于具体环境与动作另行验收。
