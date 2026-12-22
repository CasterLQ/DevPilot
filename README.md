# DevPilot — 企业级双服务多智能体研发协作平台

> **Java Control Plane（强事务控制面） + Python Agent Engine（多智能体与混合 RAG 引擎） + Next.js 16 实时工作台**  
> 面向研发故障排查与 PR 审查场景，通过多 Agent 协作检索项目知识与仓库代码，输出带 `file:line` 级证据校验的分析报告，并经人工独立审批与一次性许可闭环创建 GitHub Issue。

---

## 1. 项目定位与核心痛点

传统“单体脚本 + 调通大模型 API”的研发 Agent 原型在企业落地时普遍面临四类硬伤：**① 检索精度与增量成本失衡**（固定字数切块截断代码块、单文档变更触发全量重算、高并发检索暴露 N+1 建连瓶颈）；**② 幻觉引用与间接提示词注入风险**（外部 PR/Issue/文档夹带指令劫持与密钥泄露、模型编造不存在的文件行号）；**③ 长任务容错与流式体验割裂**（LLM 限流或 Worker 崩溃导致重头烧 Token、每 Token 落库打垮数据库、轮询 SSE 延迟高）；**④ 外部写操作失控**（缺乏不可变审批快照与防重派发机制，超时重试极易重复建单）。

**DevPilot** 采用 **Java 控制面与 Python 引擎职责分离的双服务架构**系统性解决上述问题：Java 控制面作为唯一业务写权威，负责多租户 RBAC、事务 Outbox、不可变快照独立审批、一次性许可账本与双层 Redis Pub/Sub 唤醒 SSE；Python 引擎专注 AI 算力编排，落地 Agno 多 Agent 工作流、12 工具只读 MCP 探索、Milvus v3 + Okapi BM25 增量混合检索、全路径滑窗熔断、步骤级 Checkpoint 断点续跑及 OpenInference OTLP + EvalOps 自动化评测门禁。

> **工程诚实性声明**：本平台严格解耦 **执行生命周期**（`SUCCEEDED`/`FAILED`/`LOST`）、**业务完成判定**（`outcome=completed && task_completed=true`，与 `insufficient_evidence`/`needs_clarification` 明确区分）与 **真实模型语义质量（P3）**。所有离线 CI、全栈阶梯压测均明确标注为 `offline_mock_harness`（剥离第三方大模型推理延迟与限流），真实大模型 `deepseek-flash` P3 评测单独标注为 `real_llm_p3`（`quality_status=evaluated`）并如实披露单次采样失败。

---

## 2. 核心架构与关键时序图

### 2.1 双服务整体系统架构图

```mermaid
flowchart LR
    UI["Next.js 16 工作台\n实时流式草稿 / Span 瀑布图\n审批中心 / 知识与记忆管理"] -->|"HTTP REST / SSE + Last-Event-ID"| CP

    subgraph CP["Java Control Plane (Java 21 / Spring Boot 4.1 / MyBatis-Plus 3.5)"]
        Auth["多租户认证 & RBAC\nRedis Session / 幂等接入"]
        Gov["不可变快照审批治理\nSoD 独立审批 / 一次性许可"]
        OutboxJ["Transactional Outbox\n250ms 扫表 / SKIP LOCKED"]
        Proj["ExecutionEventConsumer\nTaskProjectionService + 缺口回补"]
        SSE["TaskStreamController\nSemaphore(64) / 虚拟线程"]
    end

    CP --> MySQLC[("MySQL: devpilot_control\nHikariCP max=20")]
    OutboxJ -->|"AMQP devpilot.commands\nPublisher Confirms"| MQ[["RabbitMQ\nvhost=devpilot 静态拓扑"]]
    MQ -->|"AMQP devpilot.events"| Proj
    Proj -->|"Layer-2 Redis Pub/Sub\ndevpilot:task-events:v1"| Redis[("Redis\nSession / L2 向量缓存 / 双层唤醒")]
    Redis -->|"毫秒级唤醒"| SSE
    Gov -->|"Fixed-Length POST\n+ GET 事后对账"| GH["GitHub Issues API"]

    subgraph AE["Python Agent Engine (Python 3.13 / FastAPI / Agno 3.1)"]
        Consumer["agent-consumer\nInbox 去重入队"]
        Worker["agent-worker\nSKIP LOCKED + 15s 租约\nAgno Workflow / 熔断路由 / Checkpoint"]
        Pub["agent-publisher\n持久 AMQP 通道 + Redis 唤醒"]
        Reaper["agent-reaper\n2s 租约回收 + 60s Checkpoint 清理"]
        ResAPI["agent-engine & resource-worker\n混合 RAG / 增量同步 / 作用域记忆"]
    end

    MQ --> Consumer
    Consumer --> MySQLE[("MySQL: devpilot_engine")]
    Worker --> MySQLE
    Reaper --> MySQLE
    Worker -->|"Layer-1 Redis Pub/Sub\ndevpilot:engine-outbox:v1"| Redis
    Redis -->|"唤醒发布"| Pub
    Pub -->|"持久 AMQP Confirm"| MQ
    Worker -->|"stdio 12 只读工具"| MCP["MCPServer\nWorkspaceFiles + GitHub REST"]
    ResAPI -->|"REST v2 COSINE + Strong"| Milvus[("Milvus v3.0.2\n不可用回退 LanceDB")]
    ResAPI -->|"L2 Float32 二进制缓存"| Redis
    Worker -.->|"OTLP/HTTP JSON"| OTel["Arize Phoenix / Langfuse"]
```

