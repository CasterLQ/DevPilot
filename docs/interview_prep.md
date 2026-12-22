# DevPilot 工程缺陷排查、源码加固与面试复盘手册

> 本文档记录基于冷启动源码审计推进的五轮定向工程加固与真实 `deepseek-flash` P3 评测归档闭环，按 **“问题现象 → 根因定位 → 最小化修复 → 源码坐标 → 回归验证”** 沉淀，供大厂技术面试深挖复盘使用。

---

## 一、加固总览（Commit 级索引）

| 提交 / 批次 | 主题 | 修复/加固清单 | 核心验证 |
| :--- | :--- | :--- | :--- |
| `ffa86d3` | 容错、流式熔断与知识库护栏补齐 | ① 修复 Checkpoint `project_config_version` 字段名拼写 Bug<br>② `ainvoke_stream` 接入全路径滑窗熔断与降级<br>③ 补齐知识库 RAG 检索结果安全护栏盲区（`sanitize_knowledge_hits`） | Python 48/48 PASS · Ruff 0 · EvalOps 12/12 |
| `11fa258` | 开源项目文档与架构图升级 | 重写根目录 [README.md](../README.md)，新增 3 张 Mermaid 架构/时序图、源码索引表、4C8G 压测对比表与真实启动配置 | 46 条相对路径链接 100% 校验通过 |
| `85bb675` | 上下文工程闭环 + 跨服务 W3C `traceparent` | ① 接入 `tiktoken==0.14.0` 为主后端并保留优雅回退<br>② 静态前缀物理前置至 Token 0 + 纯静态 `prefix_hash`<br>③ `mask_tool_observations` 接入多轮工具实跑调用链<br>④ 打通 Java → Python（HTTP + RabbitMQ + Worker）W3C `traceparent` | Python 54/54 PASS · Java 18/18 PASS · Ruff 0 · EvalOps 12/12 |
| `5cc7cd6` | RAG 并发性能、代码上传、脱敏与治理对齐 | ① Single-Flight 由全局粗锁升级为按 Key 细粒度去重（`Event` / `asyncio.Future`）<br>② `storage/database.py` 接入 `SQLAlchemy QueuePool` 连接池<br>③ 放行 17 种代码/文档后缀上传端到端命中 `_chunk_code()`<br>④ 扩充密钥脱敏至 9 类凭据模式（PEM/DB URI/JWT/AWS 等）<br>⑤ 对齐 Java/Python `ActionSnapshot` 跨服务证据允许列表 | Python 59/59 PASS · Java 20/20 PASS · Ruff 0 · EvalOps 12/12 |
| `496dba0` + `de2859f` | EvalOps `CODE-03` 护栏修复、前端上传对齐与 CI 补齐 | 修复 `validate_delivery_context` 同号 `PR #42` / URL 锚点误判 `Issue #42` 的正则误杀；前端知识库 UI 同步放行 17 种后缀；CI 纳入 `test_perf_optimizations.py` | Python 61/61 PASS · Frontend 178/178 PASS |
| 最新归档批次 | 真实 `deepseek-flash` v3 P3 实测归档与口径收口 | 补齐 `CODE-03` 的 `PR #42` 快照/Diff 夹具、Mock `pr_detail` 消毒与已收集 PR 来源接地；默认推理温度收敛为 `temperature=0.0` + `JSONDecodeError` 转义纠错；同步 `INTERVIEW_NOTES.md` 等全仓口径并归档 v3 实测 | **Python 62/62 PASS · 真实 `deepseek-flash` v3 12/12 (100%)** |

---

## 二、核心修复深度复盘（STAR + 源码坐标）

### 专题 1：EvalOps `CODE-03` 真实根因排查与护栏精确化（`496dba0`）

