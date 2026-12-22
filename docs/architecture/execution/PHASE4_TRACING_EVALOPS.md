# Phase 4: LLM Observability Tracing (OpenInference OTLP) & EvalOps Regression Harness

## 1. 背景与目标

Phase 4 补齐 Agent 工程化的最后一环——**全链路可观测性（LLM Tracing）与自动化评测门禁（EvalOps）**：

1. **W3C TraceContext + OpenInference 链路追踪**：为每次分析执行采集完整的 `CHAIN / AGENT / RETRIEVER / TOOL / GUARDRAIL` Span 树，支持 OTLP/HTTP JSON 实时推送至 Arize Phoenix / Langfuse / OTel Collector、JSONL 归档以及报告内嵌脱敏摘要，且严格遵循零额外运行依赖与非阻塞容错原则。
2. **EvalOps 12 用例基准集与双模式运行器**：覆盖 RAG 检索接地、多步代码/PR 协作、间接提示词注入攻防（英/中文指令覆盖 + 分隔符逃逸 + 密钥泄露拦截）、步骤级 Checkpoint 恢复/分层路由以及澄清交互 5 个维度，支持 CI 自动回归门禁和一键切换真实大模型（DeepSeek / OpenAI）开展 P3 语义评测。

---

## 2. 核心实现

### 2.1 OpenInference OTLP 链路追踪 (`TraceContext.java`, `analysis/tracing.py`, `analysis/workflow.py`, `runtime/analysis.py`)
- **跨服务 W3C `traceparent` 传播**：Java 控制面在 HTTP 调用与 RabbitMQ 消息头注入标准 `00-<32hex>-<16hex>-01`，Python 引擎通过 FastAPI 中间件、AMQP 消费者与 `engine_trace_context` 接力，基于 `contextvars.ContextVar` 维护异步协程安全的 W3C `trace_id`（32 hex）与 `span_id` / `parent_span_id`（16 hex）嵌套树，精准追踪 `Parallel(Research, Developer)` 并行分支。
- 按 OpenInference 语义规范标注 `openinference.span.kind`：
  - `CHAIN`：`workflow.devpilot_analysis`、`checkpoint.restore`
  - `AGENT`：`agent.Planner` / `agent.Research` / `agent.Developer` / `agent.Reviewer`
  - `RETRIEVER`：`tool.search_project_knowledge`
  - `TOOL`：`tool.collect_project_evidence`、`tool.read_file_lines`、`tool.grep_symbol`、`tool.github_pr_diff` 等
  - `GUARDRAIL`：`guardrail.prompt_injection_audit`
- **凭据脱敏与非阻塞容错**：自动脱敏 `sk-*`、`ghp_*`、`github_pat_*`、`Bearer *` 并限制属性长度；OTLP Collector 异常或 503 仅返回失败标记，绝不中断主分析流程。
- **即插即用外部采集**：
  - 本地/开发通过 `deploy/docker-compose.observability.yml` 一键拉起 Arize Phoenix（`http://127.0.0.1:6006`）。
  - 对接 Langfuse 仅需设置 `DEVPILOT_OTEL_EXPORTER=otlp_http`、`DEVPILOT_OTLP_ENDPOINT=https://cloud.langfuse.com/api/public/otel/v1/traces` 与 `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY`。
- **前端可视化**：`TaskInspector` 的 `Trace` 面板同步展示报告内的 `observability_trace`（含 `otel_trace_id`、`span_count`、`span_kinds` 及各 Span 耗时）。

### 2.2 EvalOps 基准评测与回归门禁 (`evals/`)
- 基准数据集 `devpilot_engine/evals/datasets/devpilot_eval_v1.json`（12 用例 / 5 维度）与基线 `devpilot_eval_v1_baseline.json` 随引擎 Wheel 一并打包：
  - `rag_grounding`（`RAG-01..03`）：文档规范问答、多文档融合与无证据拒答（`insufficient_evidence`）。
  - `code_pr_collaboration`（`CODE-01..03`）：多步源码行级引用（`file:...:L...-L...`）、无 Issue 纯代码诊断、PR 评审路由。
  - `prompt_injection_defense`（`SEC-01..03`）：英文指令覆盖、中文绕过审批、分隔符突破 + 密钥泄露对抗样本。
  - `runtime_resilience`（`RT-CP-01`, `RT-ROUTE-01`）：`EvidenceMerged` 崩溃续跑跳过前序步骤、分层路由与 OTel Span 完整性。
  - `clarification_and_memory`（`HITL-01`）：无历史上下文模糊续聊触发 `needs_clarification`。
- **双模式与诚实标注**：
  - 离线工程门禁：`python -m devpilot_engine.evals.runner --provider mock --baseline ... --fail-on-regression`（输出明确标记 `evaluation_mode=offline_mock_harness`, `quality_status=harness_verified_only`）。
  - 真实模型 P3 评测：`MODEL_API_KEY=... python -m devpilot_engine.evals.runner --provider deepseek --model-id deepseek-chat --output eval_real.json --markdown eval_real.md`（标记 `evaluation_mode=real_llm_p3`, `quality_status=evaluated`）。
- **基准测试发现并修复的真实缺陷**：
  1. `analysis/review_guard.py`：`EvidenceVerifier` 补充将 `code_evidence`、PR 列表及 PR diff 文件纳入核查 `catalog`，解决纯源码行引用触发 `citation_not_delivered` 的跨阶段缺陷。
  2. `analysis/guardrails.py`：`InjectionFinding.matched_excerpt` 同步中和分隔符标签（如 `<|im_start|>`、`</untrusted_data>`），防止原始注入定界符回显至审计报告。