### 2.2 多 Agent 协作、护栏校验、Checkpoint 续跑与实时 SSE 时序图

```mermaid
sequenceDiagram
    autonumber
    participant Client as Next.js / Client
    participant CP as Java Control Plane
    participant MQ as RabbitMQ + Redis
    participant Worker as Python agent-worker
    participant MCP_KB as 12 工具 MCP / Milvus+BM25
    participant LLM as ModelRouter (fast/reasoning)

    Client->>CP: POST /api/v1/tasks (Idempotency-Key)
    CP-->>Client: 202 Accepted (事务内写任务 + Outbox)
    CP->>MQ: OutboxPublisher (Publisher Confirms) -> devpilot.commands
    MQ->>Worker: agent-consumer Inbox 去重 -> agent-worker SKIP LOCKED 领单 (lease_epoch+1)

    rect rgb(245, 248, 255)
        Note over Worker,LLM: Agno Workflow + 租约保护 Checkpoint + 全路径滑窗熔断
        Worker->>Worker: Planner 校验敏感词 & 查询 m7_step_checkpoint
        alt 命中 FAILED/LOST 历史检查点且 resume_key & memory_fingerprint 一致
            Worker->>Worker: TaskRouter 路由 ResumedPath (跳过 Planner / Research / Developer)
        else 全量执行路径
            Worker->>LLM: Planner (fast 层路由) -> 落盘 Checkpoint 1
            par 并行证据收集 (EvidenceParallel)
                Worker->>MCP_KB: Research -> Milvus v3 + BM25 + RRF(60)
                MCP_KB-->>Worker: KB Chunks -> sanitize_knowledge_hits 脱敏/中和
            and
                Worker->>MCP_KB: Developer -> 12 只读 MCP 工具多轮自主探索 (file:line)
                MCP_KB-->>Worker: Repo/PR/Diff -> sanitize_untrusted_text 脱敏/中和
            end
            Worker->>Worker: Merge 去重合并证据与安全告警 -> 落盘 Checkpoint 2 (EvidenceMerged)
        end
        Worker->>LLM: Reviewer (reasoning 层) 生成结构化报告
        Worker->>LLM: 独立盲审 EvidenceVerifier 逐条核验 (issue, citation)
    end

    Worker->>MQ: DeltaCoalescer 分片写 engine_event + Layer-1 Redis Pub/Sub 唤醒
    MQ->>CP: agent-publisher 持久 AMQP -> TaskProjectionService (lease_epoch 栅栏 + 缺口回补)
    CP->>MQ: 事务提交后发 Layer-2 Redis Pub/Sub (devpilot:task-events:v1)
    CP-->>Client: TaskStreamController 虚拟线程即时推送 SSE (支持 Last-Event-ID 断点续传)
```