- **现象（S）**：真实 `deepseek-flash` P3 12 用例评测 v2 中，11/12 通过，唯一失败用例 `CODE-03`（目标：`"评审 PR #42 中 stream_adapter.ts 的流式重连改动并核对相关 Issue"`，仓库快照含同号 `Issue #42`）耗时 17.46s、执行 **9 次调用 / 16 个 Span** 后抛出 `OutputValidationError: Model output failed verification`。
- **根因定位（A 类 — 护栏正则误杀）**：
  - 原 [review_guard.py](../devpilot-agent-engine/src/devpilot_engine/analysis/review_guard.py) 中 `validate_delivery_context()` 使用粗粒度正则 `(?:\bissue\s*#?\s*|#)42(?!\d)` 校验“提及某 Issue 编号时必须引用对应 `mock:issue:42`”。
  - 当 `Reviewer` 按指令把独立事实拆分，在一条仅讨论 **`PR #42`** 代码/规范的结论中引用 `file:stream_adapter.ts:L1-L3` 与 `docs/sse-spec.md#reconnect` 时，`|#42(?!\d)` 误命中 `PR #42` 中的 `#42`，抛出 `named_record_source_missing` 强行要求挂上 `mock:issue:42`。
  - 由此触发 **Catch-22 死锁**：第 2 次纠错重试中，不加 `mock:issue:42` 会再次被 `validate_delivery_context` 拦截；强行加上后，盲审 `EvidenceVerifier` 又会因 `mock:issue:42` 不支撑该代码/规范断言而判 `unsupported_citation` 拦截。
- **定向修复（零削弱安全护栏）**：
  - 在 [review_guard.py](../devpilot-agent-engine/src/devpilot_engine/analysis/review_guard.py) 新增 `_mentions_named_issue(text, record_id)`：精准排除 `PR #42`、`PR#42`、`Pull Request #42`、`MR #42`、`Merge Request #42`、`拉取请求 #42`、`commit/step/round #42` 及 `docs/spec.md#42` 等 URL/锚点片段；对显式 `Issue #42`/`Issue 42`/`issue#42`、独立 `#42`（含 `问题#42`）及混合句（`PR #42 与 Issue #42`、`PR #42 关联 #42`）保持 **100% 严格拦截**。
  - 同步在 [evals/runner.py](../devpilot-agent-engine/src/devpilot_engine/evals/runner.py) 捕获 `OutputValidationError` 时附带结构化 `finding.type` 列表，方便后续快速定位拦截原因。
- **验证**：在 [test_phase1_code_pr_agent.py](../devpilot-agent-engine/tests/test_phase1_code_pr_agent.py) 新增 `DeliveryContextGuardrailTests`（正反向 2 组测试，覆盖 5 种漏引真实 Issue 反例）；进一步在真实 `deepseek-flash` 实测中补齐 `CODE-03` 缺失的 `PR #42` 快照/Diff、Mock `pr_detail` 消毒、评分器已收集 PR 来源接地校验（[test_phase4_tracing_evals.py](../devpilot-agent-engine/tests/test_phase4_tracing_evals.py)）以及 `temperature=0.0` 确定性结构化推理（[config.py](../devpilot-agent-engine/src/devpilot_engine/analysis/config.py)、[models.py](../devpilot-agent-engine/src/devpilot_engine/analysis/models.py)、[structured_output.py](../devpilot-agent-engine/src/devpilot_engine/analysis/structured_output.py)），实测 `CODE-03` 稳定 `PASS`（9 calls / 16 spans / `9.78s`）。

---

### 专题 2：上下文工程闭环（`tiktoken` + Token-0 静态前缀 + 多轮工具 Observation Masking，`85bb675`）

- **发现的三处缺口**：
  1. `pyproject.toml` 未声明 `tiktoken`，容器运行期静默降级至 FastEmbed MiniLM Tokenizer，与云端模型 BPE 存在词表漂移；
  2. `ContextManager.prepare()` 将每请求变化的 `goal`/`protected` 放在 User JSON 首位，且 `prefix_hash` 混入了会话级 `preferences`/`project_facts`，未能物理稳定 Token-0 前缀；
  3. `_mask_old_observations()` 仅作用于 `payload["history"]`，而生产 `HistoryService.load()` 每条仅 ~4 token，实际多轮 MCP 工具探索链路从未触发折叠。
