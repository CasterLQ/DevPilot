# DevPilot 阶梯压测与性能瓶颈实测报告

- **压测批次**：`bench-ff2c9d4e`（2026-12-10 UTC）
- **原始数据存档**：`artifacts/load_benchmark_20261210.json`
- **复现脚本**：[tests/acceptance/load_benchmark.py](../../../tests/acceptance/load_benchmark.py)
- **测试边界声明**：本次压测在虚拟机真实全栈容器（Java Control Plane + MySQL 8 + Redis + RabbitMQ + Milvus v3 + Python Agent Engine）上使用**离线 `mock` 模型**执行，旨在衡量平台自身吞吐、延迟、并发护栏与瓶颈拐点，**不混入第三方大模型 API 推理耗时与上游限流**。

---

## 1. 测试环境与资源配置

- **宿主机虚拟机**：`4 vCPU` / `7,893 MiB RAM`（同机并存 DevPilot 10 容器 + Milvus v3 3 容器 + 其他常驻服务）
- **关键容器资源上限与基线水位**：
  - `control-plane-1`（Java 21 / Spring Boot 4.1）：限额 `768 MiB`（HikariCP `maximum-pool-size=10`，SSE `Semaphore(64)`），基线 `0.24% CPU / 333.9 MiB`
  - `agent-engine-1`（FastAPI + FastEmbed ONNX）：限额 `1.5 GiB`，基线 `10.47% CPU / 660.3 MiB`
  - `agent-worker-1`（单副本串行 Worker）：限额 `2 CPU / 2.5 GiB`，基线 `8.21% CPU / 967.3 MiB`
  - `mysql-1`：限额 `1 GiB / max-connections=60`，基线 `5.28% CPU / 316.7 MiB`
  - `milvus-standalone`（v3.0.2）：基线 `2.28% CPU / 184.7 MiB`

---

## 2. 实测结果汇总

### 2.1 Suite 1：Milvus v3 + Okapi BM25 混合检索阶梯压测（`POST /api/v1/knowledge/search`）

每档持续 15s，轮询 6 组中英文技术查询（预热 3 次确保 ONNX 常驻内存）：

| 并发数 | 总请求 | 吞吐 (QPS) | P50 (ms) | P95 (ms) | P99 (ms) | 错误率 | Milvus 命中率 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **5** | 71 | **4.56** | 1,048.6 | 1,387.5 | 1,743.8 | **0.0%** | 100% |
| **10** | 77 | **4.79** | 2,053.2 | 2,524.8 | 3,140.6 | **0.0%** | 100% |
| **20** | 79 | **4.71** | 4,007.5 | 5,511.8 | 5,810.6 | **0.0%** | 100% |

- **峰值水位（`c=20`）**：`agent-engine-1` CPU 打满至 **`318.12%`**（4 核中占满 3.18 核），内存稳定 `609.3 MiB`；同期 `milvus-standalone` CPU 仅 **`2.02%`**，`control-plane-1` CPU 仅 **`3.91%`**，`mysql-1` CPU `20.25%`。
- **拐点与瓶颈定位**：
  - 单实例在 `c=5` 时已触及吞吐平台（~4.7 QPS），继续加压至 `c=10/20` 延迟严格线性翻倍（`1.05s → 2.05s → 4.01s`），但全程 **0 错误、0 超时**。
  - **真实瓶颈完全在进程内 CPU ONNX Embedding 推理**（单次 query 嵌入约 210ms CPU），而非 Milvus 检索（2% CPU）或 Java 控制面（3.9% CPU）。
- **对应扩容方案**：将 FastEmbed Embedding 拆为独立多进程/GPU 推理服务 + 对高频 query 向量加 Redis 短 TTL LRU 缓存，同时横向扩容 `agent-engine` 副本即可线性提升检索 QPS。

---

### 2.2 Suite 2：Redis Pub/Sub 事件驱动 SSE 推送延迟与 64 路饱和保护

1. **端到端实时事件推送延迟**（5 次实时任务，共采集 **125 条**非首包事件，度量从 Python 引擎写入 `event.occurred_at` → `engine_event` → `agent-publisher` → RabbitMQ → Java `TaskProjectionService` → Redis Pub/Sub → SSE 客户端收帧的全链路延迟）：
   - 全量事件（125 条）：**P50 = `158.17 ms`** · **P95 = `253.87 ms`** · **P99 = `280.64 ms`** · Max = `284.13 ms`
   - 聚合流式 `execution.output_delta.v1`（20 条）：**P50 = `184.54 ms`** · **P95 = `253.79 ms`** · **P99 = `280.64 ms`**
   - **延迟分解**：当前全链路主要耗时来自 `agent-publisher-1` 的 `200ms` 定时扫表间隔（`time.sleep(0.2)`），平均等待 ~100ms；消息入 RabbitMQ 经 Java 事务提交并触发 Redis Pub/Sub 唤醒 SSE 仅占数十毫秒，显著消除了旧版控制面 500ms 轮询延迟与空闲 DB 扫表开销。