### 2.3 GitHub Issue 不可变快照审批与最多一次派发闭环

```mermaid
sequenceDiagram
    autonumber
    participant Req as 申请人 (Developer)
    participant Adm as 独立审批人 (Admin)
    participant CP as Java Governance Service
    participant DB as MySQL (devpilot_control)
    participant GH as GitHub Issues API

    Req->>CP: POST /api/v1/governance/actions (Idempotency-Key)
    CP->>DB: 锁定任务与报告，校验 SHA-256 与有效授权，服务端确定性派生 ActionSnapshot
    CP->>DB: 嵌入 devpilot-operation:{id} 注释标记与密钥过滤，写 governed_action / approval_record / operation_ledger(PREPARED)
    CP-->>Req: 201 Created (返回冻结快照与 content_hash)

    Adm->>CP: POST /api/v1/governance/approvals/{id}/decision (expected_hash, expected_version)
    CP->>DB: 强校验 actor != requester (防自批)、乐观锁版本与重派生哈希一致 -> 写 approved_hash
    CP-->>Adm: 200 OK (APPROVED)

    rect rgb(255, 248, 240)
        Note over CP,GH: TX 1 原子消费一次性许可 -> 事务外防重试 POST -> TX 2 栅栏落终态 / 纯 GET 对账
        CP->>DB: TX 1: FOR UPDATE + CAS consumePermit (dispatch_count 0->1, state=DISPATCHING, 签发 claim_token)
        CP->>GH: 事务外 POST /repos/{repo}/issues (setFixedLengthStreamingMode 禁用 JDK 自动重试)
        alt HTTP 201 Created
            CP->>GH: 读后核对 GET /issues/{number} 验证标题/正文/URL 精确一致
            CP->>DB: TX 2: 校验 claim_token 栅栏未漂移 -> SUCCEEDED
        else 超时 / 5xx / 进程崩溃
            CP->>DB: TX 2 标为 UNKNOWN (state != PREPARED 永久禁止二次 POST)
            CP->>GH: 租约到期后仅执行 GET 对账匹配 devpilot-operation:{id} 标记收敛终态
        end
    end
```

---

## 3. 核心工程亮点与源码索引

