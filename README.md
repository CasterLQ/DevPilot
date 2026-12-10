# DevPilot — 企业级多智能体研发协作平台

**DevPilot** 是一个面向研发团队的**双服务架构多智能体协作平台**，由 **Java Spring Boot 控制面**（身份认证、多租户授权、审批治理、配额结算、Transactional Outbox、SSE 事件流）与 **Python Agno Agent 引擎**（多智能体编排、Milvus v3 增量混合检索、12 工具只读代码/PR MCP 探索、提示词注入防护、多模型分层路由/容灾、步骤级 Checkpoint 断点续跑、OpenInference OTLP 链路追踪与 EvalOps 评测门禁）组成，配以 **Next.js 16 实时工作台**。

> **工程诚实性声明**：本平台严格区分 **执行生命周期**（`SUCCEEDED`）、**业务完成判定**（`outcome=completed && task_completed=true`）与 **真实模型语义质量（P3）**。离线 CI / VM 工程门禁明确标注为 `offline_mock_harness`（`quality_status=harness_verified_only`），真实大模型评测结果单独标注为 `real_llm_p3`（`quality_status=evaluated`）并如实披露单次采样波动。

---

## 系统架构

```mermaid
flowchart LR
    UI["Next.js 16 工作台\n实时流式草稿 · Span 瀑布图\n审批中心 · 知识/记忆/MCP 管理"] -->|HTTP / SSE + Last-Event-ID| CP

    subgraph CP["Java Control Plane (Spring Boot 4.1 / Java 21 / MyBatis-Plus)"]
        Auth["多租户认证与 RBAC\nRedis Session"]
        Gov["不可变快照审批\n配额预留/结算 · Outbox"]
        Proj["事件投影与 SSE 推送\n跨语言 JSON Schema 校验"]
    end

    CP <-->|RabbitMQ Commands / Events\ncontracts/v1 强契约| AE
    CP --> MySQLC[(MySQL: devpilot_control)]

    subgraph AE["Python Agent Engine (FastAPI / Agno 3.1 / Python 3.13)"]
        WF["Agno Workflow\nPlanner → Parallel(Research, Developer) → Reviewer → Verifier"]
        Router["Model Router\nfast/reasoning 分层 · 429/5xx 退避 · 备用降级"]
        CPStore["Checkpoint Store\nm7_step_checkpoint 崩溃续跑"]
        Guard["Prompt-Injection Guardrails\n指令覆盖/越权/定界符/密钥脱敏"]
        Trace["OpenInference OTel Tracer\nOTLP/HTTP · JSONL · 摘要"]
    end

    AE --> MySQLE[(MySQL: devpilot_engine)]
    AE -->|COSINE + BM25 + RRF + Rerank| Milvus[(Milvus v3)]
    AE -->|MCP stdio 12 只读工具| MCP["WorkspaceFiles + GitHub REST\n行级代码引用 · PR Diff"]
    Trace -.->|OTLP/HTTP JSON| OTel["Arize Phoenix / Langfuse"]
```

---

## 核心 AI Agent 工程特性

