# Dashboard 与单任务观测实施

> 用户授权第五项，使用 executing-plans 实施，沿用精简验证要求。

**Goal** 将总览和可观测性接入当前授权业务接口，缺失跨任务聚合用共享契约请求交后端维护方。

**Architecture** Dashboard复用TaskPage的total和最近任务、审批pending total，各次查询明确范围。Observability使用授权任务列表和TaskView，复用TaskInspector及事件适配。身份、项目和拒权复用现有资源边界。

**Spec** [P4.2契约](../../../../docs/P42_BACKEND_FRONTEND_CONTRACT.md)、[既有B4/B7计划](2026-11-04-frontend-p2-integration.md)、[阶段计划](../../../../docs/P4_PHASE_PLAN.md)。

## 约束和实施决定

- 修改frontend和共享docs，定向核对后端查询和公开事件，无HEAD工作区保存目标快照。
- 当前没有dashboard/metrics聚合路由。最小总览复用真实GET tasks/approvals，最多5个读取。角色无相应权限时明确不可读取，失败不显示0。
- 时间范围以任务创建时间为准，Unix秒[started_from,started_before)。待审批按当前可见pending独立查询，不受任务时间范围过滤。各计数不是跨请求原子快照，不推导全局成功率。
- 单任务统计只计当前返回且按event_id去重的终态事件。model终态表示角色执行、含工具耗时，不推断供应商调用次数，耗时不相加作为任务墙钟时间。
- usage缺失为null。只展示合法数值的角色上报Token及覆盖率，估算context tokens不冒充provider usage。不生成费用或跨任务趋势。
- 读取信号中止、主体/项目/角色变更隔离。授权拒绝清数据，重查保持遮蔽直到GET成功。详情切换忽略晚到响应。
- 浏览器至少验证真实计数/最近任务和任务Trace/缺失usage，复用既有隔离后端。

## 工作项

- [x] 新增dashboard服务和事件摘要适配，关键计数/缺失/重复/并行时长反例先失败后实现。
- [x] Dashboard接项目、时间范围、计数、最近任务、任务/审批跳转和拒权处理。
- [x] Observability接授权分页/搜索、URL任务、角色/工具终态、来源、usage覆盖及原始安全Trace。
- [x] 写共享接口请求，明确跨任务指标、原子快照、usage采集口径的后端缺口。
- [x] 少量组件/真实后端浏览器检查，一次有界独立审查，运行test/lint/build/typecheck并同步文档。