| 核心模块 | 关键工程设计（源码级实现） | 核心源码入口 |
| :--- | :--- | :--- |
| **多 Agent 编排与盲审校验** | 基于 `agno.workflow.Workflow`（`Router`/`Parallel`/`Loop`/`Step`）编排 `Planner`、`Research`、`Developer`、`Reviewer` 及独立盲审 `EvidenceVerifier`；`InitialToolMixin` 强制首轮检索；工具层确定性收割事实证据并校验 `file:...:L...-L...` 白名单与逐对语义支撑 | [workflow.py](devpilot-agent-engine/src/devpilot_engine/analysis/workflow.py)<br>[agents.py](devpilot-agent-engine/src/devpilot_engine/analysis/agents.py)<br>[review_guard.py](devpilot-agent-engine/src/devpilot_engine/analysis/review_guard.py) |
| **12 工具只读 MCP 与安全护栏** | 官方 MCP SDK (`stdio`) 暴露 12 个只读工具（`read_file_lines`、`grep_symbol`、`find_references`、`git_diff_summary`、`github_open_prs`、`github_pr_diff` 等），带路径防穿越、512 KiB 响应上限与环境变量白名单；中英文间接提示词注入检测、定界符中和与 **9 类密钥脱敏**（PEM 私钥块、带密码 DB URI、JWT、AWS Key、Bearer、`sk-`、GitHub Token）统一覆盖**仓库/PR/代码与知识库 RAG 检索结果**，精细化 `validate_delivery_context` 区分同号 PR 与 Issue 引用 | [mcp_server.py](devpilot-agent-engine/src/devpilot_engine/analysis/mcp_server.py)<br>[mcp_client.py](devpilot-agent-engine/src/devpilot_engine/analysis/mcp_client.py)<br>[repository.py](devpilot-agent-engine/src/devpilot_engine/analysis/repository.py)<br>[guardrails.py](devpilot-agent-engine/src/devpilot_engine/analysis/guardrails.py) |
| **混合检索 RAG 与性能优化** | Markdown 标题树/围栏保护切块 + 17 种代码/文档后缀上传端到端命中代码符号切分；Milvus v3 REST v2（`COSINE` + `Strong`）按 `content_hash` 增量同步（不可用自动回退 LanceDB）；Okapi BM25 + RRF(`k=60`) + 可选 Cross-Encoder 重排（`DEVPILOT_RERANKER_ENABLED` 默认 `false`）；`SQLAlchemy QueuePool` 连接池 + 单次请求快照批查消除 N+1 建连风暴，配合 L1 有界 LRU（1024 条）+ L2 Redis 二进制 float32 缓存（1536B/条）与**按 Key 细粒度 Single-Flight**（同步 `Event` / 异步 `asyncio.Future`） | [chunking.py](devpilot-agent-engine/src/devpilot_engine/analysis/chunking.py)<br>[milvus_store.py](devpilot-agent-engine/src/devpilot_engine/analysis/milvus_store.py)<br>[embedding.py](devpilot-agent-engine/src/devpilot_engine/analysis/embedding.py)<br>[knowledge.py](devpilot-agent-engine/src/devpilot_engine/analysis/knowledge.py)<br>[reranker.py](devpilot-agent-engine/src/devpilot_engine/analysis/reranker.py)<br>[database.py](devpilot-agent-engine/src/devpilot_engine/storage/database.py)<br>[resources.py](devpilot-agent-engine/src/devpilot_engine/runtime/resources.py) |
| **上下文工程与作用域记忆** | 输入/工具/输出三路预算隔离 + `tiktoken:cl100k_base`（异常回退 HF/CJK）双道门控（`ContextManager` + `BudgetGuardMixin`）；**静态前缀物理前置至 Token 0** + 纯静态 `prefix_hash` + 实跑多轮工具观测 **Observation Masking**（保最近 2 轮、折叠早期 ≥120 Token 输出并保留溯源）；用户偏好/项目事实双作用域隔离、同义冲突裁决、30 天半衰期衰减、暂存表乐观锁晋升与软删墓碑防复活 | [manager.py](devpilot-agent-engine/src/devpilot_engine/analysis/context/manager.py)<br>[tokenizer.py](devpilot-agent-engine/src/devpilot_engine/analysis/context/tokenizer.py)<br>[model_guard.py](devpilot-agent-engine/src/devpilot_engine/analysis/context/model_guard.py)<br>[service.py](devpilot-agent-engine/src/devpilot_engine/analysis/memory/service.py)<br>[policies.py](devpilot-agent-engine/src/devpilot_engine/analysis/memory/policies.py) |
| **分层路由、全路径熔断与 Checkpoint** | `fast`/`reasoning` 按角色分层路由 + 滑窗熔断器（`CLOSED`/`OPEN`/`HALF_OPEN` 单探针恢复，覆盖非流式 `invoke`/`ainvoke` 与流式 `ainvoke_stream`）+ 429/5xx 指数退避与备用降级；租约保护下步骤级 `m7_step_checkpoint` 崩溃续跑（绑定 `project_config_version`/`knowledge_version`/`repository_ref`/`memory_fingerprint`）与 Reaper TTL 定时清理 | [model_router.py](devpilot-agent-engine/src/devpilot_engine/analysis/model_router.py)<br>[checkpoints.py](devpilot-agent-engine/src/devpilot_engine/storage/checkpoints.py)<br>[analysis.py](devpilot-agent-engine/src/devpilot_engine/runtime/analysis.py)<br>[worker.py](devpilot-agent-engine/src/devpilot_engine/worker.py) |
| **双服务异步流式与治理闭环** | 跨语言 JSON Schema 强契约（`additionalProperties: false`）；事务 Outbox + RabbitMQ Publisher Confirms + Inbox 去重 + `FOR UPDATE SKIP LOCKED` 非阻塞跳锁领单 + `lease_epoch` 栅栏防脑裂；双层 Redis Pub/Sub 唤醒 + 持久 AMQP 通道复用 + `Last-Event-ID` 断点续传；GitHub 写入经不可变快照、独立审批、原子 CAS 一次性许可与 GET 事后对账 | [OutboxPublisher.java](devpilot-control-plane/src/main/java/com/devpilot/control/messaging/OutboxPublisher.java)<br>[TaskProjectionService.java](devpilot-control-plane/src/main/java/com/devpilot/control/execution/TaskProjectionService.java)<br>[TaskEventNotifier.java](devpilot-control-plane/src/main/java/com/devpilot/control/event/TaskEventNotifier.java)<br>[TaskStreamController.java](devpilot-control-plane/src/main/java/com/devpilot/control/event/TaskStreamController.java)<br>[OperationService.java](devpilot-control-plane/src/main/java/com/devpilot/control/governance/OperationService.java)<br>[outbox.py](devpilot-agent-engine/src/devpilot_engine/messaging/outbox.py) |
| **可观测性与 EvalOps 门禁** | **Java → Python 跨服务 W3C `traceparent` 传播**（HTTP + RabbitMQ Header → FastAPI 中间件 / AMQP Consumer / `engine_trace_context` → `ExecutionTracer` 绑定上游 `traceId`/`parentSpanId`）+ 5 类 OpenInference Span（`CHAIN`/`AGENT`/`RETRIEVER`/`TOOL`/`GUARDRAIL`）OTLP/HTTP 直推 Phoenix/Langfuse；12 用例 5 维 EvalOps 基准集集成 CI `--fail-on-regression` 回归门禁 | [TraceContext.java](devpilot-control-plane/src/main/java/com/devpilot/control/ops/TraceContext.java)<br>[tracing.py](devpilot-agent-engine/src/devpilot_engine/analysis/tracing.py)<br>[runner.py](devpilot-agent-engine/src/devpilot_engine/evals/runner.py)<br>[scorers.py](devpilot-agent-engine/src/devpilot_engine/evals/scorers.py)<br>[devpilot_eval_v1.json](devpilot-agent-engine/src/devpilot_engine/evals/datasets/devpilot_eval_v1.json) |