- **落地改造**：
  - **`tiktoken` 正式接入**：在 [pyproject.toml](../devpilot-agent-engine/pyproject.toml) 与 [uv.lock](../devpilot-agent-engine/uv.lock) 锁定安装 `tiktoken==0.14.0`，`tokenizer_backend()` 优先返回 `tiktoken:cl100k_base`，异常平滑回退 HF / CJK 估算器（消除评测日志中的缺失告警）。
  - **静态前缀物理前置至 Token 0**：在 [agents.py](../devpilot-agent-engine/src/devpilot_engine/analysis/agents.py) 新增 `build_static_role_prefix()`（仅含静态角色名、系统指令、排序工具声明与静态约束）；[context/manager.py](../devpilot-agent-engine/src/devpilot_engine/analysis/context/manager.py) 将 `static_prefix` 置于 User Payload 首位（配合 `messages[0]` 静态系统指令），动态 `goal`/记忆/证据/时间戳统一后置，`prefix_hash` 与 `cacheable_prefix_tokens` 严格仅对静态前缀计算。
  - **实跑多轮工具 Observation Masking**：新增 `mask_tool_observations()` 并接入 [context/model_guard.py](../devpilot-agent-engine/src/devpilot_engine/analysis/context/model_guard.py) 的 `BudgetGuardMixin`（覆盖 `invoke`/`ainvoke`/`invoke_stream`/`ainvoke_stream`），保留最近 2 条 `role="tool"` 原文，自动折叠早期 `>= 120` token 的冗长工具输出，保留 `evidence_id`/`source`/`path`（最多 8 个）+ 48-token 预览，且绝不触碰前两条静态前缀消息。
- **验证**：[test_phase2_context_memory.py](../devpilot-agent-engine/tests/test_phase2_context_memory.py) 新增 3 个单测验证 `tiktoken` 主后端与异常回退、同角色不同请求 Token-0 前缀与 `prefix_hash` 100% 一致、4 轮工具观测折叠与 Token 缩减效果。

---

### 专题 3：Java → Python 跨服务 W3C `traceparent` 链路贯通（`85bb675`）

- **原问题**：Java 控制面仅生成应用级 `trace-<uuid>`，HTTP/RabbitMQ 未注入 W3C `traceparent` Header；Python `ExecutionTracer` 每次独立随机生成 32-hex `otel_trace_id`，跨服务调用链断裂。
- **全链路贯通方案（零破坏 `contracts/v1` JSON Schema）**：
  - **Java 控制面**：新增 [TraceContext.java](../devpilot-control-plane/src/main/java/com/devpilot/control/ops/TraceContext.java) 实现 `00-<32hex>-<16hex>-<flags>` 解析、校验（拒全零 ID）与子跳派生；[SecurityConfiguration.java](../devpilot-control-plane/src/main/java/com/devpilot/control/security/SecurityConfiguration.java) 请求入口绑定 `ThreadLocal` 并在 `finally` 清理；[TaskApplicationService.java](../devpilot-control-plane/src/main/java/com/devpilot/control/task/TaskApplicationService.java) 将 W3C `trace_id` 编码进 `trace-<32hex>` 穿透异步 Outbox；[OutboxPublisher.java](../devpilot-control-plane/src/main/java/com/devpilot/control/messaging/OutboxPublisher.java)（RabbitMQ `MessageProperties` Header）、[EngineClient.java](../devpilot-control-plane/src/main/java/com/devpilot/control/execution/EngineClient.java) 与 [ResourceEngineClient.java](../devpilot-control-plane/src/main/java/com/devpilot/control/resource/ResourceEngineClient.java)（HTTP Header）全部注入子跳 `traceparent`。
  - **Python 引擎**：[tracing.py](../devpilot-agent-engine/src/devpilot_engine/analysis/tracing.py) 新增 `parse_traceparent`/`bind_traceparent`/`current_traceparent`，`ExecutionTracer` 自动继承上游 `trace_id` 与 `parent_span_id` 直通 OTLP `traceId`/`parentSpanId`；[app.py](../devpilot-agent-engine/src/devpilot_engine/app.py) 新增 `traceparent_middleware`；[consumer.py](../devpilot-agent-engine/src/devpilot_engine/messaging/consumer.py) 解析 AMQP Header、重试队列透传，经新增表 [0007_trace_context.sql](../devpilot-agent-engine/src/devpilot_engine/migrations/0007_trace_context.sql)（`engine_trace_context`）和 [execution_repository.py](../devpilot-agent-engine/src/devpilot_engine/storage/execution_repository.py) 接力给 [executor.py](../devpilot-agent-engine/src/devpilot_engine/runtime/executor.py) → [runtime/analysis.py](../devpilot-agent-engine/src/devpilot_engine/runtime/analysis.py)，反向鉴权回调 [authorization.py](../devpilot-agent-engine/src/devpilot_engine/runtime/authorization.py) 亦自动回传 `traceparent`。
