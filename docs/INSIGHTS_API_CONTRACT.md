# 总览与跨任务观测 API 契约

2026-11-06。依据 [前端适配请求](INSIGHTS_FRONTEND_BACKEND_SYNC.md) 实现两个授权只读接口。后端查询和统计复用当前 SQLite、Policy、任务绑定、业务状态与安全摘要。

## 接口和参数

| 方法及路径 | 参数 |
|---|---|
| GET `/devpilot/dashboard` | project_id 必填，started_from、started_before 可选 |
| GET `/devpilot/observability/summary` | 上述参数，可选 workflow_id |

project_id 和 workflow_id 长度 1～128。时间为有限、非负 UTC Unix 秒，支持小数。筛选条件为 `task.started_at >= started_from AND task.started_at < started_before`。两端都存在时起点必须小于终点，否则 422。两个时间均省略代表全部时间，单边省略代表该侧无界。

workflow_id 为精确字面筛选，只影响观测汇总。未知工作流得到合法空汇总。必填参数缺失或数值非法返回 422。

## 权限与快照

- 请求主体来自现有 Bearer，项目须已注册且当前身份具备对应角色。
- viewer 和 developer 的任务范围为本人、当前项目的已绑定逻辑任务。只选每任务最大 attempt_no，一任务和一个选中的 attempt 各计一次。
- developer 的审批范围为本人。approver 可读取当前项目的必要审批计数。developer 与 approver 组合角色仍只得到本人的任务，同时可得到项目审批计数。
- 仅 approver 的 Dashboard `task_counts` 和 `recent_tasks` 为 null。viewer 的 `pending_approvals` 为 null。无数据但具备权限时返回真实 0 或空列表。
- 观测汇总要求 tasks.read，仅 approver 请求得到 403。
- 同一响应的任务、近期记录、审批计数、事件和趋势使用同一 SQLite 读事务。generated_at 在该事务建立授权快照后生成，为服务端 UTC Unix 秒。
- 组装后以新事务验证账号、令牌、项目角色集合和授权版本。身份失效 401，成员资格消失 404，仍有可访问权限但范围或版本变化返回 409，客户端丢弃该响应并明确重取。
- 项目授权版本是保守的项目级变更检测。同项目其他成员的角色变更也可能导致 409。并发任务新增或状态推进可形成下一次快照，本次各字段仍取同一历史快照。

## Dashboard 返回

以下为结构示例，运行时具体数据见文末的实际响应。

```json
{
  "project_id": "default",
  "generated_at": 1793962607.134455,
  "time_basis": "task_started_at",
  "window": {"started_from": null, "started_before": null},
  "task_counts": {
    "total": 2,
    "by_lifecycle": {
      "pending": 0,
      "running": 0,
      "completed": 2,
      "failed": 0,
      "cancelled": 0,
      "paused": 0,
      "waiting_approval": 0,
      "recovering": 0,
      "cancel_requested": 0,
      "reconciliation_required": 0
    }
  },
  "recent_tasks": [],
  "pending_approvals": {
    "count": 0,
    "state": "pending",
    "scope": "own",
    "time_basis": "current_all_time"
  }
}
```

recent_tasks 最多 8 条，按 started_at DESC、task_id DESC 排序，使用现有 TaskSummary 白名单字段。summary 采用选中 attempt 的有效 plan_selected 原因，经脱敏、空白归一化、160 字符裁剪，无可用原因则取 task_id。其余字段为 task_id、run_id、session_id、project_id、workflow_id、status、lifecycle、started_at。

task_counts.by_lifecycle 沿用任务业务状态映射，COMPLETED 为 completed，ERROR 为 failed，发布流程的 PAUSED 为 waiting_approval。原生运行仍 PAUSED 时，已按账本完成的业务任务继续按 dp_tasks 的业务状态统计。

本批选择只提供生命周期计数。completed 表示该生命周期，不提供 business_success 计数或由 completed 推导的业务成功率。证据不足的已结束分析也可能处于 completed，具体业务结果继续查询 TaskView。

pending_approvals 单独按当前 guard=pending 的授权审批范围计数，scope 为 own 或 project。time_basis=current_all_time 表示独立于任务时间窗口，读取当前账本的全部时间记录。读取接口不推进过期状态，尚未被治理流程转换的 pending 记录按账本原状态计数。

## 观测汇总返回

顶层字段如下。

| 字段 | 结构与语义 |
|---|---|
| project_id、generated_at、time_basis、window | 与 Dashboard 相同 |
| workflow_id | 当前精确过滤值，省略时 null |
| coverage | `{task_count, attempt_count}`，选中的本人逻辑任务与最新 attempt 数量 |
| terminal_tools | 工具终态事件数及来源归类 |
| role_executions | 角色终态执行事件数 |
| usage | 已上报 Token 总数及采样覆盖 |
| durations | 各类耗时统计和覆盖 |
| provider_request_count | 当前 null |
| cost | 当前 null |
| trend | UTC 创建时间趋势桶，桶内复用同一 Metrics 结构 |

事件必须同时匹配 SQL 中的当前 task、user、project、最新 run、session、workflow、attempt 以及持久 event_id。旧 attempt、错误绑定或其他主体/项目事件不计入。每个 event_id 只计一次。角色重试与多轮 Reviewer 的不同终态事件分别计数。

### 工具和角色终态

```json
{
  "terminal_tools": {
    "unit": "terminal_event",
    "total": 4,
    "completed": 2,
    "failed": 1,
    "unclassified": 1,
    "attribution": {"recorded_mcp": 1, "legacy_mcp": 2, "other": 1}
  },
  "role_executions": {
    "unit": "terminal_event",
    "total": 4,
    "completed": 3,
    "failed": 1,
    "unclassified": 0
  }
}
```