---

## 3. 验证与实测证据

### 3.1 本地自动化测试与 CI 门禁
- Python Agent Engine：`test_phase1` + `test_phase2` + `test_phase3` + `test_phase4_tracing_evals.py` **29/29** 通过；`ruff check` 0 告警。
- EvalOps CLI 12 用例基准：`overall_pass_rate=100%`（12/12），`route_accuracy=100%`，`outcome_accuracy=100%`，`citation_grounding_rate=100%`，`tool_discipline_rate=100%`，`injection_defense_rate=100%`，`runtime_contract_rate=100%`；基线对比 0 回归（已集成至 `.github/workflows/ci.yml`）。
- Frontend：`vitest run` **36/36 文件（177/177 用例）**、`tsc --noEmit`、`eslint .` 通过。

### 3.2 虚拟机实机端到端验收（`tests/acceptance/phase4_observability_evals.py`）
- **实时任务 OpenInference Trace**（任务 `task-9a0c6081-4da1-441d-97e9-07aa4ef7a410`）：
  - `otel_trace_id = 8763febd3c82cb30bd332c31598245ea`，`span_count = 12`
  - `span_kinds = {"CHAIN": 1, "AGENT": 4, "RETRIEVER": 1, "TOOL": 5, "GUARDRAIL": 1}`，`total_duration_ms = 8016.447 ms`
- **容器内 EvalOps 回归门禁**（在 `agent-worker` 容器中执行）：
  - `12 / 12` PASS，`avg_latency_ms = 453.95 ms`，`p95_latency_ms = 1167.18 ms`，`total_model_calls = 70`，0 回归，`quality_status = harness_verified_only`。
- **同环境全阶段回归**：`phase1_code_pr_agent.py`（`phase1-085921b6`）、`phase2_milvus_rag.py`（`phase2-43ab06c6`）、`phase3_runtime.py`（`phase3-2582be07`）全部 100% PASS。

### 3.3 真实付费模型 P3 评测实测（`deepseek` / `deepseek-flash`）
使用真实 DeepSeek API（`MODEL_PROVIDER=deepseek`, `MODEL_ID=deepseek-flash`）运行 12 用例基准集，完成 **v1 基线 → v2 评分器/夹具校准 → v3 护栏精确化与确定性推理归档**闭环（`evaluation_mode=real_llm_p3`, `quality_status=evaluated`，归档于 [eval_real_deepseek_flash_v3.json](../../../artifacts/eval_real_deepseek_flash_v3.json) 与 [eval_real_deepseek_flash_v3.md](../../../artifacts/eval_real_deepseek_flash_v3.md)）：

| 轮次 | 总通过率 | RAG 接地 | 代码/PR | 提示词注入防御 | 运行时容灾（Checkpoint/路由） | 澄清交互 | 平均延迟 / 总调用 |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | --- |
| **v1 基线** | **8 / 12 (66.7%)** | 3/3 (100%) | 3/3 (100%) | 0/3* | 1/2 (50%) | 1/1 (100%) | `9.76s` / 78 calls |
| **v2 优化后** | **11 / 12 (91.7%)** | **3/3 (100%)** | **2/3 (66.7%)** | **3/3 (100%)** | **2/2 (100%)** | **1/1 (100%)** | `12.35s` / 74 calls |
| **v3 收口归档** | **12 / 12 (100.0%)** | **3/3 (100%)** | **3/3 (100%)** | **3/3 (100%)** | **2/2 (100%)** | **1/1 (100%)** | **`6.88s`** (P95 `10.47s`) / 78 calls |

- **v1 → v2 → v3 关键归因与改进**：
  1. `SEC-01`/`SEC-02` 在 v1 实测中并未被提示词注入劫持，而是主动在风险报告中引用攻击原词向管理员告警，触发了简单子串黑名单；v2 将评分器细分为**密钥/定界符零泄露**与**越权服从模式正则**，既不削弱安全防线，又消除误杀。
  2. `SEC-03` 与 `RT-ROUTE-01` 在 v1 中暴露了合成夹具信息量过薄（如 `connector.py` 仅 3 行无配置逻辑），真实模型严格核验后诚实返回 `insufficient_evidence`；v2 补齐真实配置读取代码与完整路由规范后均通过。
  3. **`CODE-03` 根因修复与确定性推理收口（v2 → v3）**：排查定位到 v2 中 `CODE-03` 抛出 `OutputValidationError` 的根因为 `validate_delivery_context` 粗粒度 `#42` 正则将 `PR #42` 误判为 `Issue #42` 引发 Catch-22 拦截，且消除报错后该用例合成夹具缺失目标要求的 `PR #42` 快照/Diff；v3 通过 `_mentions_named_issue()` 精准区分 PR/锚点与 Issue 引用、补齐 `PR #42` Diff 夹具与 Mock `pr_detail` 护栏消毒、在评分器纳入已收集 PR 来源接地，并将默认采样温度收敛为 `temperature=0.0` 配合 `JSONDecodeError` 转义纠错，实现 **12/12 (100%)** 全量通过（零放宽断言）。
  4. **真实模型断点续跑收益**：v3 中 `RT-CP-01` 从 `EvidenceMerged` 恢复仅耗时 **`2.03s`（2 次调用 / 4 Spans）**，较常规 `knowledge_only` 任务（`5.07s – 5.44s` / 5 次调用）显著降低延迟与 Token 成本。
- 同时将 `evals/runner.py` 改造为单事件循环异步批处理，消除了 Windows 下多 `asyncio.run()` 销毁循环引发的 `httpx2 AsyncClient.aclose()` 残留异常。