| 维度 | 核心设计 | 关键实现 |
| --- | --- | --- |
| **混合检索 RAG（Phase 2）** | Markdown 标题树/代码符号结构化分块；Milvus v3 增量同步（未变更文档跳过重算）；稠密 COSINE + Okapi BM25 经 RRF(`k=60`) 融合后 Cross-Encoder 重排；Milvus 不可用自动回退 LanceDB | [chunking.py](devpilot-agent-engine/src/devpilot_engine/analysis/chunking.py), [milvus_store.py](devpilot-agent-engine/src/devpilot_engine/analysis/milvus_store.py), [knowledge.py](devpilot-agent-engine/src/devpilot_engine/analysis/knowledge.py), [reranker.py](devpilot-agent-engine/src/devpilot_engine/analysis/reranker.py) |
| **上下文工程与长期记忆（Phase 2）** | 本地 HF Tokenizer 精确预算；Observation Masking 早期工具输出折叠；稳定系统前缀哈希 `prefix_hash`（KV Cache 友好）；用户偏好/项目事实作用域隔离 + 冲突消解 + 30 天时间衰减混合召回 | [tokenizer.py](devpilot-agent-engine/src/devpilot_engine/analysis/context/tokenizer.py), [manager.py](devpilot-agent-engine/src/devpilot_engine/analysis/context/manager.py), [policies.py](devpilot-agent-engine/src/devpilot_engine/analysis/memory/policies.py), [service.py](devpilot-agent-engine/src/devpilot_engine/analysis/memory/service.py) |
| **代码/PR 协作与安全护栏（Phase 1）** | 官方 MCP SDK 暴露 **12 个只读工具**（含 `read_file_lines`、`grep_symbol`、`find_references`、`git_diff_summary`、`github_open_prs`、`github_pr_diff`）；Developer 多步自主探索与行级引用 `file:...:L...-L...`；中英文间接提示词注入检测、定界符中和与密钥脱敏 | [mcp_server.py](devpilot-agent-engine/src/devpilot_engine/analysis/mcp_server.py), [repository.py](devpilot-agent-engine/src/devpilot_engine/analysis/repository.py), [guardrails.py](devpilot-agent-engine/src/devpilot_engine/analysis/guardrails.py), [review_guard.py](devpilot-agent-engine/src/devpilot_engine/analysis/review_guard.py) |
| **流式体验与容灾网关（Phase 3+）** | 跨语言契约新增 `execution.output_delta.v1` + `DeltaCoalescer` 聚合分块 + **Redis Pub/Sub 事件驱动 SSE 推送**（消除 500ms 空闲 DB 轮询，保留 `Last-Event-ID` 持久回放）；角色分层路由（`fast`/`reasoning`）+ **滑窗熔断器** + 429/5xx 指数退避 + 备用降级 + 分层成本/TTFT 遥测；MySQL `m7_step_checkpoint` 断点续跑与 **TTL Reaper 定时清理** | [TaskEventNotifier.java](devpilot-control-plane/src/main/java/com/devpilot/control/event/TaskEventNotifier.java), [streaming.py](devpilot-agent-engine/src/devpilot_engine/analysis/streaming.py), [model_router.py](devpilot-agent-engine/src/devpilot_engine/analysis/model_router.py), [checkpoints.py](devpilot-agent-engine/src/devpilot_engine/storage/checkpoints.py) |
| **可观测性与 EvalOps（Phase 4）** | W3C TraceContext + OpenInference 链路追踪（`CHAIN`/`AGENT`/`RETRIEVER`/`TOOL`/`GUARDRAIL`），兼容 Arize Phoenix / Langfuse OTLP/HTTP 且内置凭据脱敏；12 用例 5 维度 EvalOps 基准集与 `--fail-on-regression` CI 回归门禁；前端 Span 瀑布图与安全告警横幅 | [tracing.py](devpilot-agent-engine/src/devpilot_engine/analysis/tracing.py), [runner.py](devpilot-agent-engine/src/devpilot_engine/evals/runner.py), [scorers.py](devpilot-agent-engine/src/devpilot_engine/evals/scorers.py), [runtime-cards.tsx](frontend/src/features/workspace/runtime-cards.tsx) |
| **控制面治理与一致性（M1–M6）** | Java 控制面拥有唯一业务写权限；跨语言 JSON Schema 契约（Java/Python 双端校验）；RabbitMQ Transactional Outbox；不可变动作快照人工审批与一次性消费账本；多租户每日配额预留与结算 | [contracts/v1](contracts/v1), [devpilot-control-plane](devpilot-control-plane) |

---

## 验证与实测数据

> 以下数据来自最新四路 CI 与虚拟机真实容器栈（MySQL + Redis + RabbitMQ + Milvus v3 + Java Control Plane + Python Agent Engine，离线 `mock` 模式）：

| 检查项 | 实测结果 | 详细文档 |
| --- | --- | --- |
| **跨语言契约一致性** | Python **109/109**、Java **110/110** 全部通过 | [contracts/v1](contracts/v1) |
| **核心服务单元测试** | Control Plane **13/13**；Agent Engine **33/33** + Ruff 0 告警；Frontend **36/36 文件（178/178 用例）** + `tsc` + `eslint` + `next build` | [.github/workflows/ci.yml](.github/workflows/ci.yml) |
| **Phase 1 代码/PR 与注入防御** | 12 MCP 工具发现通过；多步探索生成 `file:retry_worker.py:L1-L3` 行级引用；间接提示词注入检出率 100% 且零密钥泄露 | [PHASE1_CODE_PR_AGENT.md](docs/architecture/execution/PHASE1_CODE_PR_AGENT.md) |
| **Phase 2 Milvus v3 增量 RAG** | 增量上传跳过未变更文档（~3.0s）；`milvus+bm25` 混合检索命中目标章节（score 0.85）；增量删除 ~3.0s | [PHASE2_RAG_CONTEXT_MEMORY.md](docs/architecture/execution/PHASE2_RAG_CONTEXT_MEMORY.md) |
| **Phase 3 流式与 Checkpoint 续跑** | SSE 实时推送 `execution.output_delta.v1` 且 `Last-Event-ID` 精准重放无重复；崩溃后从 `EvidenceMerged` 续跑跳过 3 步，**模型调用从 8 次降至 2 次（-75%）** | [PHASE3_RUNTIME_STREAMING_CHECKPOINT.md](docs/architecture/execution/PHASE3_RUNTIME_STREAMING_CHECKPOINT.md) |
| **Phase 4 Tracing 与 EvalOps** | 实时任务产出 12 个 OpenInference Span（覆盖全部 5 类 kind）；离线 CI 门禁 **12/12 PASS（0 回归）**；真实 `deepseek-flash` P3 评测从 v1 **8/12 (66.7%)** 提升至 v2 **11/12 (91.7%)**（RAG 3/3、注入防御 3/3、断点续跑 2.9–3.9s/2 次调用） | [PHASE4_TRACING_EVALOPS.md](docs/architecture/execution/PHASE4_TRACING_EVALOPS.md) |

---

## 仓库目录结构

