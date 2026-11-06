# 总览与观测后端适配执行记录

2026-11-06。依据 [前端请求](../../docs/INSIGHTS_FRONTEND_BACKEND_SYNC.md) 和 [实施计划](superpowers/plans/2026-11-06-insights-backend.md) 交付授权 Dashboard 快照及跨任务观测汇总，正式字段见 [共同契约](../../docs/INSIGHTS_API_CONTRACT.md)。

## 实现

新增 insights.py，读取本人已绑定任务的最新 attempt、精确匹配事件和授权 guard 计数。任务计数、近期记录、审批、事件和趋势使用同一 SQLite 读事务。组装后以新事务复核身份、角色集合与项目授权版本，范围改变返回 409，失效主体按现有授权错误拒绝。

新增 insight_metrics.py，分别统计工具终态、角色终态、已上报 usage 覆盖、角色/工具/任务墙钟耗时及 UTC 趋势。新增 insights_api.py，定义显式 DTO、有限非负半开时间参数和两个只读路由。main.py 增加服务与路由注册。

主要工程决定如下。

- 沿用 Policy、ProductQueries 的安全摘要及 task_lifecycle，所有原任务、审批和治理接口继续使用既有实现。
- Dashboard 只提供生命周期计数，本批没有 business_success 指标。证据不足而框架正常结束的任务可以处于 completed，业务结果仍由 TaskView 表达。
- 审批计数使用 guard=pending、current_all_time 和 own/project 可见范围。只读查询不推进过期状态。viewer 的审批区、仅 approver 的任务区返回 null。
- 观测只使用最新 attempt 的绑定事件，角色执行次数包括重试及多轮 Reviewer。provider 请求数、独立 provider 耗时和成本缺少底层采集，返回 null。
- Token 仅累加角色终态事件的整数 usage.total_tokens，真实 0 参与采样，缺失与无效值不参与。估算和 manifest 不进入累计。
- 墙钟以逻辑任务创建至匹配任务终态时间计算，涵盖等待与恢复间隔。角色耗时只接受明确 agent_run_including_tools 标记，独立显示覆盖。
- 趋势按任务创建时间归属。UTC 小时或整日倍数桶，约最多 121 桶，末桶按有效范围上界裁剪。整数边界运算覆盖极大有限时间值。

## 验证过程

1. 首轮新增测试 30 failed，接口缺失及 app.state.insights 未实现均有反例。该轮包含一处测试构造字典重复 session_id 导致的 TypeError，先修正夹具后验证正常绑定统计。
2. 实现后 31 passed、1 个既有 OpenAPI warning，见 insights-first-green.log。
3. 增加真实 Mock 仓库工作流，实际向量索引、Research/Developer/Reviewer 及本地 stdio MCP 参与运行。单场景通过，见 insights-live-probe.log。随后扩展为 36 passed，见 insights-targeted.log。
4. 数值反例发现 JSON 布尔时长被 SQLite 当作数字，以及时长总和溢出。先 2 failed 后 2 passed，见 insights-numeric-red/green.log。SQL 按 JSON 数字类型投影，溢出总和返回 null。
5. 独立只读审查复现极大有限时间上界产生多余桶并超出浮点范围。改用整数 UTC 边界并裁剪末桶，新增 HTTP 回归。审查未发现其他权限、最新 attempt 或 usage 口径缺陷。
6. 审查补充三项 float.max 时长均值仍可能溢出。受控反例 1 failed/1 passed 后改为缩放均值，2 passed，见 insights-mean-red/green.log。
7. 首次相关回归为 103 passed/1 failed，失败断言按响应字符串搜索 99999，误命中合法均值的小数尾数。改用已存在的精确 usage 结构断言，并直接断言 estimated_tokens 字段缺席，定向 1 passed。原失败日志 insights-final-tests.log 保留。

当前新增测试覆盖双主体/双项目、viewer/approver/组合角色、真实空数据、8 项近期上限、半开时间与非法值、有效多 attempt/错误绑定、并行角色/Reviewer 多次执行、usage 缺失/0/坏值、布尔及坏耗时、UTC 与极大范围、原生暂停但业务账本成功、同快照期间并发新增及组装期间撤权。

## 最终门禁

| 验证 | 结果 | 证据 |
|---|---|---|
| 新增聚合测试及相关产品/治理/认证/观测回归 | 104 passed、2 个既有 OpenAPI warning，88.37 秒 | [最终回归](../../artifacts/insights-release-tests.log) |
| Ruff | check src tests 通过 | [静态记录](../../artifacts/insights-static.log) |
| 格式 | 118 个 Python 文件通过 | 同上 |
| 锁文件 | 125 packages 检查通过 | 同上 |
| 实际隔离 HTTP 与本地工作流 | 两任务及 stdio 工具事件进入聚合，OpenAPI 两路由存在 | [实际响应](../../artifacts/insights-api-evidence-final.json) |
| P3 保护 | 308 个历史文件 hash 一致 | [当前门禁](../../artifacts/insights-current-state.json) |

在 backend 执行的相关回归命令如下。

```powershell
uv run --locked pytest tests/test_insights.py tests/test_product_api.py tests/test_governance_api.py tests/test_governance_trace.py tests/test_auth.py tests/test_authorization.py tests/test_p13.py -q
uv run --locked ruff check src tests
uv run --locked ruff format --check src tests
uv lock --check
```

其中新增 37 项测试，既有相关回归 67 项。两个 warning 为 Agno 上游重复 get_config operation ID。独立审查发现的时间上界及补充均值溢出问题均已修复并保留反例，当前本批交付范围完成。

## 证据与运行边界

[实际响应](../../artifacts/insights-api-evidence-final.json) 由临时 SQLite/项目/合成身份、真实应用 HTTP、真实本地向量库和 stdio MCP 生成。包含显式格式偏好任务和仓库分析两个已完成逻辑任务。工作流使用 Mock 模型，付费模型与真实外部写入均为 0。这个 Mock 不上报有效 total_tokens，响应正确表示 null 和实际覆盖。

原始日志位于根目录 artifacts，原源文件快照为 insights-before.zip。Git 无 HEAD，按文件快照与源文件 hash 核对，本批没有隐式初始提交。

## 保留的限制与接续

- 当前全历史聚合读取范围内全部任务和投影后事件，性能随数据量增长，尚无生产规模压测、预聚合、缓存或留存策略。时间桶受控不能替代事件读取量控制。
- provider 真实调用次数、独立延迟与计费依据仍需独立采集。角色 usage 是角色执行口径。
- 任务已开始而没有终态的工具/模型执行不进入终态分母。角色标记缺失与任务时间对缺失按覆盖反映。
- 项目级授权版本变化采用保守 409，读取期间同项目其他主体角色变更也可能触发重取。响应交付后的新授权变更由下一请求重新检查。
- 两接口各自有一致快照，分开请求之间允许正常任务推进差异。
- 前端由独立对话接入新 BFF 路径、schema、聚合卡片与趋势。本批交付后端和共同契约，P3 冻结质量状态仍为未通过。
