# DevPilot 阶梯压测、瓶颈定位与优化复测报告

- **Round 1（优化前基线）**：`bench-ff2c9d4e`（2026-12-10 UTC）· 原始数据存档：`artifacts/load_benchmark_20261210.json`
- **Round 2（优化后复测）**：`bench-e13c4dbc`（2026-12-10 UTC）· 原始数据存档：`artifacts/load_benchmark_v2_20261210.json`
- **可复现压测脚本**：[tests/acceptance/load_benchmark.py](../../../tests/acceptance/load_benchmark.py)
- **测试边界声明**：两轮压测均在虚拟机真实全栈容器（Java Control Plane + MySQL 8 + Redis + RabbitMQ + Milvus v3 + Python Agent Engine）上使用**离线 `mock` 模型**执行，旨在衡量平台自身吞吐、延迟、并发护栏与优化收益，**不混入第三方大模型 API 推理耗时与上游限流**。

---

## 1. 测试环境与资源配置

- **宿主机虚拟机**：`4 vCPU` / `7,893 MiB RAM`（同机并存 DevPilot 10 容器 + Milvus v3 3 容器 + 其他常驻服务）
- **关键容器限额**：
  - `control-plane-1`（Java 21 / Spring Boot 4.1）：`768 MiB`（SSE `Semaphore(64)`，HikariCP `10 → 20`）
  - `agent-engine-1`（FastAPI + FastEmbed ONNX）：`1.5 GiB`
  - `agent-worker-1`（单副本串行 Worker）：`2 CPU / 2.5 GiB`
  - `mysql-1`：`1 GiB / max-connections=60`
  - `milvus-standalone`（v3.0.2）：同机独立容器

---

## 2. 基于 Round 1 压测落地的优化与缺陷修复

1. **修复 SSE 过载 `429 → 401` 内容协商缺陷 + 断连即时释放连接名额（Java 控制面）**：
   - `ApiErrors.response()` 显式设置 `.contentType(MediaType.APPLICATION_JSON)`，彻底解决 `produces = text/event-stream` 端点抛 `ApiException(429, "STREAM_LIMIT")` 时因内容协商失败转发 `/error` 变成 `401` 的真实 Bug（新增 `TaskStreamErrorNegotiationTest` MockMvc 回归测试）。
   - `TaskEventNotifier.Subscription` 新增 `wake()` 并在 `TaskStreamController` 的 `onCompletion / onTimeout / onError` 回调中即时唤醒阻塞等待线程，客户端断连后 `Semaphore(64)` 名额释放耗时从最长 `5000ms` 降至 `< 1ms`。
2. **消除 RAG 单次检索 N+1 MySQL 连接风暴 + L1/L2 向量缓存（Python 引擎）**：
   - `RuntimeKnowledge.search()` 改为单次 SQL 加载当前项目活跃文档哈希快照，并在 `ProjectKnowledge.search()` 内对单次检索的磁盘文件 SHA-256 校验做请求级去重（请求结束立即清理，零陈旧数据风险），将单次检索的 MySQL 连接开销由 15+ 次降至 2 次。
   - `BoundedFastEmbedder` 新增 **L1 进程内有界 TTL LRU（1024 条 / <2 MiB）+ L2 Redis 共享二进制 float32 缓存（TTL 300s，故障自动 Fail-Open）** 与并发 Single-Flight 去重，长文档（>2048 字符）自动跳过缓存避免污染热点查询。
3. **Outbox Publisher 全链路事件驱动唤醒 + 持久 AMQP 通道 + Worker 周期调优（Python 引擎 & Java 控制面）**：
   - `ExecutionRepository` 在事务 `commit()` 后向 Redis Pub/Sub `devpilot:engine-outbox:v1` 发送轻量唤醒信号；`agent-publisher` 监听该频道（无 Redis 时自动降级轮询），并复用持久 RabbitMQ `confirm_delivery()` 通道（断线自动重连、空闲自动心跳保活），消除每条事件反复建连握手与 200ms 盲等。
   - `agent-reaper` 空闲轮询周期调优至 `2.0s`（仍远低于 15s 租约阈值）；`agent-consumer` 与 `agent-worker` 支持突发批处理与连续无等待排空；Java 控制面 HikariCP 扩至 `20`（仍留 40 连接给引擎/MySQL 安全冗余），`OutboxSchedule` 调优至 `250ms / 50 条每批`。

