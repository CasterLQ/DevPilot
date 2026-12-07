# Phase 2：Milvus 增量 RAG、上下文工程与长期记忆升级验收记录

日期：2026-12-07，分支：`feat/java-control-plane-python-engine`。

## 1. 升级范围

### 1.1 RAG：Milvus v3 增量向量库 + 结构化分块 + BM25/RRF + Cross-Encoder Reranker
- **结构化分块**（`devpilot-agent-engine/src/devpilot_engine/analysis/chunking.py`）：
  - Markdown 文档按 `#`/`##`/`###` 标题树切分并保留完整面包屑 `section_path`，保护 fenced code block（` ``` ` / `~~~`）不被误判为标题或截断。
  - 源码文件（`.py`/`.java`/`.ts`/`.tsx`/`.js`/`.go` 等）按顶层符号边界切分并保留起止行号。
- **Milvus v3 增量向量存储**（`devpilot-agent-engine/src/devpilot_engine/analysis/milvus_store.py`）：
  - 通过 Milvus REST v2 API 接入独立 `devpilot` 数据库与 `devpilot_knowledge_chunks` 集合（COSINE `AUTOINDEX`，`Strong` 一致性）。
  - 严格按 `project_scope`（`sha256([tenant_id, project_id])`）隔离读写与删除。
  - `sync_documents()` 按 `(source, content_hash)` 差量比对：未变更文档跳过向量化，新增/更新文档增量 Upsert，已删文档按条件精准删除。
  - `DEVPILOT_VECTOR_BACKEND=milvus|lancedb` 双后端兼容，无 Milvus 配置时回退本地 LanceDB。
- **混合检索与精排**（`knowledge.py` + `reranker.py`）：
  - 稠密召回（Milvus COSINE，不再查询期重算文档向量）+ Okapi BM25（`k1=1.5, b=0.75`，支持英文标识符与中文二元组）+ RRF（`k=60`）融合。
  - 内置基于 FastEmbed `TextCrossEncoder` 的进程内受控 ONNX Reranker（单线程、禁用 arena、进程锁，由 `DEVPILOT_RERANKER_ENABLED` 控制，异常时 fail-open 回退 RRF）。
- **Compose 覆盖配置**（`deploy/docker-compose.milvus.yml`）：将 `agent-engine`、`agent-worker`、`resource-worker` 接入外部 `milvus` 网络，并在 `/health/ready` 中纳入 Milvus 连通性检查。

### 1.2 上下文工程精细化（`analysis/context/`）
- **本地精准 Tokenizer**（`tokenizer.py`）：优先复用 `tiktoken` 或本地缓存 HuggingFace `tokenizer.json`，离线无缓存时使用 CJK 感知子词估算，并在 `ContextManifest` / `BudgetGuard` 中显式报告 `tokenizer_backend`。
- **分层压缩（Observation Masking + Token 预算摘录）**（`manager.py`）：
  - Tier 1：保留最近 2 轮历史原文，将更早的大段历史/工具输出折叠为结构化 `masked_observation`（保留 `source_run_id` 与 `source_refs`），并用查询锚定的 `excerpt_to_token_budget()` 替代原字符切片。
  - Tier 2/3：仅当 Tier 1 后仍超阈值时触发摘要与确定性优先级裁剪，始终保护 `protected` 目标与约束。
- **缓存友好型 Prefix 指标**：对 `preferences` / `project_facts` 按规范键排序，在 `ContextManifest` 记录 `tokens_before_compression`、`compression_saved_tokens`、`masked_observations`、`cacheable_prefix_tokens`、`prefix_hash`。

### 1.3 长期记忆升级（`analysis/memory/`）
- **扩展安全规则与防误抓**（`policies.py`）：支持 `output_format`、`language`、`framework`、`database`、`vector_store` 声明捕获，明确拦截否定句、疑问句与敏感凭据。
- **跨键别名与语义冲突合并**（`resolve_memory_conflicts`）：同键、别名组（如 `vector_db` ↔ `vector_store`）或高语义相似度（`>= 0.82`）且值变化时自动归并到原键并递增版本，避免矛盾事实堆积。
- **混合语义 + 词面 + 时间衰减召回**（`service.py`）：保留 `output_format` / `language` 确定性置顶，对其余全部同作用域记忆采用 `0.65 * semantic + 0.25 * lexical + 0.10 * recency_decay`（30 天半衰期）打分，去除旧版 10 条截断与额外 LLM 召回开销，并保留召回后一致性复读。

## 2. 实际验证结果

### 2.1 本地单元测试与静态检查
- `pytest devpilot-agent-engine/tests/test_knowledge_upload.py devpilot-agent-engine/tests/test_phase2_rag.py devpilot-agent-engine/tests/test_phase2_context_memory.py`：**13/13 通过**
- `ruff check devpilot-agent-engine/src devpilot-agent-engine/tests`：**通过（0 错误）**

### 2.2 虚拟机真实 Milvus v3.0.2 端到端实测
- 环境：隔离虚拟机 `devpilot-m1-20261116`（10 个正式容器全部 `Healthy`），连接真实 `milvusdb/milvus:v3.0.2`（独立库 `devpilot`），执行脚本 `tests/acceptance/phase2_milvus_rag.py`（模型仍为显式 mock，无付费调用或真实 GitHub 写入）。
- 实测关键指标（隔离项目 `phase2-cd5d748c`，结束后已清理 Milvus 数据并停用项目）：

| 验证项 | 实测结果 |
|---|---|
| 引擎就绪检查 | `/health/ready` 返回 `status=UP, vector_backend=milvus` |
| 增量上传（Doc A → Doc B） | Doc A 发布 **3.10s**；Doc B 发布 **3.05s**，`sync_stats={embedded_docs: 1, skipped_docs: 2, deleted_docs: 0, upserted_chunks: 2}`，未变更文档零重算 |
| 结构分块与租户隔离 | Milvus `devpilot.devpilot_knowledge_chunks` 写入 5 块，含 `Reliability Guide > Retry Strategy`、`Vector Architecture > Milvus Incremental Sync`；异作用域查询返回 0 |
| 混合检索 | `POST /api/v1/knowledge/search` 返回 `vector-arch.md`，`retrieval_method=milvus+bm25`，`dense_score=0.497`，`lexical_score=0.85` |
| 增量删除 | 删除 `reliability-guide.md` 发布耗时 **3.07s**，Milvus 中立即清除且检索返回 0 命中，其余文档保留 |
| 端到端任务闭环 | `task-8bb77ca9-55e9-4a4a-9e22-ba36812e826e` 达到 `SUCCEEDED / completed / task_completed=true`，报告引用 `vector-arch.md`；`ContextManifest` 自动加载本地 `hf_tokenizer`，输出 `prefix_hash=43e6df1fb24e2fb7`、`cacheable_prefix_tokens=77` |
