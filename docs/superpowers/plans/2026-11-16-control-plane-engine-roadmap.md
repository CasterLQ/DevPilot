# DevPilot 控制面与执行面分阶段 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在已保存的旧架构基线上，建设 Java 业务控制面与 Python 智能体执行面，保留现有能力及防重复/权限/证据边界。

**Architecture:** 两个核心服务；Java拥有业务任务、审批、操作账本和用户事件，Python拥有原生执行、记忆、上下文及检索计算。MySQL分库分账号，RabbitMQ至少一次交付，Redis辅助会话/配额；持久事件支撑SSE。

**Tech Stack:** Java 21、Spring Boot建议4.1.x、Spring JDBC/Security/AMQP/Session、Flyway、Python 3.13/Agno 3.1.12/FastAPI、MySQL 8.4 LTS、RabbitMQ建议4.4.x、Redis、现有Next.js/LanceDB/FastEmbed。

**Spec:** `docs/superpowers/specs/2026-11-16-control-plane-engine-design.md`；文件映射：`docs/architecture/2026-11-16-migration-map.md`。

状态：2026-11-16 M0与M1 Task2–4已完成，见 `docs/architecture/execution/M1_ACCEPTANCE.md`。M2 Task5–8已完成，见 `docs/architecture/execution/M2_ACCEPTANCE.md`；下一步按M3实施计划抽取真实Agent。M3–M7在前一批退出后展开详细实施计划。

## Global Constraints

- 旧版 `origin/main` 与标签 `legacy/python-architecture-20261116` 保留；新开发分支 `feat/java-control-plane-python-engine`。
- Python首批保留3.13、Agno3.1.12，以现有锁文件为基线仅新增必需驱动/直接依赖；不同时升级框架/提示词/检索策略。
- Java为业务状态和外部写入唯一权威；Python无控制库写权限和GitHub写凭据。
- 各作用域包含tenant_id；用户偏好限tenant + user，项目事实限tenant + user + project。
- task_id、execution_id、attempt_no、generation分别建模；命令与事件可重复，处理必须幂等。
- 任务状态与终止事件同事务，数据库与MQ经Outbox衔接；Redis/PubSub不作唯一事实。
- UNKNOWN不能盲重发GitHub POST；新架构重验P2，P3未通过结论继续保留。
- 当前公网旧版不在本轮变更；真实模型/真实写入不作为默认自动测试步骤。
- 业务代码实施需先完成设计审阅；每批以实际证据验收后推进，不能跳过失败门禁。

## Review Focus

1. 跨租户相同project_id或相同user_id：不能共享记忆/会话/任务；Task 3/6必须覆盖。
2. 同一个execution使用新message_id重复提交：不能重复执行；Task 5必须覆盖，不能只按message_id去重。
3. terminal先到、started后到：查询不能回退RUNNING；Task 6必须覆盖。
4. SSE游标有效但属于另一任务，或连接期间撤权：拒绝读取并关闭流；Task 7必须覆盖。
5. 引擎ACK后、真正开始执行前退出：execution_job不能丢失，恢复后只接管同一execution；Task 5/8必须覆盖。

---

## 已完成的仓库准备

- [x] 检查远端与现有改动，保留95项工作区改动。
- [x] 对发布候选做常见令牌/私钥/URL凭据模式扫描；暂存内容无敏感路径，`git diff --cached --check`通过。
- [x] 提交旧版 `53ce8a8` 并原子推送main与旧版标签；远端hash核对一致。
- [x] 在原工作目录建立新分支；未创建额外worktree。
- [x] 确认本机Java21/Maven与Agno MySQL适配器；本机未发现Docker命令。

以上不是旧版完整测试/构建通过证明。

## M0：可行性与运行环境预检

### Task 1：固定技术基线与隔离集成环境

**Files:**
- Create: `docs/architecture/adr/0001-runtime-and-storage-baseline.md`
- Create: `tests/acceptance/environment-requirements.md`
- Create: `tests/probes/pyproject.toml`、`tests/probes/uv.lock`（隔离预检环境，沿用已锁定Agno/检索版本，添加MySQL驱动）
- Create: `tests/probes/test_agno_mysql_probe.py`
- Create: `tests/probes/test_index_generation_probe.py`
- Later reuse: `backend/uv.lock`、`backend/src/devpilot/knowledge.py`、`backend/src/devpilot/memory/store.py`

**Interfaces:**
- Consumes: 当前锁定Python依赖、已安装MySQLDb签名、可用隔离Docker宿主机。
- Produces: 明确版本/镜像摘要、数据库适配器选项、集成命令和可行性记录。