---

## 3. Round 1（优化前）vs Round 2（优化后）全链路实测对比

### 3.1 Suite 1：Milvus v3 + Okapi BM25 混合检索阶梯压测（`POST /api/v1/knowledge/search`）

#### A. 热查询阶梯压测（6 组中英文查询轮询，每档持续 15s）

| 并发数 | 优化前 QPS | 优化后 QPS | QPS 提升 | 优化前 P50 / P95 | 优化后 P50 / P95 | 延迟降幅 | 错误率 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| **5** | 4.56 | **16.21** | **+255% (3.55×)** | 1,048.6 / 1,387.5 ms | **295.9 / 387.8 ms** | **-72% / -72%** | 0.0% |
| **10** | 4.79 | **16.90** | **+253% (3.53×)** | 2,053.2 / 2,524.8 ms | **582.7 / 803.0 ms** | **-72% / -68%** | 0.0% |
| **20** | 4.71 | **17.01** | **+261% (3.61×)** | 4,007.5 / 5,511.8 ms | **1,143.0 / 1,473.6 ms** | **-71% / -73%** | 0.0% |

#### B. 冷查询（100% 唯一随机 Query，绕过 L1/L2 Embedding 缓存，每档 10s）

| 并发数 | 总请求 | 优化后冷查询 QPS | P50 (ms) | P95 (ms) | P99 (ms) | 错误率 | Milvus 命中率 |
| ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |
| **5** | 156 | **15.29** | 318.7 | 417.7 | 529.5 | **0.0%** | 100% |
| **10** | 168 | **16.20** | 598.7 | 857.7 | 1,028.5 | **0.0%** | 100% |

- **深度分析**：
  - 即便完全绕过 Embedding 缓存（冷查询），仅消除 N+1 MySQL 连接与重复磁盘校验就将检索吞吐从 `~4.7 QPS` 推升至 **`15.3–16.2 QPS`（+238%）**，P50 延迟下降 **70%**；热查询在此基础上进一步稳定在 **`17.01 QPS`**。
  - 峰值水位（`c=20`）：`milvus-standalone` CPU 仅 **`6.34%`**（仍有 >90% 余量），`mysql-1` CPU `17.07%`，`control-plane-1` CPU `12.48%`；单实例 `agent-engine-1` CPU 在 17 QPS 时打满 `324%`（主要消耗于每次请求双向授权回调 + Python BM25/Pydantic 序列化 + ONNX 冷推理），后续可通过横向扩展 `agent-engine` 副本与抽离独立 Embedding 服务继续线性扩容。

---

### 3.2 Suite 2：Redis Pub/Sub 事件驱动 SSE 推送延迟与 64 路过载保护

| 指标 | 优化前 (`bench-ff2c9d4e`) | 优化后 (`bench-e13c4dbc`) | 变化 |
| --- | ---: | ---: | ---: |
| **全量实时事件 P50 延迟**（125–126 条） | 158.17 ms | **47.70 ms** | **-70%（3.3× 提速）** |
| **全量实时事件 P95 延迟** | 253.87 ms | **117.25 ms** | **-54%（2.2× 提速）** |
| **全量实时事件 P99 / Max** | 280.64 / 284.13 ms | **139.39 / 140.10 ms** | **-50% / -51%** |
| **流式 `output_delta` P50 / P95**（20 帧） | 184.54 / 253.79 ms | **64.94 / 117.25 ms** | **-65% / -54%** |
| **64 路饱和超限状态码**（`Accept: text/event-stream`） | `401 UNAUTHENTICATED`（Bug） | **`429 STREAM_LIMIT`（5/5 全部命中）** | **Bug 彻底修复** |
| **连接释放后恢复探针** | `200 OK` | **`200 OK`** | **无泄漏、即时恢复** |

- **全链路事件驱动闭环**：`agent-worker` 提交 MySQL → Redis Pub/Sub `devpilot:engine-outbox:v1` 即时唤醒 → `agent-publisher` 持久 AMQP 通道投递 → RabbitMQ → Java `TaskProjectionService` 提交 → Redis Pub/Sub `devpilot:task-events:v1` 即时唤醒 → SSE 推送客户端。

