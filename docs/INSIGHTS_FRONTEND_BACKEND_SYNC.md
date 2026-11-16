# 总览与观测前后端同步

## 2026-11-07：聚合前端已接入

已按 [正式契约](INSIGHTS_API_CONTRACT.md) 接入两个真实GET，Dashboard改为单授权快照，Observability补齐跨任务工具/角色/usage覆盖、独立耗时及UTC趋势。支持时间/工作流筛选、URL恢复、半开区间和null/0区分，409只读有界重取、拒权遮蔽与取消沿用统一边界。详见 [前端执行记录](../frontend/docs/INSIGHTS_COMPLETION_EXECUTION.md)。

本批没有新增必需后端业务适配，既有聚合能力已完成接收。当前供应商请求数、独立provider耗时、计费成本按契约为null，前端显示未采集。若后续需要真实成本/供应商分析，后端需另行交付逐请求真实采集及计费口径，不能由角色次数或估算Token推导。本条为后续增强，不阻塞本批。

真实服务器容器、Nginx/卷恢复及生产规模全历史聚合性能仍待对应阶段验收。以下保留第五项原始请求与后端交付历史，以本节为当前前端状态。

## 第五项历史请求（2026-11-06）

2026-11-06，用户授权第五项，当前前端对接Dashboard和Observability。接口由后端维护方适配，本对话实现frontend及共享说明。

## 当前已接能力

Dashboard复用GET tasks的total和8条最近记录，完成态/失败态/执行中分别按lifecycle筛选。时间为任务创建时间的Unix秒半开区间，界面支持近24小时/7天/30天及全部。审批pending total独立采用当前项目授权范围、全部时间。共最多5个GET，各计数分别读取，界面标明口径和客户端读取完成时间。

viewer读取本人任务，developer同时读取本人可见审批，approver只读取必要审批计数，任务数据标为无读取权限。失败或缺权限不当作0，计数不用于推导跨请求成功率。最近任务跳转真实任务详情与观测页。

Observability复用授权TaskPage和TaskView，支持搜索/分页、URL任务、活动任务5秒GET及持久检查器。按event_id去重，计工具终态、角色终态，展示每条角色时长与usage.total_tokens覆盖。estimated_tokens保持上下文估算字段，不作为上报Token；角色含工具执行不能推断provider调用次数，时长不相加为墙钟耗时。

## 待后端适配的完整聚合

当前未发现dashboard或观测聚合路由。以下为拟新增契约，供后端维护方实施并交付，尚未注册到前端BFF。

### Dashboard授权快照

建议GET `/devpilot/dashboard`，必填project_id，可选started_from/started_before（Unix秒，有限且≥0，起点小于终点）。时间维度为任务创建时间，支持明确的全部范围。

响应需包含以下字段及口径。

- project_id、generated_at（服务端UTC Unix秒）、window和time_basis=task_started_at。
- task_counts及by_lifecycle，以当前主体拥有tasks.read的逻辑任务为范围，每任务仅最新attempt计一次。仅approver角色该部分为null，不能泄漏他人任务计数/标识。
- recent_tasks使用现有安全TaskSummary。审批人不因此获得申请人私有TaskView/session/trace。
- pending_approvals单独声明current/all-time和visible授权范围。viewer无权限时为null。若支持随时间筛选，需增加明确审批created_at维度，不复用任务时间暗中过滤。
- 如给business_success计数，需依据task_completed、outcome、lifecycle、operation账本的既有语义；completed生命周期与业务成功分开定义。
- 服务端保证同一授权快照的计数与最近记录一致，响应前复核身份/令牌/项目角色。

### 跨任务观测汇总

建议GET `/devpilot/observability/summary`，同样必填project_id，可选workflow_id、started_from/started_before。默认沿用task_started_at维度，汇总对应任务最新attempt的事件。若按事件发生时间查询，应通过单独time_basis明确，响应回显实际窗口。

响应至少声明以下内容。

- generated_at、window、time_basis、覆盖任务/attempt数量，全部只含当前用户授权绑定。
- terminal_tools包含完成、失败、未分类事件数。MCP来源优先按transport/server_id，旧记录以legacy来源推断另列，计数单位为终态调用事件。
- role_executions是model_completed/model_failed终态执行次数，包含工具和可能多次provider请求。provider_request_count缺少底层采集时为null。
- usage包含reported_total_tokens、sample_count、eligible_count及覆盖单位。无采集时Token为null，有采集的真实0可返回0。不得将estimated_tokens或content_manifest估算叠加为provider usage，不重复合计同一调用的event和manifest字段。
- 耗时明确单位与measurement。角色耗时、模型provider耗时、工具耗时和任务墙钟时间分别表达，不能叠加并行角色时长作为任务总耗时。无可靠时间对的记录应排除并说明覆盖。
- 趋势桶明确UTC边界和桶宽，图表值沿用相同授权和采集口径。成本字段缺真实依据时为null，币种与计费来源需随实际采集交付。
- 仅返回安全摘要，原生messages/context、凭据和完整模型内部输出保持既有业务权限边界。任务Trace详情可继续复用现有GET task/events。

## 交付验收建议

交付时提供OpenAPI和脱敏实际响应，覆盖双主体/双项目、仅审批人、viewer无审批权限、空数据、无usage、真实0 usage、并行角色、重试/多轮Reviewer、native PAUSED但账本成功、读取期间撤权和时间边界。401/403/404沿用当前规则，组装期间范围变化返回409供只读重取。

## 本轮边界

当前前端交付已有接口可支持的总览及单任务观测。完整跨任务趋势、原子统计快照和provider调用覆盖仍需以上适配，前端收到契约后再接入。详细门禁和截图见 [前端执行记录](../frontend/docs/INSIGHTS_EXECUTION.md)。

## 后端交付追加（2026-11-06）

GET `/devpilot/dashboard` 与 GET `/devpilot/observability/summary` 已实现并注册到 OpenAPI。上文拟议部分保留为本次请求记录，当前字段以 [正式 API 契约](INSIGHTS_API_CONTRACT.md) 为准。

同一响应在单个授权 SQLite 快照中计算，组装后以新事务复核主体、角色集合与项目授权版本。Dashboard 提供本人逻辑任务最新 attempt 的生命周期计数和 8 项近期记录，审批按 current_all_time/own 或 project 单独计数。仅审批人任务区和 viewer 审批区为 null。

观测提供精确最新绑定事件的工具/角色终态、明确与旧记录推断的 MCP 来源、Token 样本覆盖、分开计量的时长及 UTC 创建时间趋势。未知 total_tokens 为 null，真实 0 保留。provider_request_count、独立 provider 耗时与 cost 继续为 null，需后续底层采集。Dashboard 本批没有 business_success 指标，completed 生命周期与业务结果分别解释。

新增 37 项测试及相关产品/治理/认证/观测回归共 104 passed、2 个既有 OpenAPI warning。Ruff、118 个文件格式检查与 125 包锁文件检查通过。真实隔离应用运行显式偏好任务和 Mock 仓库分析，使用实际本地向量检索及 stdio MCP，响应见 [实际样例](../artifacts/insights-api-evidence-final.json)。308 项 P3 保护 hash 一致，付费模型与真实外部写入均为 0。

前端下一步按正式契约增加两个精确 GET 的 BFF/schema，替换独立统计请求并接入聚合趋势，继续使用已有任务详情接口。本批后端交付记录、数值反例和性能限制见 [执行记录](../backend/docs/INSIGHTS_EXECUTION.md)。当前全历史聚合尚未进行生产规模压测，provider 真实采集覆盖另行推进，P3 冻结质量状态为未通过。