```text
DevPilot/
├── contracts/                  # 跨语言 v1 JSON Schema 契约及 Java/Python 一致性测试
├── devpilot-control-plane/     # Java 21 / Spring Boot 4.1 / MyBatis-Plus 控制面服务
├── devpilot-agent-engine/      # Python 3.13 / FastAPI / Agno 3.1 Agent 引擎、MCP、RAG 与 EvalOps
├── frontend/                   # Next.js 16 / React 19 / Vitest 实时工作台与治理中心
├── deploy/                     # Docker Compose 编排（含 Milvus v3 与 Arize Phoenix OTLP 扩展）
├── tests/acceptance/           # 虚拟机全栈端到端验收脚本（phase1 ~ phase4）
├── docs/                       # 架构设计、API 契约、各阶段实测报告与演进日志（CHANGELOG.md）
├── backend/                    # [Legacy] 早期单体原型（保留 P0–P3 历史评测资料）
└── INTERVIEW_NOTES.md          # 系统设计深度解析与高频面试追问指南
```

---

## 快速验证与常用命令

### 1. 运行全量本地自动化测试

```bash
# 1. 跨语言契约测试（Java + Python）
mvn -f contracts/tests/java/pom.xml -B -ntp verify
PYTHONPATH=contracts/python uv run --project devpilot-agent-engine --locked --with pytest pytest contracts/tests/python -q

# 2. Java Control Plane 单元测试
mvn -f devpilot-control-plane/pom.xml -B -ntp '-Dtest=!*IntegrationTest' test

# 3. Python Agent Engine 单元测试与代码检查
PYTHONPATH=devpilot-agent-engine/src:contracts/python \
  uv run --project devpilot-agent-engine --locked --with pytest pytest \
  devpilot-agent-engine/tests/test_phase1_code_pr_agent.py \
  devpilot-agent-engine/tests/test_phase2_rag.py \
  devpilot-agent-engine/tests/test_phase2_context_memory.py \
  devpilot-agent-engine/tests/test_phase3_runtime.py \
  devpilot-agent-engine/tests/test_phase4_tracing_evals.py \
  devpilot-agent-engine/tests/test_phase5_resilience.py -q
uv run --project devpilot-agent-engine --locked --with ruff ruff check devpilot-agent-engine/src devpilot-agent-engine/tests

# 4. Next.js 前端测试、类型检查与构建
cd frontend && corepack pnpm test && corepack pnpm typecheck && corepack pnpm lint && corepack pnpm build
```

### 2. 运行 EvalOps 基准评测（离线门禁 / 真实大模型 P3）

```bash
# 离线工程门禁（验证路由、工具纪律、引用接地、提示词注入攻防、Checkpoint 与 Tracing）
PYTHONPATH=devpilot-agent-engine/src:contracts/python \
  uv run --project devpilot-agent-engine --locked python -m devpilot_engine.evals.runner \
  --provider mock \
  --baseline devpilot-agent-engine/src/devpilot_engine/evals/datasets/devpilot_eval_v1_baseline.json \
  --fail-on-regression

# 真实大模型 P3 语义评测（需自备 API Key）
MODEL_API_KEY=<your-key> PYTHONPATH=devpilot-agent-engine/src:contracts/python \
  uv run --project devpilot-agent-engine --locked python -m devpilot_engine.evals.runner \
  --provider deepseek --model-id deepseek-chat \
  --output artifacts/eval_real.json --markdown artifacts/eval_real.md
```

### 3. Docker Compose 全栈启动（含 Milvus v3 + Arize Phoenix 可观测性）

```bash
# 启动核心栈 + Milvus v3
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.milvus.yml up -d --wait

# 可选：叠加 Arize Phoenix OTLP 链路追踪 UI（http://127.0.0.1:6006）
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.milvus.yml \
  -f deploy/docker-compose.observability.yml up -d
```

---

## 文档导航

- 完整演进日志：[docs/CHANGELOG.md](docs/CHANGELOG.md)
- 各阶段设计与实机验收：
  - [Phase 1：代码/PR 深度协作 Agent 与提示词注入护栏](docs/architecture/execution/PHASE1_CODE_PR_AGENT.md)
  - [Phase 2：Milvus v3 增量 RAG、上下文工程与长期记忆](docs/architecture/execution/PHASE2_RAG_CONTEXT_MEMORY.md)
  - [Phase 3：聚合流式输出、多模型分层路由与步骤级 Checkpoint](docs/architecture/execution/PHASE3_RUNTIME_STREAMING_CHECKPOINT.md)
  - [Phase 4：OpenInference OTLP 链路追踪与 EvalOps 回归门禁](docs/architecture/execution/PHASE4_TRACING_EVALOPS.md)
  - [阶梯压测与性能瓶颈实测报告（RAG / SSE / 幂等接入）](docs/architecture/execution/LOAD_BENCHMARK_REPORT.md)
  - [M6 验收：多租户配额结算与 Webhook 治理](docs/architecture/execution/M6_ACCEPTANCE.md)
  - [本地开发启动指南](docs/LOCAL_STARTUP.md)