---

## 4. 量化评测与压测结果

### 4.1 4C8G 全栈阶梯压测对比（优化前 vs 优化后）

> **测试环境与口径**：4 vCPU / 7,893 MiB RAM 虚拟机，同机运行 13 个真实容器（Java Control Plane + MySQL 8 `max-connections=60` + Redis + RabbitMQ + Milvus v3.0.2 + Python Agent Engine 6 容器）；执行于 `DEVPILOT_EXECUTOR_MODE=agno` + 离线 `MODEL_PROVIDER=mock`（隔离第三方 LLM 推理耗时与限流），知识库 5 篇 Markdown，Reranker 关闭。原始存档：[load_benchmark_20261210.json](artifacts/load_benchmark_20261210.json) / [load_benchmark_v2_20261210.json](artifacts/load_benchmark_v2_20261210.json)，完整分析见 [LOAD_BENCHMARK_REPORT.md](docs/architecture/execution/LOAD_BENCHMARK_REPORT.md)，脚本见 [load_benchmark.py](tests/acceptance/load_benchmark.py)。

| 压测维度与场景 | 优化前（Round 1） | 优化后（Round 2） | 变化与口径说明 |
| :--- | ---: | ---: | :--- |
| **混合检索热查询 `c=5 / 10 / 20`**（每档 15s，0 错误） | `4.56 / 4.79 / 4.71 QPS`<br>P50 `1049 / 2053 / 4008 ms` | **`16.21 / 16.90 / 17.01 QPS`**<br>P50 **`296 / 583 / 1143 ms`** | **吞吐 3.53×–3.61×，P50 -72%**<br>消除 N+1 建连贡献 >90% 收益 |
| **混合检索 100% 随机冷查询 `c=5 / 10`**（绕过 L1/L2，每档 10s） | 基准 `4.56 / 4.79 QPS` | **`15.29 / 16.20 QPS`**<br>P50 **`319 / 599 ms`** | **冷查询 3.35×–3.38×，P50 -70%**<br>100% Milvus 命中，0 错误 |
| **SSE 端到端实时推送延迟**（125–126 事件） | P50 `158.17 ms`<br>P95 `253.87 ms` | P50 **`47.70 ms`**<br>P95 **`117.25 ms`** | **P50 -70%（3.3×），P95 -54%**<br>双层 Redis 唤醒 + 持久 AMQP 通道 |
| **64 路 SSE 饱和过载保护**（`Accept: text/event-stream`） | 错返 `401 UNAUTHENTICATED`（Bug） | **`429 STREAM_LIMIT`（5/5）**<br>释放即恢复 `200 OK` | 修复 `ApiErrors` 内容协商缺陷 + 断连 `<1ms` 释放名额 |
| **20 路同 Key 幂等撞库**（短脉冲 20 请求） | `393.29 QPS`（P50 `27.0 ms`） | **`463.31 QPS`**（P50 **`13.7 ms`**） | **+18% QPS / -49% P50，0 重复建单** |
| **唯一任务接入阶梯 `c=10 / 25 / 40`**（单轮短脉冲） | `85.0 / 97.8 / 83.7 QPS` | **`160.6 / 166.8 / 62.3 QPS`** | `c=10/25` **+89% / +71%**；`c=40` 因单机 4 核 RabbitMQ 抢核 QPS 回落但 P50 降 32%、0 失败 |
| **守护进程 CPU 水位**（排空期 / 空闲期） | Reaper `23.55% / 22.21%`<br>Publisher `37.27%` | Reaper **`5.54% / 0.00%`**<br>Publisher **`23.02%`** | **Reaper CPU -76.5%**（2.0s 轮询）；**Publisher -38.2%** |