- [x] 确定可用Docker测试环境并记录OS/CPU/内存/卷目录；本机不可用时使用隔离Linux测试主机，不操作旧生产project。
- [x] 核验Java21与Boot稳定系列、AMQP/Security/Session/Flyway/Testcontainers组合并固定版本；不使用latest标签。
- [x] 编写MySQL预检，真实保存/读取Agno会话、run、memory，在第二独立进程读取；验证UTF-8中文/换行与更新删除。
- [x] 验证当前Agno版本的MySQL事务/错误传播/表名配置；确认引擎账号无法写控制库。
- [x] 验证LanceDB新generation构建、旧版本读取、双读进程和构建失败不影响已发布版本；失败则修订拓扑。
- [x] 运行 `uv run --project tests/probes --locked pytest tests/probes -q` 并保存脱敏日志；双平台完整probe套件通过，Java独立完整测试通过。
- [x] 提交ADR与预检测试，记录实际命令；不启用真实模型或GitHub writer。

## M1：契约、服务基础、身份与持久化

### Task 2：冻结协议样例与测试语义

**Files:**
- Create: `contracts/v1/envelope.schema.json`
- Create: `contracts/v1/analysis-requested.schema.json`
- Create: `contracts/v1/execution-event.schema.json`
- Create: `contracts/v1/examples/{analysis-requested,execution-finished,execution-failed}.json`
- Create: `contracts/v1/examples/invalid/`（跨作用域、未知版本、超大正文、非法预算等样例）
- Create: `docs/architecture/communication-v1.md`

**Interfaces:**
- Consumes: 设计第8节的envelope、命令/事件和信任边界。
- Produces: 两语言共用schema与样例；明确每类事件可推动的状态、重复/乱序处理。

- [x] 固定 `schema_version="1.0"`，message_type使用`.v1`后缀，拒绝未知major；ID字符串、UTC时间，预算为正整数；区分Java generation与引擎lease_epoch。
- [x] 命令最大256KiB，事件最大64KiB；冻结完整报告的受认证artifact读取/大小/hash/归属要求，实际客户端在M2实现。
- [x] 定义命令、cancel、accepted/heartbeat/finished/failed及report_ready事件，冻结task/execution/generation语义。
- [x] 以同一批合法/非法JSON样例验证Java/Python结果一致；增加中文、空值、字段顺序及CRLF样例。
- [x] 冻结 `POST /api/v1/tasks` 的202受理结果与幂等冲突：同键同内容返回原task，同键不同内容409；端点在Task3实现。
- [x] 将消息去重与Webhook投递去重分开，写明消息ID保留期与DLQ人工重放仍受业务幂等约束。
- [x] 提交契约与文档；M1及后续任务必须引用这些样例，不各自发明DTO。

### Task 3：控制面骨架、数据库与授权

**Files:**
- Create: `devpilot-control-plane/pom.xml`、Maven Wrapper、`src/main/java/com/devpilot/control/ControlPlaneApplication.java`
- Create: `devpilot-control-plane/src/main/resources/db/migration/V1__identity_project_task.sql`
- Create: `devpilot-control-plane/src/main/resources/db/migration/V2__messaging_and_events.sql`
- Create: `devpilot-control-plane/src/main/java/com/devpilot/control/{identity,project,task,security}/`
- Test: `devpilot-control-plane/src/test/java/com/devpilot/control/TaskAdmissionIntegrationTest.java`
- Test: `devpilot-control-plane/src/test/java/com/devpilot/control/AuthorizationIntegrationTest.java`

**Interfaces:**
- Produces: `TaskApplicationService.submit(Actor actor, SubmitTaskCommand command, String idempotencyKey): TaskReceipt`。
- Produces: `AuthorizationService.require(Actor actor, String tenantId, String projectId, String permission): void`。
- Produces: `TaskReceipt(task_id, execution_id, attempt_no, lifecycle)`，JSON使用snake_case；内部Actor从认证派生。

- [x] 先编写真实MySQL测试：同键返回同任务/不同payload409；跨tenant同名project不可读；用户不能指定另一身份；角色撤销生效。
- [x] 运行测试确认缺少实现而失败；实现最小Spring JDBC/Flyway与事务服务，再验证通过。
- [x] 任务、首attempt、Outbox在同一事务写入；唯一键至少包含tenant/requester/project/idempotency_key，payload_hash用于内容一致检查。
- [x] 保留本地访问令牌的最小身份方案，凭据只存摘要；实现Java会话与Redis存储，BFF接入在M4完成。
- [x] 编写并通过数据库账号隔离/越权负例；readiness区分依赖不可用与liveness。
- [x] 运行 `./mvnw verify`（Windows用`mvnw.cmd verify`），保存实际结果并提交。

### Task 4：基础设施与可靠消息基础