2. **64 路并发 SSE 饱和测试与压测发现的真实缺陷**：
   - 同时建立 64 路并发 SSE 长连接并叠加 5 路超限探针：成功保持 **60 路** `200 OK`（其余 4 个名额被前序任务刚关闭尚未完全回收的流占用，即触及 `Semaphore(64)` 上限），超限请求均被拦截且**无崩溃、无连接泄漏**，释放连接后探针立刻恢复 **`200 OK`**。
   - **压测捕获的真实缺陷**：超限后 `TaskStreamController` 正确抛出 `ApiException(429, "STREAM_LIMIT")`，但由于流端点声明了 `produces = TEXT_EVENT_STREAM_VALUE` 且客户端请求头为 `Accept: text/event-stream`，`ApiErrors` 返回 JSON Map 时未显式强制 `MediaType.APPLICATION_JSON`，触发 Spring MVC 内容协商失败（406）转发至 `/error`，在 `ERROR` 分发阶段被 Spring Security 转为 `401 UNAUTHENTICATED`。**修复方案**：在 `ApiErrors.response()` 显式 `.contentType(MediaType.APPLICATION_JSON)`（或在 `SecurityConfiguration` 放行 `/error` 并确保错误响应强制 JSON）。

---

### 2.3 Suite 3：任务接入阶梯压测、20 路幂等撞库与单 Worker 异步排空

1. **20 路并发同 `Idempotency-Key` 幂等撞库**（`POST /api/v1/tasks`）：
   - 20/20 返回成功（`202/200`），**仅创建 `1` 条唯一 `task_id`**（`zero_duplicates = true`）；
   - 吞吐 **`393.29 QPS`** · **P50 = `27.00 ms`** · **P95 = `35.37 ms`** · **P99 = `35.86 ms`**。

2. **唯一任务阶梯接入**（Java 控制面写 MySQL + Outbox，返回 `202 Accepted`）：

| 并发数 | 请求数 | HTTP 202 | 吞吐 (QPS) | P50 (ms) | P95 (ms) | P99 (ms) |
| ---: | ---: | :---: | ---: | ---: | ---: | ---: |
| **10** | 10 | 10/10 | **85.03** | 57.1 | 115.1 | 115.1 |
| **25** | 25 | 25/25 | **97.81** | 125.8 | 232.3 | 247.0 |
| **40** | 40 | 40/40 | **83.68** | 205.8 | 434.0 | 463.3 |

   - **拐点分析**：在 `c=25` 达到单实例接入峰值 **`97.81 QPS`**（P95 `232ms`），`c=40` 时因 HikariCP 连接池上限为 `10` 开始平稳排队（P95 `434ms`），**全程 0 失败、0 死锁、0 连接超时**；`control-plane-1` CPU 峰值仅 `9.32%`，内存 `364.2 MiB / 768 MiB`。

3. **异步削峰与单副本 `agent-worker` 排空能力**：
   - 控制面在 **< 0.9s** 内平滑吸纳 76 个唯一任务，RabbitMQ 与 MySQL 起到完整削峰缓冲作用；
   - 单副本 `agent-worker-1`（串行执行完整 RAG + Agno Workflow + 5 次配额预留/结算 + 原生回读核验）在 180s 窗口内稳定消费完成 **32 个任务（`0.17 tasks/s`，约 `5.7s/task`）**：**32/32 `SUCCEEDED && task_completed=true`，0 失败、0 丢失、100% `event_coverage=complete`**；期间 `agent-worker-1` CPU `77%–83%`，内存平稳维持 `831–839 MiB / 2.5 GiB` 无泄漏。
   - **扩容方案**：`execution_job` 已采用 `FOR UPDATE SKIP LOCKED` 无锁竞争领单，生产环境横向扩展 `agent-worker` 至 `N` 副本即可近似线性提升异步消费速率。

---

## 3. 压测结论与优先级改进清单

| 发现的问题 / 瓶颈 | 实测现象 | 推荐优化方案 |
| --- | --- | --- |
| **SSE 过载错误内容协商（Bug）** | 达 64 路限流时 `429 STREAM_LIMIT` 因 `Accept: text/event-stream` 转发 `/error` 变成 `401` | `ApiErrors.response()` 显式指定 `MediaType.APPLICATION_JSON` |
| **RAG 单实例 CPU 瓶颈** | `agent-engine` 达 `318% CPU`（~4.7 QPS），Milvus 仅 `2% CPU` | 抽离独立 Embedding 服务 + 热门 Query 向量缓存 + 多副本 |
| **Outbox Publisher 200ms 轮询尾延迟** | SSE 端到端推送 P50 `158ms` / P95 `254ms` | 引擎事件写库后走轻量通知或将 `agent-publisher` 轮询降至 `20–50ms` |
| **单 Worker 消费吞吐** | 单副本约 `0.17 tasks/s`（接入 98 QPS 削峰正常） | 按队列深度 HPA 横向扩展 `agent-worker` 副本数 |