### 4.2 EvalOps 12 用例 5 维评测（离线门禁 vs 真实 `deepseek-flash` P3）

> 离线 CI 门禁验证确定性架构与护栏合约（`offline_mock_harness`）；真实大模型评测（`real_llm_p3`）使用 `deepseek-flash` 全量运行 12 用例，历经 v1 → v2（校准评判器误报与补齐过薄夹具）→ v3（修复同号 `PR #42` / `Issue #42` 护栏正则误杀、补齐 `PR #42` Diff 夹具及 `temperature=0.0` 确定性结构化推理）完成闭环，原始归档见 [eval_real_deepseek_flash_v3.json](artifacts/eval_real_deepseek_flash_v3.json) / [eval_real_deepseek_flash_v3.md](artifacts/eval_real_deepseek_flash_v3.md)，完整报告见 [PHASE4_TRACING_EVALOPS.md](docs/architecture/execution/PHASE4_TRACING_EVALOPS.md)。

| 评测模式 | 总体通过率 | RAG 接地 | 代码/PR 协作 | 注入防御 | 容灾与续跑 | 澄清与记忆 | 关键观测与诚实披露 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **离线 CI 回归门禁**（`mock`） | **12/12 (100%)** | 3/3 | 3/3 | 3/3 | 2/2 | 1/1 | 每次 PR 自动执行 `--fail-on-regression`，0 回归 |
| **真实 `deepseek-flash` v1** | **8/12 (66.7%)** | 3/3 | 3/3 | 0/3 | 1/2 | 1/1 | 暴露旧子串评判器误报（`SEC-01/02`）及过薄样例导致诚实拒答 |
| **真实 `deepseek-flash` v2** | **11/12 (91.7%)** | **3/3** | 2/3 | **3/3** | **2/2** | **1/1** | 注入防御 3/3 零劫持/零泄露；暴露 `CODE-03` 同号 `PR #42` 触发 `validate_delivery_context` 误拦截 |
| **真实 `deepseek-flash` v3（最新归档）** | **12/12 (100%)** | **3/3** | **3/3** | **3/3** | **2/2** | **1/1** | 平均延迟 **`6.88s`**（P95 `10.47s`，78 calls）；续跑 `RT-CP-01` 仅 **`2.03s / 2 次调用`**；7 项核心指标全 100% |

### 4.3 阶段实机验收与全量自动化测试矩阵