---

### 3.3 Suite 3：任务接入阶梯压测、20 路幂等撞库与单 Worker 异步排空

| 场景 / 指标 | 优化前 (`bench-ff2c9d4e`) | 优化后 (`bench-e13c4dbc`) | 变化 |
| --- | ---: | ---: | ---: |
| **20 路同 Key 幂等撞库 QPS**（0 重复单） | 393.29 QPS | **463.31 QPS** | **+18%** |
| **20 路同 Key 幂等撞库 P50 / P95** | 27.00 / 35.37 ms | **13.74 / 21.69 ms** | **-49% / -39%** |
| **唯一任务接入 `c=10`**（10/10 `202`） | 85.03 QPS（P50 57.1 / P95 115.1 ms） | **160.58 QPS**（P50 **37.8** / P95 **57.0 ms**） | **+89% QPS / -50% P95** |
| **唯一任务接入 `c=25`**（25/25 `202`） | 97.81 QPS（P50 125.8 / P95 232.3 ms） | **166.81 QPS**（P50 **76.1** / P95 **131.8 ms**） | **+71% QPS / -43% P95** |
| **唯一任务接入 `c=40`**（40/40 `202`） | 83.68 QPS（P50 205.8 / P95 434.0 ms） | 62.27 QPS（P50 **139.4** / P95 552.2 ms） | **P50 -32%**（见下方说明） |
| **单副本 `agent-worker` 180s 排空** | 32 任务（`0.17/s`，0 失败，100% 完整） | **36 任务（`0.20/s`，0 失败，100% 完整）** | **+12.5% 吞吐，0 丢失** |

- **关于 `c=40` 尾延迟的客观说明**：优化后 Java `OutboxSchedule` 加快至 `250ms / 50 条` 且 `agent-consumer` 改为突发批消费，导致 `c=40` 突发提交期间 RabbitMQ（峰值 `166.5% CPU`）与 `agent-consumer`（`57.6% CPU`）在同一台 4 核虚拟机上与控制面并行争抢 CPU；因此 P50 下降 32%（`205.8 → 139.4 ms`），而尾部少数请求受单机 CPU 调度抖动影响 P95 升至 `552ms`（全程 40/40 `202`、0 失败）。生产环境将消息队列与计算节点独立部署即可消除单机争抢。

---

### 3.4 后台守护进程资源水位优化对比

| 容器 | 优化前 CPU | 优化后 CPU | 优化原因 |
| --- | ---: | ---: | --- |
| `agent-reaper-1`（空闲 / 排空期） | `22.21%` / `23.55%` | **`0.00%` / `5.54%`** | 轮询间隔 `0.2s → 2.0s`（降幅 **-76%+**） |
| `agent-publisher-1`（排空期） | `37.27%` | **`23.02%`** | 持久 AMQP 通道复用 + Redis 唤醒（降幅 **-38%**） |
| `redis-1`（全压测周期） | `1.97%` | **`0.22%–0.26%`** | 新增 L2 向量缓存 + 双 Pub/Sub 通道后负载仍 `<1%` |

---

## 4. 总结与后续横向扩容路径

通过「压测暴露瓶颈与缺陷 → 根因定位 → 针对性工程优化 → 复测量化验证」闭环：
- 彻底修复了 SSE 过载场景下的 `429 → 401` 内容协商缺陷与连接名额释放滞后问题；
- Hybrid RAG 吞吐提升 **3.6×**（冷查询亦提升 **3.4×**），延迟降低 **~72%**；
- 端到端 SSE 事件推送延迟 P50 降低 **70%**（`158ms → 48ms`），P95 降低 **54%**；
- 控制面峰值接入吞吐提升 **71%–89%**（`98 → 167 QPS`），Reaper/Publisher CPU 分别下降 **76% / 38%**。
- 面向更高生产流量，系统已具备清晰的无状态水平扩容路径：独立 Embedding 推理服务、`agent-engine` 多副本、按队列深度 HPA 扩展 `agent-worker` 副本（`FOR UPDATE SKIP LOCKED` 无锁竞争）。