**Files:**
- Create: `deploy/docker-compose.yml`、`deploy/docker/control-plane.Dockerfile`、`deploy/docker/agent-engine.Dockerfile`
- Create: `deploy/mysql/init/`、`deploy/rabbitmq/definitions.json`、新架构`.env.example`
- Create: `devpilot-control-plane/src/main/java/com/devpilot/control/messaging/{OutboxPublisher,RabbitTopology}.java`
- Test: `devpilot-control-plane/src/test/java/com/devpilot/control/OutboxIntegrationTest.java`

**Interfaces:**
- Consumes: V2 outbox/inbox/event表与contracts/v1。
- Produces: `OutboxPublisher.publishBatch(int limit): PublishBatchResult`；confirmed才标记发送，未知确认可重投同message_id。

- [x] 编写失败测试：数据库提交后publisher退出仍可投递；确认丢失允许重复；不可路由消息不标记已发送。
- [x] 配置命令/事件exchange、持久队列、有限延迟重试与DLQ，声明生产者/消费者最小权限；broker单节点不标HA。
- [x] 实现带claim/过期回收的Outbox批处理；发送网络请求不占长数据库事务。
- [x] Compose隔离新project/卷，不使用旧devpilot卷；数据服务不默认暴露宿主公网。
- [x] 从空卷真实启动、健康检查、停止重建、持久记录核对；不得以compose语法验证代替实际启动。
- [x] 在隔离环境运行集成测试并提交。

## M2：最小异步执行与持久SSE

M2使用明确标记的可控替身执行器，只验证跨语言基础链路，不宣称已迁移真实Agent。

### Task 5：引擎持久接管与执行租约

**Files:**
- Create: `devpilot-agent-engine/pyproject.toml`、`src/devpilot_engine/{app,worker}.py`
- Create: `devpilot-agent-engine/src/devpilot_engine/messaging/{consumer,outbox}.py`
- Create: `devpilot-agent-engine/src/devpilot_engine/storage/execution_repository.py`
- Create: `devpilot-agent-engine/src/devpilot_engine/runtime/{contracts,leases,stub_executor}.py`
- Create: `devpilot-agent-engine/migrations/0001_execution_inbox_outbox.sql`
- Test: `devpilot-agent-engine/tests/integration/test_execution_acceptance.py`

**Interfaces:**
- Consumes: Task 2命令，Task 4 Rabbit拓扑，独立engine库账号。
- Produces: `ExecutionRepository.accept(command: AnalysisCommand) -> Acceptance`、`claim(execution_id: str, worker_id: str) -> Lease | None`。
- Produces: `StubExecutor.execute(context: ExecutionContext) -> ExecutionResult`；结果事件持久写outbox。

- [x] 编写失败测试：同message重复、新message同execution重复均只有一个execution_job；同execution不同payload/hash拒绝；未授权scope拒绝。
- [x] 在MySQL事务内写inbox/job后ACK；ACK后尚未开始的job可被另worker接管，租约过期只更换该未开始execution的lease_epoch。
- [x] 实现可控替身（成功、证据不足、失败、可阻塞），产生持久started/finished事件；不加载模型Key。
- [x] 对更新状态、发布最终结果和提交长期数据检查有效lease_epoch；仅未开始的job可换worker执行；RUNNING失联标LOST、不自动重放模型；旧worker晚到不能覆盖新代次。
- [x] 真实子进程退出与双worker竞争测试通过；运行 镜像内 `python test_execution_acceptance.py` 与 `python3 tests/acceptance/m2_runtime.py --project devpilot-m1-20261116` 后提交。

### Task 6：控制面接收结果、报告与授权投影

**Files:**
- Create: `devpilot-control-plane/src/main/java/com/devpilot/control/execution/ExecutionEventConsumer.java`
- Create: `devpilot-control-plane/src/main/java/com/devpilot/control/task/TaskProjectionService.java`
- Create: `devpilot-control-plane/src/main/java/com/devpilot/control/integration/engine/EngineArtifactClient.java`
- Create: `devpilot-agent-engine/src/devpilot_engine/api/artifacts.py`
- Test: `devpilot-control-plane/src/test/java/com/devpilot/control/ExecutionProjectionIntegrationTest.java`

**Interfaces:**
- Produces: `TaskProjectionService.apply(ExecutionEvent event): ApplyResult`，结果含APPLIED/DUPLICATE/STALE/INVALID。
- Produces: `GET /internal/v1/artifacts/{artifact_id}`（服务认证、execution作用域、大小/hash校验）。
- Produces: `GET /api/v1/tasks/{task_id}`，业务完成只来自已接收报告和明确outcome。