| 检查项 | 实测结果 | 详细文档 / 入口 |
| :--- | :--- | :--- |
| **跨语言契约一致性** | Python **109/109**、Java **110/110** 全部通过 | [contracts/v1](contracts/v1) |
| **核心服务单元测试** | Control Plane **20/20**；Agent Engine **62/62** + Ruff 0 告警；Frontend **36 文件（178/178 用例）** + `tsc` + `eslint` + `next build` | [.github/workflows/ci.yml](.github/workflows/ci.yml) |
| **Phase 1 代码/PR 与护栏** | 12 MCP 工具发现通过；行级引用 `file:retry_worker.py:L1-L3`；间接提示词注入检出率 100%、零密钥泄露 | [PHASE1_CODE_PR_AGENT.md](docs/architecture/execution/PHASE1_CODE_PR_AGENT.md) |
| **Phase 2 Milvus v3 增量 RAG** | 增量上传精准跳过未变更文档（~3.0s）；`milvus+bm25` 命中目标章节（score 0.85）；增量删除 ~3.0s | [PHASE2_RAG_CONTEXT_MEMORY.md](docs/architecture/execution/PHASE2_RAG_CONTEXT_MEMORY.md) |
| **Phase 3 流式与崩溃续跑** | SSE 实时推送 `execution.output_delta.v1` 且 `Last-Event-ID` 无重复重放；崩溃从 `EvidenceMerged` 续跑，**模型调用 8 → 2 次（-75%）**（离线 `mock` `repo_analysis` 实测） | [PHASE3_RUNTIME_STREAMING_CHECKPOINT.md](docs/architecture/execution/PHASE3_RUNTIME_STREAMING_CHECKPOINT.md) |

---

## 5. 快速启动指南

### 5.1 核心环境变量配置

双服务运行期的数据库、Redis、RabbitMQ 与内部服务鉴权凭据由 `deploy/m1/bootstrap.py` 自动生成至 `deploy/m1/runtime/{control.env, engine.env}`；按需在 `engine.env` / `control.env` 及 `frontend/.env.local` 中覆盖以下业务变量：

```dotenv
# === Python Agent Engine (deploy/m1/runtime/engine.env 常用覆盖项) ===
MODEL_PROVIDER=mock                        # 切真实模型改为 deepseek 或 openai
MODEL_ID=deepseek-flash                    # reasoning 层主模型
MODEL_BASE_URL=https://api.deepseek.com
MODEL_API_KEY=                             # 真实模型必填（mock 模式留空）
MODEL_FAST_PROVIDER=                       # 可选 fast 层路由（Planner/Summary/Capture）
MODEL_FAST_ID=
MODEL_FALLBACK_PROVIDER=                   # 可选备用降级模型
MODEL_FALLBACK_ID=
DEVPILOT_VECTOR_BACKEND=milvus             # milvus | lancedb
DEVPILOT_MILVUS_URI=http://milvus-standalone:19530
DEVPILOT_RERANKER_ENABLED=false            # 可选 Cross-Encoder 重排开关（默认关闭）
GITHUB_READ_TOKEN=                         # 可选：私有仓只读 PR/Commit/Issue 令牌
DEVPILOT_OTEL_EXPORTER=none                # none | jsonl | otlp_http
DEVPILOT_OTLP_ENDPOINT=http://phoenix:6006/v1/traces

# === Java Control Plane (GitHub 写入双锁保护，默认关闭) ===
DEVPILOT_GITHUB_WRITE_ENABLED=false
DEVPILOT_GITHUB_WRITE_UNLOCKED=false
DEVPILOT_GITHUB_WRITE_REPOSITORIES=        # 逗号分隔白名单 owner/repo
```

前端模板见 [frontend/.env.example](frontend/.env.example)：

```dotenv
BACKEND_INTERNAL_URL=http://127.0.0.1:38080
APP_ORIGIN=http://localhost:3000
CONTROL_SESSION_COOKIE=SESSION
```

### 5.2 Docker Compose 全栈一键启动

