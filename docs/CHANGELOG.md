# DevPilot 演进与交付日志（Changelog）

本文件归档 DevPilot 从早期单体原型（`backend/`，P0–P4）演进至双服务生产架构（`devpilot-control-plane` + `devpilot-agent-engine` + `frontend`，M1–M6 及 Phase 0–4）的完整历史记录。

---

## 2026-12：AI Agent 工程化升级（Phase 0 – Phase 4 + 生产高并发加固）

- **生产高并发与长稳运行加固（SSE Pub/Sub + 滑窗熔断器 + Checkpoint Reaper）**
  - Java 控制面新增 `TaskEventNotifier`（Redis Pub/Sub 通道 `devpilot:task-events:v1` + 进程内快速唤醒），消除 `TaskStreamController` 500ms 空闲 MySQL 轮询，保留 5s 心跳与 `Last-Event-ID` 持久回放兜底（单测增至 13/13）。
  - Python `model_router.py` 新增线程安全滑窗熔断器 `ModelCircuitBreaker`（`CLOSED` / `OPEN` / `HALF_OPEN`，熔断期间直切备用模型或快速抛 `CircuitOpenError`）与按层 Token 成本估算 `estimated_cost_usd`。
  - `storage/checkpoints.py` 与 `worker.py --role reap` 新增分批 `prune_expired_checkpoints`（默认清理已完成超 24h 及过期超 7 天的检查点，已在虚拟机实测 `REAPER_DELETED=1, REMAINING=0`）。
- **Phase 4 — OpenInference OTLP 链路追踪与 EvalOps 回归门禁**（[PHASE4_TRACING_EVALOPS.md](architecture/execution/PHASE4_TRACING_EVALOPS.md)）
  - 实现 W3C TraceContext + OpenInference 链路追踪（`CHAIN` / `AGENT` / `RETRIEVER` / `TOOL` / `GUARDRAIL`），支持 OTLP/HTTP JSON（直连 Arize Phoenix / Langfuse）、JSONL 归档与报告内嵌脱敏摘要，并内置 `sk-*` / `ghp_*` / `Bearer *` 凭据脱敏。
  - 构建 12 用例 / 5 维度 EvalOps 基准集（RAG 接地、代码/PR 协作、间接提示词注入攻防、Checkpoint/分层路由容灾、模糊澄清）及 `--fail-on-regression` CI 门禁。
  - 基准测试顺带发现并修复了 `EvidenceVerifier` 缺失 `code_evidence`/PR diff 目录及 `guardrails` 审计摘要分隔符中和两处缺陷。
  - 前端工作台新增 Span 耗时瀑布图、多模型路由与 Checkpoint 恢复卡片、提示词注入安全告警横幅。
- **Phase 3 — 聚合流式输出、多模型分层路由/容灾与步骤级 Checkpoint**（[PHASE3_RUNTIME_STREAMING_CHECKPOINT.md](architecture/execution/PHASE3_RUNTIME_STREAMING_CHECKPOINT.md)）
  - 跨语言 v1 契约新增 `execution.output_delta.v1`（Python 109/109、Java 110/110 一致性测试通过），引入 `DeltaCoalescer` 聚合分块与前端工作台实时 Markdown 草稿渲染。
  - 实现角色分层模型路由（`fast` / `reasoning`）、429/5xx 指数退避重试（尊重 `Retry-After`）、主备模型自动故障转移及 TTFT 遥测。
  - 新增引擎 MySQL Schema v6（`m7_step_checkpoint`）与租约围栏 Checkpoint 存储，实测崩溃续跑从 `EvidenceMerged` 跳过 `Planner`/`Research`/`Developer`，准入模型调用次数从 8 次降至 2 次（减少 75%）。
- **Phase 1 — 深度代码/PR 协作 Agent 与提示词注入防护**（[PHASE1_CODE_PR_AGENT.md](architecture/execution/PHASE1_CODE_PR_AGENT.md)）
  - 只读 MCP 工具扩展至 12 个（新增 `read_file_lines`、`grep_symbol`、`find_references`、`git_diff_summary`、`github_open_prs`、`github_pr_diff`），支持 Developer Agent 多步自主探索与行级引用 `file:...:L...-L...`。
  - 新增 `guardrails.py` 间接提示词注入检测、定界符中和与密钥脱敏，产出结构化 `security_audit`。
- **Phase 2 — Milvus v3 增量 RAG、上下文工程与长期记忆升级**（[PHASE2_RAG_CONTEXT_MEMORY.md](architecture/execution/PHASE2_RAG_CONTEXT_MEMORY.md)）
  - 引入 Markdown 标题树/代码符号结构化分块、Milvus v3 增量同步（REST v2，Strong 一致性）、Okapi BM25 + RRF(k=60) + Cross-Encoder 重排与 LanceDB 降级回退。
  - 上下文管理接入本地 HF Tokenizer 精确估算、Observation Masking 工具观察折叠与前缀缓存哈希 `prefix_hash`；长期记忆升级冲突消解与语义+词面+30 天时间衰减混合召回。
- **Phase 0 — 工程基线清理与四路 CI**
  - 前端测试全量迁至 `/api/v1` 并清理废弃旧测试，建立覆盖 Contracts（Java + Python）、Control Plane、Agent Engine 与 Frontend 的 GitHub Actions CI（[ci.yml](../.github/workflows/ci.yml)）。

---

## 2026-11：双服务控制面迁移与治理闭环（M1 – M6 / MyBatis-Plus）

- **2026-11-17 迁移后最终联调**：11 组真实浏览器检查覆盖登录、3MiB 知识上传检索、记忆版本、任务/报告/刷新、取消、删除和退出失效（[FINAL_INTEGRATION_20261117.md](architecture/execution/FINAL_INTEGRATION_20261117.md)）。
- **2026-11-17 Java 数据访问迁入 MyBatis-Plus 3.5.18**：原 22 个类的 163 处业务访问全部迁入 Mapper，生产业务 `JdbcTemplate` 清零（[第一阶段](architecture/execution/MYBATIS_PHASE1_20261117.md) / [第二阶段](architecture/execution/MYBATIS_PHASE2_20261117.md)）。
- **2026-11-16 M6 后端交付**：tenant/project 配额预留与持久结算、GitHub Webhook 验签去重/可信映射、作用域诊断（[M6_ACCEPTANCE.md](architecture/execution/M6_ACCEPTANCE.md)）。

---

## 2026-11 早期：单体原型基线（`backend/`，P0 – P4）

- **P0 – P1**：Agno + AgentOS 单体研发分析 MVP，验证记忆作用域、上下文预算、6 个只读 MCP 工具、并行分支与业务 SSE（[P1_ACCEPTANCE.md](../backend/docs/P1_ACCEPTANCE.md)）。
- **P2**：不可变动作快照、持久人工审批、受控 GitHub writer MCP 与 13 场景崩溃恢复矩阵（[P2_ACCEPTANCE.md](../backend/docs/P2_ACCEPTANCE.md)）。
- **P3**：36 用例固定语义评估协议、108 次真实模型基线运行与 1,139 项人工签注，首检 Hit@5 从 75% 提升至 91.67%；冻结语义质量门槛未通过（[P33_EXECUTION.md](../backend/docs/P33_EXECUTION.md)）。
- **P4**：Next.js 控制台工作台、任务/审批中心及资源浏览器适配。