- [x] 失败测试覆盖重复event_id、新event_id重复终态、terminal先到started后到、旧attempt结果以及跨tenant相同ID。
- [x] 先从受信任内部API核对artifact，不在数据库事务内执行长网络请求；按不可变hash暂存后，在事务内复核active attempt并保存报告/终态/事件。
- [x] inbox去重、状态投影和可见事件同事务完成后ACK；缺失sequence触发补取并标记覆盖状态。
- [x] 验证执行正常结束但outcome=insufficient_evidence时task_completed=false；未知终态不得默认成功。
- [x] 控制面落库后ACK丢失再投递不产生第二份业务结果；运行集成测试后提交。

### Task 7：持久SSE与连接权限

**Files:**
- Create: `devpilot-control-plane/src/main/java/com/devpilot/control/event/{TaskStreamController,TaskEventRepository}.java`
- Test: `devpilot-control-plane/src/test/java/com/devpilot/control/TaskStreamIntegrationTest.java`
- Create: `contracts/v1/task-view.schema.json`、`contracts/v1/task-event.schema.json`

**Interfaces:**
- Produces: `GET /api/v1/tasks/{task_id}/stream`，支持Last-Event-ID与heartbeat。
- Consumes: Task 6持久事件/授权服务；不得依赖单个进程内事件缓冲。

- [x] 测试事件发送前断开、跨Java实例重连、重复游标、未知游标、跨任务游标和流中撤权。
- [x] 按task_sequence增量读持久事件，校验归属并持续复核权限；终态查询与终止事件视图一致。
- [x] 限制每连接读取批次和发送缓冲；慢客户端可断开后补读，不能无界占内存。
- [x] 在反向代理配置中关闭SSE缓冲，真实HTTP验证重连；结果入库与Redis故障时的读取边界写入记录。
- [x] 通过定向测试并提交。

### Task 8：跨服务M2故障验收

**Files:**
- Create: `tests/acceptance/test_async_task_lifecycle.py`
- Create: `tests/acceptance/test_messaging_crash_windows.py`
- Create: `docs/architecture/execution/M2_ACCEPTANCE.md`

**Interfaces:**
- Consumes: M0–M2的真实MySQL/RabbitMQ/Redis/HTTP服务，替身仅限模型执行。
- Produces: 各故障窗口明确计数、任务/attempt/事件ID与脱敏证据。

- [x] 实测数据库提交后未发送、发布确认丢失、引擎持久接管后退出、完成后outbox未发、Java落库后ACK丢失。
- [x] 每个成功execution只产生一次有效终态；被重复投递的消息不产生第二execution；ACK后未执行的job不会遗失。
- [x] 实测相同idempotency key跨tenant互不影响、同tenant不同内容409、跨任务SSE游标拒绝。
- [x] 运行M2端到端门禁并保存所有失败与成功记录；验收只写实际覆盖范围。
- [x] M2通过后再详细规划M3；提交记录与下一入口。

## M3–M7 后续批次展开约定

| 批次 | 主要路径/接口 | 退出门禁与下一批依赖 |
|---|---|---|
| M3 Agent抽取 | `devpilot-agent-engine/src/devpilot_engine/{workflow,model,context,memory,tools,storage}/`；旧文件映射见迁移表 | 真实Agno离线集成、MySQL记忆/快照跨进程、并行/有界复核/授权失效、引用与usage保留；通过后接产品资源 |
| M4 产品与资源 | Java `resource/conversation/insight`；Python `api/knowledge,memory,mcp`；前端BFF/services/types/hooks | 页面能力清单逐项打通；索引版本发布/删除失效；退出重放、项目切换、跨实例SSE；通过后接写入 |
| M5 治理与writer | Java `governance/integration/github/audit`；版本化动作/许可/账本迁移 | 重建P2 13场景、跨服务新增故障、固定预览/禁止自批/撤权、unknown暂不可见与两个writer；真实写入必须新动作审批 |
| M6 配额/Webhook/运维 | Java `integration/github/webhook`、Python `model/quota`；DLQ/租约诊断 | 原始body验签、事件白名单、X-GitHub-Delivery去重、忽略本系统写入回环；配额预留/结算/Redis故障与usage未知；禁止旧worker覆盖 |
| M7 部署与交付 | `deploy/`、`docs/architecture/execution/`、运维手册与切换预案 | 空环境部署/两个控制面与两个执行worker实例演练、备份恢复默认禁写、真实模型只读专项、测量资源/并发基线；与P3质量退出分开 |

每批详细计划至少包含实际文件、输入输出契约、关键失败测试、命令、实际结果、剩余限制。M3之前不把整份旧目录机械复制后删除SQLite称为迁移完成；M5之前不开启真实writer。

## 规划验收与本轮停止点

- 旧架构已保存并推送，开发分支已建立。
- 设计、迁移映射、分阶段路线形成可审阅文件，并完成可实施性审查后交付。
- 本轮不创建产品脚手架、不修改现有运行逻辑、不安装依赖、不迁移数据库、不部署新版。
- 用户审阅通过后从M0开始执行；不默认一次跨越全部批次。