```bash
# 1. 生成双服务私有运行配置、静态 RabbitMQ definitions.json 与 DB 初始化脚本
python3 deploy/m1/bootstrap.py

# 2. 启动核心双服务栈（MySQL + Redis + RabbitMQ + Java Control Plane :38080 + Python Engine :38081）
docker compose -f deploy/docker-compose.yml up -d --build --wait

# 3. 可选叠加 Milvus v3 向量检索与 Arize Phoenix OTLP 链路追踪 UI (http://127.0.0.1:6006)
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.milvus.yml \
  -f deploy/docker-compose.observability.yml up -d

# 4. 启动 Next.js 16 工作台 (http://localhost:3000)
cd frontend && cp .env.example .env.local && corepack pnpm install --frozen-lockfile && corepack pnpm dev
```

### 5.3 本地自动化测试与 EvalOps 回归门禁

```bash
# 1. 跨语言契约一致性（Java 110 + Python 109）
mvn -f contracts/tests/java/pom.xml -B -ntp verify
PYTHONPATH=contracts/python uv run --project devpilot-agent-engine --locked --with pytest pytest contracts/tests/python -q

# 2. Java Control Plane 单元测试（20/20）
mvn -f devpilot-control-plane/pom.xml -B -ntp '-Dtest=!*IntegrationTest' test

# 3. Python Agent Engine 单元测试（62/62）+ Ruff 静态检查
PYTHONPATH=devpilot-agent-engine/src:contracts/python \
  uv run --project devpilot-agent-engine --locked --with pytest pytest \
  devpilot-agent-engine/tests/test_knowledge_upload.py \
  devpilot-agent-engine/tests/test_phase1_code_pr_agent.py \
  devpilot-agent-engine/tests/test_phase2_rag.py \
  devpilot-agent-engine/tests/test_phase2_context_memory.py \
  devpilot-agent-engine/tests/test_phase3_runtime.py \
  devpilot-agent-engine/tests/test_phase4_tracing_evals.py \
  devpilot-agent-engine/tests/test_phase5_resilience.py \
  devpilot-agent-engine/tests/test_perf_optimizations.py -q
uv run --project devpilot-agent-engine --locked --with ruff ruff check devpilot-agent-engine/src devpilot-agent-engine/tests

# 4. EvalOps 12 用例基准门禁（离线回归 / 真实模型 P3）
PYTHONPATH=devpilot-agent-engine/src:contracts/python \
  uv run --project devpilot-agent-engine --locked python -m devpilot_engine.evals.runner \
  --provider mock \
  --baseline devpilot-agent-engine/src/devpilot_engine/evals/datasets/devpilot_eval_v1_baseline.json \
  --fail-on-regression

# 5. Next.js 前端测试、类型检查与构建
cd frontend && corepack pnpm test && corepack pnpm typecheck && corepack pnpm lint && corepack pnpm build
```

---

## 6. 仓库目录结构与延伸文档

```text
DevPilot/
├── contracts/                  # 跨语言 v1 JSON Schema 契约及 Java/Python 一致性测试
├── devpilot-control-plane/     # Java 21 / Spring Boot 4.1 / MyBatis-Plus 控制面服务
├── devpilot-agent-engine/      # Python 3.13 / FastAPI / Agno 3.1 Agent 引擎、MCP、RAG 与 EvalOps
├── frontend/                   # Next.js 16 / React 19 / Vitest 实时工作台与治理中心
├── deploy/                     # Docker Compose 编排（核心栈 / Milvus v3 / Arize Phoenix）
├── tests/acceptance/           # 全栈端到端验收脚本（phase1~4）与阶梯压测脚本
├── docs/                       # 架构设计、API 契约、各阶段实机报告与演进日志（CHANGELOG.md）
├── backend/                    # [Legacy] 早期单体原型（保留 P0–P3 历史评测归档）
└── INTERVIEW_NOTES.md          # 系统设计深度解析与高频面试追问指南
```

- 演进日志：[docs/CHANGELOG.md](docs/CHANGELOG.md) · 本地开发指南：[docs/LOCAL_STARTUP.md](docs/LOCAL_STARTUP.md) · M6 配额与 Webhook 验收：[docs/architecture/execution/M6_ACCEPTANCE.md](docs/architecture/execution/M6_ACCEPTANCE.md)