工具取 tool_completed/tool_failed，角色取 model_completed/model_failed。completed 需要对应完成事件且 status=succeeded，failed 需要失败事件且 status=failed。类型与状态矛盾列入 unclassified，三类之和等于 total。started 和中途崩溃而无终态的执行不计入分母。

工具来源采用如下互斥分类。

- recorded_mcp 为 transport=mcp 且存在 server_id 的明确记录。
- legacy_mcp 为 transport 和 server_id 均缺失，且工具名称属于当前六个内置只读工具集合的旧记录，表示名称推断。
- other 为其余工具终态。三个来源之和等于工具 total，包含状态未分类的终态。

角色一次执行可包含工具和多次 provider 请求，provider_request_count 当前为 null。

### Token 与采集覆盖

```json
{
  "reported_total_tokens": 20,
  "sample_count": 2,
  "eligible_count": 4,
  "coverage_unit": "role_terminal_event"
}
```

只读取角色终态事件 usage.total_tokens 的非负整数。真实 0 参与样本，缺失、null、字符串、布尔值、负值与非整数不参与。无有效样本时 reported_total_tokens=null，存在样本时求和。eligible_count 为全部选中的角色终态数，sample_count 为有效 total_tokens 数。

estimated_tokens、上下文预算和 manifest 不参与该总数。角色总数与 provider 请求总数分别管理。Token 缺失时前端展示未采集及覆盖，实际采集的 0 按数值展示。成本因缺乏真实计费采集当前返回 null。

### 耗时

durations 包含 role_execution、tool_call、task_wall_clock 与 provider_request。前三者均使用如下结构。

```json
{
  "unit": "ms",
  "measurement": "tool_invocation",
  "sum_ms": 95,
  "mean_ms": 23.75,
  "min_ms": 5,
  "max_ms": 40,
  "sample_count": 4,
  "eligible_count": 4
}
```

| 类型 | measurement | 样本与分母 |
|---|---|---|
| role_execution | agent_run_including_tools | 样本为带该标记的有效角色 duration_ms，分母为全部角色终态 |
| tool_call | tool_invocation | 样本为有效工具终态 duration_ms，分母为全部工具终态 |
| task_wall_clock | logical_task_created_to_terminal_event | 已结束任务从 dp_tasks.started_at 到选中 attempt 最新匹配任务终态 timestamp 的间隔，分母为当前 completed/failed/cancelled 任务数 |
| provider_request | 当前 null | 缺少独立 provider 耗时采集 |

耗时须为有限非负 JSON 数字。缺失、布尔值、非有限及负值排除。墙钟需可靠的正序时间对，缺终态或倒序时间排除。任务墙钟含等待和恢复间隔，起点仍为逻辑任务创建时间。

无样本时四个数值字段均为 null。极大有限样本的总和若溢出，sum_ms=null，mean/min/max 与覆盖继续返回有限值。sum_ms 是相应类别样本时长之和，不能将并行角色的和用作单任务墙钟，也不能跨类别相加为任务耗时。

### UTC 趋势桶

trend 返回 time_basis=task_started_at、alignment=unix_epoch_utc、bucket_seconds 和 buckets。每个桶包含 started_from、started_before，以及 coverage、terminal_tools、role_executions、usage、durations。

趋势按任务创建时间分组，选中任务的最新 attempt 事件全部归属该任务创建桶，事件时间可处于任务筛选窗口之外。

有效范围使用显式时间边界。未指定的下界取最早选中任务，上界取最晚选中任务创建时间加一秒。范围不超过 48 小时使用 3600 秒，否则采用整日的整数倍以将桶数限制在约 121 个。桶从 UTC Unix 纪元整倍数对齐，末桶上界裁到有效范围终点，其实际宽度可能小于 bucket_seconds。首桶可早于筛选下界，统计仍仅包含筛选后的任务。

有任务时保留范围内空桶。无选中任务时 buckets=[]，bucket_seconds=3600。前端绘图应使用响应边界和声明的桶宽。

## 前端接入

1. 将两个 GET 精确加入 BFF 白名单，建立运行时响应 schema，沿用用户/项目查询键、AbortSignal 与拒绝清理。
2. Dashboard 用一个响应替换原多个独立计数请求。原 tasks 列表接口继续用于分页和详情入口。
3. 审批计数按自身 scope 和 current_all_time 展示。null 显示权限或采集状态，空数据的 0 与之区分。
4. 观测详情、Trace、任务流继续复用现有接口。汇总与任务详情读取时间不同，应允许正常任务推进差异。
5. 409 丢弃旧聚合并只读重取。筛选或身份变化取消请求并清理旧内容。

## 实际响应与验证入口

- OpenAPI 在运行后端的 `/openapi.json`，两个响应模型为 Dashboard 和 ObservabilitySummary，文档在 `/docs`。
- [实际 Mock 工作流响应](../artifacts/insights-api-evidence-final.json) 使用隔离真实 ASGI 应用、SQLite、向量检索和本地 stdio MCP，付费模型和真实外部写入均为 0。
- [后端执行记录](../backend/docs/INSIGHTS_EXECUTION.md) 记录定向回归、独立审查、受控反例和当前限制。

当前聚合读取范围内全部任务和投影后的终态事件，在内存计算统计。全历史查询的时间和内存随数据增长，尚无生产规模压测、缓存、预聚合或留存清理策略。桶数量受控不等于事件读取量受控。该限制在部署容量设计时继续处理。