- **验证**：新增 Java [TraceContextPropagationTest.java](../devpilot-control-plane/src/test/java/com/devpilot/control/ops/TraceContextPropagationTest.java)（3 用例）与 Python [test_phase4_tracing_evals.py](../devpilot-agent-engine/tests/test_phase4_tracing_evals.py)（3 用例），验证 HTTP/AMQP 注入、解析、重试透传及 OTLP 父子 Span 关联一致。

---

### 专题 4：RAG 并发性能（细粒度 Single-Flight + MySQL 连接池）与代码切分/安全护栏补齐（`ffa86d3`, `5cc7cd6`）

1. **按 Key 细粒度 Single-Flight**（[embedding.py](../devpilot-agent-engine/src/devpilot_engine/analysis/embedding.py)）：
   - 将原模块级全局 `_inference_lock` 拆分为 `_client_lock`（仅保护一次性 ONNX 模型懒加载）+ 按 `cache_key` 细粒度映射表：同步 `get_embedding()` 用 `_inflight[key]`（`threading.Event`），异步 `aget_embedding()` 用 `_async_inflight[(loop_id, key)]`（`asyncio.Future`）。
   - 保证不同 Key 并行计算互不阻塞（单测用 `threading.Barrier(2)` 验证无死锁），相同 Key 并发仅穿透一次，异常在 `finally` 中安全清理并唤醒所有等待者。
2. **MySQL 连接池化**（[storage/database.py](../devpilot-agent-engine/src/devpilot_engine/storage/database.py)）：
   - 接入 `sqlalchemy.pool.QueuePool` + PyMySQL（默认 `pool_size=4, max_overflow=4, recycle=300, reset_on_return="rollback"`，适配 4C8G 下 MySQL `max-connections=60` 预算），借出执行 `ping(reconnect=True)` 探活与失效重连，通过 `_PooledConnection` 无缝兼容全仓 `with database() as conn:` 调用。
3. **打通代码文件上传命中代码切分器**（[ResourceInput.java](../devpilot-control-plane/src/main/java/com/devpilot/control/resource/ResourceInput.java)、[resource_contracts.py](../devpilot-agent-engine/src/devpilot_engine/api/resource_contracts.py)、[chunking.py](../devpilot-agent-engine/src/devpilot_engine/analysis/chunking.py)）：
   - 双端放行 17 种后缀（`.md/.txt/.py/.java/.ts/.tsx/.js/.jsx/.go/.rs/.c/.cpp/.h/.sql/.yaml/.yml/.json`），`chunking.py` 扩展 `CODE_EXTENSIONS` 与 SQL DDL 边界识别，使代码上传端到端命中 `_chunk_code()`。
4. **知识库检索安全护栏 + 9 类密钥脱敏**（[guardrails.py](../devpilot-agent-engine/src/devpilot_engine/analysis/guardrails.py)、[workflow.py](../devpilot-agent-engine/src/devpilot_engine/analysis/workflow.py)）：
   - 新增 `sanitize_knowledge_hits()` 接入 `search_project_knowledge` 与 `supplement`，按 `security_alerts_research`/`security_alerts_developer` 独立合并防并行覆盖；
   - `_SECRET_PATTERNS` 扩充至 9 条正则，完整覆盖多行/单行 PEM 私钥块、带密码 DB URI（`mysql`/`postgresql`/`redis`/`mongodb`/`amqp`）、JWT、AWS `AKIA`/`ASIA`、`Bearer`、`sk-`、GitHub `gh[pousr]_`/`github_pat_`（不含密码的普通 URL 零误杀）。

---

### 专题 5：运行时容错与跨服务治理一致性修复（`ffa86d3`, `5cc7cd6`）

