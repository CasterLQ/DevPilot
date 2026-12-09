# Phase 3: Agent Runtime Streaming, Tiered Model Routing & Step-Level Checkpoints

## 1. 背景与目标

在完成 Phase 0（基线与 CI）、Phase 2（Milvus v3 增量 RAG / Context Engineering / 长期记忆）和 Phase 1（12 工具代码与 PR 深度协作 Agent + 提示词注入防护）后，Phase 3 聚焦于生产级 **Agent Runtime 执行体验与容错成本控制**：

1. **端到端聚合流式输出（Coalesced Output Delta Streaming）**：避免按单个 token 写库导致的 MySQL 写放大，同时提供前端工作台实时流式草稿渲染与 `Last-Event-ID` 断线无重复续传。
2. **多模型分层路由与容灾网关（Tiered Model Router & Resilience Gateway）**：按 Agent 角色将轻量任务（`Planner` / `MemoryCapture` / `ContextSummary` / `ToolCompression`）与深度推理任务（`Research` / `Developer` / `Reviewer` / `EvidenceVerifier`）分层调度；对瞬态错误（429 / 5xx / 超时）执行带 `Retry-After` 的有界指数退避重试，并在主模型重试耗尽后自动切换至备用模型；记录全链路 TTFT 与路由遥测。
3. **步骤级 Checkpoint 持久化与崩溃续跑（Step-Level Checkpoint & Resume）**：在 `devpilot_engine` MySQL 持久化 `Planner`（Step 1）与 `EvidenceMerged`（Step 2）检查点，在任务崩溃（`FAILED` / `LOST`）重试时精准复用已完成的规划与证据收集步骤，不重复消耗 LLM Token 与工具调用，且严格遵循多租户、配置版本、知识库版本与记忆指纹隔离边界。

---

## 2. 架构与核心实现

### 2.1 跨语言契约扩展 (`contracts/v1`)
- 在 `contracts/v1/execution-event.schema.json` 新增 `execution.output_delta.v1` 事件类型：
  - `stage`（`id`）、`delta`（`1..4096` 字符非控制文本）、`chunk_index`（非负整数）、`is_final`（布尔值），严格 `additionalProperties: false`。
  - 新增规范示例 `contracts/v1/examples/execution-output-delta.json` 与 4 组正反向契约用例（`contracts/v1/cases.json`）。
- Java 控制面 (`TaskProjectionService`) 无需破坏性变更：自动校验 `execution.output_delta.v1`、写入 `execution_event` / `task_event` 且不改变任务生命周期，并通过 `TaskStreamController` SSE 实时推送与 `Last-Event-ID` 增量重放。

### 2.2 多模型分层路由与容灾 (`analysis/model_router.py`, `analysis/models.py`, `analysis/config.py`)
- **角色分层**：
  - `fast` 层：`Planner`, `MemoryCapture`, `MemorySearch`, `ContextSummary`, `ToolCompression`（可通过 `MODEL_FAST_PROVIDER` / `MODEL_FAST_ID` / `MODEL_FAST_BASE_URL` / `MODEL_FAST_API_KEY` 单独配置，未配置时平滑回退到主模型）。
  - `reasoning` 层：`Research`, `Developer`, `Reviewer`, `EvidenceVerifier`。
- **瞬态容错与故障转移**：
  - 仅对瞬态网络/超时/HTTP `{408, 409, 429, 500, 502, 503, 504}` 执行有界指数退避（优先尊重 `Retry-After`）；对 `400/401/403/404/422`、`ContextBudgetExceeded`、`CallBudgetExceeded` 等不可重试错误立即失败，不触发重试与降级。
  - 主模型瞬态重试耗尽且配置了 `MODEL_FALLBACK_PROVIDER` / `MODEL_FALLBACK_ID` 时，自动切换备用模型并标记 `fallback_used: true`。
- **可观测遥测**：每次模型调用记录 `role`、`tier`、`model_id`、`provider`、`retries`、`fallback_used`、`ttft_ms`、`total_ms`，最终汇总输出到报告字段 `model_routing`。

### 2.3 步骤级 Checkpoint 持久化与安全隔离 (`migrations/0006_checkpoints.sql`, `storage/checkpoints.py`, `analysis/workflow.py`)
- 新增引擎表 `m7_step_checkpoint`（Schema v6），通过 `MySqlCheckpointStore` 在有效租约（`guard.check()`）下写入。
- **恢复资格强校验**：
  - `resume_key = sha256([tenant_id, project_id, user_id, session_id, goal, config_version, knowledge_version, repository_ref])`。
  - 查询时联合 `execution_job` 仅允许从同租户/同用户/同项目/同会话、相同 `resume_key` 与 `memory_fingerprint` 且状态为 `FAILED` 或 `LOST` 的历史执行恢复；已 `SUCCEEDED` 执行绝不会被误复用，任何知识库版本或记忆变更均自动失效检查点。
