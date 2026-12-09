# M3 Agent 执行面验收

日期为 2026-11-16，起点为 `b30a4dc`。本批将真实 Agno 工作流接入 M2 的跨语言任务链路，已部署到隔离的虚拟机 Compose 项目。旧 `backend/` 保留历史实现。

## 交付行为

- `analysis/` 定向抽取 19 个旧执行模块，保留 Router、Parallel、Loop、Planner/Research/Developer/Reviewer、有界复核、只读 MCP、上下文预算与混合检索算法。来源路径及原文件 hash 见 [抽取记录](evidence/M3_EXTRACTION_SOURCE.json)。
- `runtime/analysis.py` 提供 `AnalysisRuntime.execute(command, lease, dependencies)`。执行前及模型/工具边界在线复核控制面授权、租约、配置版本与文档有效性。
- Agno session/run、长期记忆、上下文快照使用引擎 MySQL。长期记忆先按 execution 暂存，在有效租约的应用终态事务内提升；过期、取消或失败会丢弃暂存。
- 原生 session/run 使用 SDK 独立事务，读回核对通过才提交应用结果和 Outbox。原生 run 已落库但应用未提交时标记核对状态，不自动重放模型。
- 发布、消费、执行、租约回收分别运行，长模型调用期间可持续发布 heartbeat。Java 分页补齐事件缺口，每轮最多 4 页，每页 100 条，后续轮次继续追赶。
- 知识资源使用 tenant/project 目录及已发布的不可变 generation，执行容器只读挂载，核验文档 hash 与启用状态。模型请求在 MySQL 持久准入计数，SDK 自动重试关闭。
- 职责拆分完成。`storage/database.py`、`execution_repository.py`、`outbox.py` 分别处理数据库/迁移、执行租约/事务、事件 claim/回执；`messaging/` 处理 RabbitMQ 连接、消费、确认发布和事务内事件组装；`runtime/authorization.py`、`executor.py`、`stub_executor.py` 处理在线授权、执行编排和离线替身。`execution.py` 保留兼容导出，`worker.py` 保留角色 CLI，内部模块直接依赖所属职责层。

## 实际验证

| 范围 | 已验证结果 |
|---|---|
| 真实 Agno 图、离线模型 | 知识、仓库分析、记忆路径；Parallel 与只读 MCP 文件工具；有界复核及原生持久化 |
| 记忆与上下文 | 独立进程读取，tenant/user/project 作用域，快照重建，更新/删除失效，撤销文档阻止后续模型准入，持久调用上限 |
| 长事件历史 | 117 条事件跨越单页 100 条后补齐，Java 查询覆盖完整 |
| 租约 | 过期租约不能提交，暂存记忆丢弃 |
| 崩溃窗口 | 原生写入后真实进程退出 76；回收后 LOST/NATIVE_ONLY，调用数不增加 |
| 报告容量 | 精确 16,777,216 字节 JSON，两个数据库和两个 HTTP 读取端点的长度及 SHA256 核对通过，夹具记录清理 |
| 唯一真实模型任务 | 用户授权上限 8 次，实际持久准入 5 次且全部返回；任务 SUCCEEDED，报告 16,810 字节，事件覆盖完整 |

真实模型为本机既有 `deepseek-flash` 配置，只读取项目概览知识。此次未验证真实 GitHub GET，也未执行 GitHub 写入。离线仓库分析使用明确标记的模拟仓库与实际 MCP 文件读取。

真实模型任务的逐请求 Token 字段未被旧 recorder 采集，统计已更正为 null/不可用，5 条缺失，不能解释为零消耗。最终 recorder 已适配 Agno `response_usage` 及原始 provider 对象/字典；使用真实 Agno 响应结构定向验证，不再追加真实调用。

## 核对边界与修正

原生读回核对的是工作流报告正文；交付层随后增加 task/execution/native_run/provider 等元数据，原生正文与最终 artifact 的完整 JSON 不相同。artifact 自身仍以精确字节和 SHA256 校验。

MySQL JSON 浮点读回产生约 1 ULP 差异，正文浮点采用 `1e-12` 相对/绝对容差，其他值精确比较；记忆时间戳仅容许 1 微秒差异，其他记忆字段精确比较。报告列改为 LONGBLOB，覆盖精确 16 MiB 边界。

一次独立审查未发现 Critical/Important，指出上述交付元数据边界，已明确记录。用量修正通过两项容器内定向检查。职责拆分后重新构建部署，并用原有五组离线 Agno 验收和执行仓储门禁核对真实服务行为，不追加真实模型调用或重复全量旧测试。Windows 兼容导入及 Ruff 检查通过；涉及数据库环境的检查在已配置的部署容器内进行。

顺带将引擎 V3 迁移的版本记录移到 LONGBLOB 变更之后，避免 DDL 中断时提前标记版本完成。现有已完成迁移的卷不受影响。

拆分复验同时修正验收时序。直接仓储门禁在暂停后台执行角色后运行，避免夹具被抢先处理；崩溃窗口等待 Java 异步投影到 RUNNING 后再断言，不将 MQ 已提交误当成投影已完成。失败与修正后的日志 hash 均保留在机器证据中。

## 当前限制与下一入口

M3计划中的实施项全部关闭，无延期实施项。资源发布仍由操作员 CLI 完成。配置发布和索引管理的产品接口、多实例负载/恢复、真实仓库新链路、治理 writer 属于原规划的后续批次。

当前部署默认使用离线模型，真实联调的一次性模型配置已清除。此验收证明工程执行链路，不构成生产并发能力或 P3 语义质量验收。历史 36×3=108 次运行、24×3=72 次检索评估、Hit@5 54/72→66/72 与 P3 冻结语义未通过结论保持原记录。

运行入口见 [M3 操作说明](../../../deploy/m3/README.md)，机器证据见 [M3 验证证据](evidence/M3_VERIFICATION.json)，下一批见 [M4 计划](../../superpowers/plans/2026-11-16-m4-product-resources.md)。