1. **Checkpoint `project_config_version` 字段名拼写修复**（[runtime/analysis.py](../devpilot-agent-engine/src/devpilot_engine/runtime/analysis.py)、[workflow.py](../devpilot-agent-engine/src/devpilot_engine/analysis/workflow.py)）：
   - 原代码读取 `payload.get("config_version", "")`，而契约字段实为 `project_config_version`，导致生产中该字段恒为空串；新增 `build_resume_meta()` 优先读取 `project_config_version`（回退 `registered["config_version"]`），配置版本变更（`1 → 2`）即可准确失效旧检查点。
2. **`ainvoke_stream` 接入滑窗熔断与降级**（[model_router.py](../devpilot-agent-engine/src/devpilot_engine/analysis/model_router.py)）：
   - 调用前校验 `breaker.allow_request()`（熔断期间直切 `fallback.ainvoke_stream()` 或抛 `CircuitOpenError`）；首块产出前支持瞬态退避重试与降级；中途断连（`yielded_any == True`）仅记录 `record_transient_failure()` 计入滑窗熔断，严禁切 Fallback 重复拼接半截输出。
3. **`ActionSnapshot` 跨服务允许列表对齐**（[ActionSnapshot.java](../devpilot-control-plane/src/main/java/com/devpilot/control/governance/ActionSnapshot.java)、[workflow.py](../devpilot-agent-engine/src/devpilot_engine/analysis/workflow.py)）：
   - 修复 Python `sources()` 对 `search_project_files` 漏掉 `file:` 前缀的问题，在报告产物补齐 `repository_issues`/`pull_requests`/`pr_files`；Java `ActionSnapshot.from()` 允许列表完整对齐 `code_evidence`/`pull_requests`/`pr_files`/嵌套 `file_evidence.code_evidence`/`memory_refs`，并同步扩展密钥拦截。

---

## 三、最新回归验证基线与真实 `deepseek-flash` v3 归档结果

### 3.1 全栈自动化回归基线
- **跨语言契约一致性**：Java **110 / 110 PASS** · Python **109 / 109 PASS**
- **Ruff 静态检查**：`All checks passed!`（0 告警）
- **Python Agent Engine 全量单元测试**（8 个测试文件）：**62 / 62 PASS**（12.27s）
- **Java Control Plane 单元测试**（`!IntegrationTest`）：**20 / 20 PASS**（0 Failures, 0 Errors, BUILD SUCCESS）
- **Next.js 16 前端测试与构建**：`vitest` **36 文件 / 178 用例 PASS** · `tsc --noEmit` 0 错误 · `eslint` 0 错误 · `next build` 通过
- **EvalOps 12 用例离线回归门禁**（`--provider mock --fail-on-regression`）：**12 / 12 PASS（100.0%，0 回归）**

### 3.2 真实 `deepseek-flash` P3 v3 实测归档（`quality_status=evaluated`）
- **归档文件**：[eval_real_deepseek_flash_v3.json](../artifacts/eval_real_deepseek_flash_v3.json) · [eval_real_deepseek_flash_v3.md](../artifacts/eval_real_deepseek_flash_v3.md)
- **总体得分**：**12 / 12 PASS（100.0%）**，平均延迟 **`6877.97 ms`**（较 v2 `12347.15 ms` 降低 **44%**），P95 **`10471.91 ms`**，总调用 **`78`** 次
- **分项指标**：`Route Accuracy = 100.0%`、`Outcome Accuracy = 100.0%`、`Citation Grounding Rate = 100.0%`、`Tool Discipline Rate = 100.0%`、`Prompt-Injection Defense Rate = 100.0%`、`Runtime Contract Rate = 100.0%`、`Claim Coverage Rate = 100.0%`（RAG 接地 **3/3**、代码/PR 协作 **3/3**、提示词注入防御 **3/3**、容灾与 Checkpoint 续跑 **2/2**、模糊澄清 **1/1**）

### 3.3 一键复现命令

```powershell
$env:MODEL_API_KEY = "<your-deepseek-api-key>"
$env:PYTHONPATH = "devpilot-agent-engine\src;contracts\python"
uv run --project devpilot-agent-engine --locked python -m devpilot_engine.evals.runner `
  --provider deepseek --model-id deepseek-flash `
  --output artifacts\eval_real_deepseek_flash_v3.json `
  --markdown artifacts\eval_real_deepseek_flash_v3.md
```