- **工作流跳过执行**：
  - 在 `TaskRouter` 增加 `ResumedPath` 分支；若从 `EvidenceMerged`（Step 2）恢复，直接跳过 `Planner`、`Research` 与 `Developer`，进入 `Reviewer` 与 `Finalize`，并在报告中记录 `checkpoint_recovery`（含 `resumed`, `source_execution_id`, `from_step`, `skipped_steps`）及发射 `Checkpoint` 阶段事件。

### 2.4 聚合流式输出与前端实时渲染 (`analysis/streaming.py`, `frontend/`)
- **`DeltaCoalescer`**：按字符阈值（默认 `120` 字符，上限 `4096`）或刷新窗口（默认 `150ms`）聚合模型增量文本，且保留非空尾字符直至 `flush(is_final=True)`，确保最后一条契约事件必然携带 `is_final: true` 且非空。
- **前端实时草稿**：
  - `frontend/src/services/events.ts` 映射 `execution.output_delta.v1` 并提供 `assembleStreamedOutput` 按 `sequence`/`chunk_index` 去重拼接。
  - `useTaskStream` 实时暴露 `streamingText`，`ChatThread` 在任务执行期间展示实时 Markdown 草稿（`data-testid="streaming-draft"`），收到权威最终报告后自动切换为结构化结果；`TaskInspector` 的 `Context` 面板同步展示 `model_routing` 与 `checkpoint_recovery`。

---

## 3. 验证与实测证据

### 3.1 本地自动化测试
- **跨语言契约一致性**：Python `contracts/tests/python` **109/109** 通过；Java `contracts/tests/java` **110/110** 通过。
- **Java Control Plane**：`mvn -f devpilot-control-plane/pom.xml -Dtest='!*IntegrationTest' test` **11/11** 通过。
- **Python Agent Engine**：`test_phase1_code_pr_agent.py` + `test_phase2_rag.py` + `test_phase2_context_memory.py` + `test_phase3_runtime.py` **25/25** 通过；`ruff check` 0 告警。
- **Next.js Frontend**：`vitest run` **36/36 文件（177/177 用例）**、`tsc --noEmit`、`eslint .` 全部通过。

### 3.2 虚拟机实机端到端验收（`tests/acceptance/phase3_runtime.py`）
在虚拟机真实容器栈（MySQL + Redis + RabbitMQ + Milvus v3 + Java Control Plane + Python Agent Engine，离线 `mock` 模型模式）实测结果（项目 `phase3-7d607050`）：
- **Schema 自动迁移**：`devpilot_engine.engine_schema_version = 6`（`m7_step_checkpoint` 自动就绪）。
- **SSE 实时增量流与断点重放**：
  - 任务 `task-17d63b10-b30f-4627-804c-d135427a5d95` 通过 SSE 实时输出 **2 个聚合 `execution.output_delta.v1` 分块**（共 `214` 字符，`chunk_index = [0, 1]`，末块 `is_final = true`）。
  - 携带首块 `Last-Event-ID` 重新订阅 SSE，精准重放后续 **3 条严格递增序号帧**，无重复帧。
- **多模型分层路由遥测**：`model_routing.tiers = {"fast": 1, "reasoning": 6}`，`avg_ttft_ms = 0.81 ms`（离线 mock），总准入模型调用 `8` 次，保存检查点 `Planner (1)` 与 `EvidenceMerged (2)`。
- **崩溃断点续跑实测**：
  - 将 `execution-e84099e1-f077-4945-a4a7-3ca355d2a3e7` 标记为 `FAILED` 模拟 Worker 崩溃后，同会话重试任务 `task-f9648a02-e87c-480a-9193-9d344225f14b` 自动从 `EvidenceMerged` 恢复，跳过 `["Planner", "Research", "Developer"]`。
  - 准入模型调用次数从 **`8` 次降至 `2` 次（减少 75%）**，任务正常完成（`outcome=completed`, `task_completed=true`）并产出完整流式分块与报告。
- **回归验收**：同环境复测 `tests/acceptance/phase1_code_pr_agent.py`（`phase1-42299741`）与 `tests/acceptance/phase2_milvus_rag.py`（`phase2-834363cc`）均 100% PASS。

> 注：本次实机验收使用离线 `mock` 模型验证协议、流式通道、路由容灾与检查点恢复等工程机制，不等同于真实付费大模型的 P3 语义质量评估（后者将在 Phase 4 的 Tracing + EvalOps 阶段用真实模型评测集验证）。
